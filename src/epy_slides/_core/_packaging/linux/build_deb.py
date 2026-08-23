"""Build a Debian .deb package for epy_slides.

This script is a pure-Python, cross-platform .deb assembler — it can be run
on Windows (to build a .deb for Linux) or directly on a Debian/Ubuntu host.

A .deb is an ar(1) archive with three members in this exact order:
    debian-binary   — "2.0\n"
    control.tar.gz  — DEBIAN/ control files
    data.tar.gz     — the actual payload (usr/bin, usr/lib, ...)

The ar format uses fixed 60-byte ASCII headers; see ar(5).

Run from the project root:
    python src/epy_slides/_core/_packaging/linux/build_deb.py

Output:
    dist/epy-slides_<version>_all.deb

The script prints a verification listing of the ar members at the end.

O7 EXCEPTION -- zero importers is this module's DESIGNED state, not dead wiring
------------------------------------------------------------------------------

This is release tooling, run as a script rather than imported by the library.
``pyproject.toml`` excludes ``_core/_packaging/`` from both the wheel and the
sdist, and ``housekeeper.py`` allowlists the directory for the module-mirror
gate, so nothing in this repo has a reason to import it.

Note the difference from the packaging scripts in epy_tanks and its siblings:
``_packaging/`` HERE is an importable package -- it carries an ``__init__.py``
-- so an importer count of zero is a fact about how this file is used, not
about whether it could be imported at all.

A dead-wiring sweep that ranks modules by importer count will surface this
file every time it runs. It has been surfaced, measured and reviewed
(2026-08-22): it is LIVE and it stays. Do not delete it on an importer count
alone -- check how it is invoked first.
"""

from __future__ import annotations

import io
import re
import sys
import tarfile
import textwrap
from pathlib import Path


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _read_pyproject_version() -> str:
    """Single source of truth: the version declared for this package.

    Reads the literal ``version`` from ``pyproject.toml``. When the
    project declares ``dynamic = ["version"]`` — hatch then reads the
    real value from the package ``__init__`` — fall back to that
    ``__version__`` instead of silently packaging the .deb as "0.0.0".
    """
    root = Path(__file__).resolve().parents[5]
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        text = ""
    m = re.search(r'(?m)^\s*version\s*=\s*"([^"]+)"', text)
    if m:
        return m.group(1)
    try:
        init = (root / "src" / "epy_slides" / "__init__.py").read_text(
            encoding="utf-8"
        )
    except OSError:
        return "0.0.0"
    m = re.search(r'(?m)^__version__\s*=\s*"([^"]+)"', init)
    return m.group(1) if m else "0.0.0"


PKG_NAME = "epy-slides"
PKG_VERSION = _read_pyproject_version()
PKG_ARCH = "all"
MAINTAINER = "Ing. Angel Navarro-Mora M.Sc. <102553393+ingahnavarro@users.noreply.github.com>"
DESCRIPTION_SHORT = "Markdown slide editor with reveal.js preview and PDF/HTML/PPTX export"
DESCRIPTION_LONG = """\
 epy_slides is a desktop Markdown slide editor built with PySide6.
 .
 Features:
  * Live reveal.js preview rendered from Markdown
  * Export to PDF (reveal print mode), standalone HTML and PowerPoint
  * Epyson theme system (academic, corporate, technical, …)
  * Predefined slide layouts and content blocks
  * Registers itself as a handler for .md, .markdown, and .qmd files
 .
 Installation note: system-wide MIME defaults require the user to run
 "xdg-mime default epy_slides.desktop text/markdown" in their own session,
 or to select epy_slides in their file manager's "Open With" dialog.
 The postinst script updates system MIME and desktop caches and adds
 epy_slides to /usr/share/applications/defaults.list as a best-effort hint."""

# python3-venv is required so the postinst can build an isolated
# virtual environment for the pip-only runtime deps (PEP 668: the
# system Python on Debian 12+/Ubuntu 23.04+ is externally managed and
# refuses direct `pip install`).
DEPENDS = "python3 (>= 3.10), python3-venv, pandoc"

# PKG_ROOT = _core/_packaging/ (this script lives at .../_packaging/linux/).
PKG_ROOT = Path(__file__).resolve().parent.parent
# REPO_ROOT = repo root (.../_packaging/linux -> _packaging -> _core ->
# epy_slides -> src -> root).
REPO_ROOT = Path(__file__).resolve().parents[5]
OUT_DIR = REPO_ROOT / "dist"

# Source tree roots
SRC_PKG = REPO_ROOT / "src" / "epy_slides"

# pypandoc location — pure-Python files only (no binaries)
import pypandoc as _pypandoc

PYPANDOC_SRC = Path(_pypandoc.__file__).parent

# ---------------------------------------------------------------------------
# ar(5) helper — fixed 60-byte header format
# ---------------------------------------------------------------------------
AR_MAGIC = b"!<arch>\n"

def _ar_header(name: str, size: int, mode: int = 0o100644) -> bytes:
    """Build one 60-byte ar member header."""
    # Field widths: name(16) mtime(12) uid(6) gid(6) mode(8) size(10) fmag(2)
    header = (
        f"{name:<16}"      # file identifier, space-padded to 16
        f"0           "    # mtime (12 chars)
        f"0     "          # uid (6)
        f"0     "          # gid (6)
        f"{mode:<8o}"      # mode octal (8)
        f"{size:<10}"      # size decimal (10)
        "\x60\n"           # fmag (2)
    )
    encoded = header.encode("ascii")
    assert len(encoded) == 60, f"ar header wrong length: {len(encoded)}"
    return encoded


def _ar_pad(data: bytes) -> bytes:
    """Pad data to an even byte boundary (ar requires this)."""
    if len(data) % 2 == 1:
        return data + b"\n"
    return data


# ---------------------------------------------------------------------------
# Tar helpers
# ---------------------------------------------------------------------------

def _tar_add_data(tf: tarfile.TarFile, arcname: str, data: bytes,
                  mode: int = 0o644) -> None:
    """Add raw bytes as a file entry in a TarFile."""
    info = tarfile.TarInfo(name=arcname)
    info.size = len(data)
    info.mode = mode
    tf.addfile(info, io.BytesIO(data))


def _tar_add_dir(tf: tarfile.TarFile, arcname: str,
                 mode: int = 0o755) -> None:
    """Add a directory entry in a TarFile."""
    info = tarfile.TarInfo(name=arcname)
    info.type = tarfile.DIRTYPE
    info.mode = mode
    tf.addfile(info)


def _tar_add_tree(tf: tarfile.TarFile, src_dir: Path,
                  dst_prefix: str, skip_pycache: bool = True) -> None:
    """Recursively add all files from src_dir into dst_prefix/.

    ``_core/_packaging`` (this very build tooling, including its gitignored
    ``dist/`` installer output) lives *inside* ``src/epy_slides`` and must
    never be shipped as part of the installed package — same rule as the
    wheel's ``force-exclude`` in ``pyproject.toml``.
    """
    for path in sorted(src_dir.rglob("*")):
        if skip_pycache and ("__pycache__" in path.parts or
                             path.suffix == ".pyc"):
            continue
        if path == PKG_ROOT or PKG_ROOT in path.parents:
            continue
        rel = path.relative_to(src_dir)
        arcname = f"{dst_prefix}/{rel}".replace("\\", "/")
        if path.is_dir():
            _tar_add_dir(tf, arcname)
        else:
            data = path.read_bytes()
            _tar_add_data(tf, arcname, data)


# ---------------------------------------------------------------------------
# Build control.tar.gz
# ---------------------------------------------------------------------------

def _build_control_tar() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        # control
        control = (
            f"Package: {PKG_NAME}\n"
            f"Version: {PKG_VERSION}\n"
            f"Architecture: {PKG_ARCH}\n"
            f"Maintainer: {MAINTAINER}\n"
            f"Depends: {DEPENDS}\n"
            "Section: editors\n"
            "Priority: optional\n"
            f"Description: {DESCRIPTION_SHORT}\n"
            f"{DESCRIPTION_LONG}\n"
        )
        _tar_add_data(tf, "./control", control.encode(), mode=0o644)

        # postinst
        postinst = textwrap.dedent("""\
            #!/bin/sh
            set -e

            VENV="/usr/lib/epy-slides/venv"

            # PEP 668: the system Python on Debian 12+/Ubuntu 23.04+ is
            # marked externally-managed, so `pip install` into it fails.
            # Build a dedicated virtual environment for the pip-only
            # runtime dependencies — PySide6 (GUI), pypdf + reportlab
            # (PDF footer / page-number stamping) and Pillow (grayscale
            # watermark) — and let the launcher in /usr/bin/epy-slides run
            # from it.
            if [ ! -d "$VENV" ]; then
                python3 -m venv "$VENV"
            fi
            "$VENV/bin/pip" install --upgrade pip || true
            "$VENV/bin/pip" install PySide6 pypdf reportlab Pillow

            # Update system MIME database so .qmd type is recognized.
            if command -v update-mime-database >/dev/null 2>&1; then
                update-mime-database /usr/share/mime || true
            fi

            # Refresh the desktop file cache so epy_slides appears in menus.
            if command -v update-desktop-database >/dev/null 2>&1; then
                update-desktop-database /usr/share/applications || true
            fi

            # Register epy_slides in /usr/share/applications/defaults.list as a
            # best-effort system-wide hint.  Desktop environments that honour
            # defaults.list (GNOME/XFCE/LXDE) will offer epy_slides when the
            # user first opens a .md/.markdown/.qmd file.
            #
            # NOTE: xdg-mime called here as root only sets the root user's
            # mimeapps.list, NOT individual users' defaults.  Each user must
            # run "xdg-mime default epy_slides.desktop text/markdown" in their
            # own session to make epy_slides their personal default, or simply
            # choose "Open with > epy_slides > Always" in their file manager.
            DEFAULTS="/usr/share/applications/defaults.list"
            if [ ! -f "$DEFAULTS" ]; then
                echo "[Default Applications]" > "$DEFAULTS"
            fi
            for mime in text/markdown text/x-markdown text/x-quarto-markdown; do
                if ! grep -q "^${mime}=" "$DEFAULTS" 2>/dev/null; then
                    echo "${mime}=epy_slides.desktop" >> "$DEFAULTS"
                fi
            done

            exit 0
        """)
        _tar_add_data(tf, "./postinst", postinst.encode(), mode=0o755)

        # prerm
        prerm = textwrap.dedent("""\
            #!/bin/sh
            set -e

            # Remove epy_slides entries from /usr/share/applications/defaults.list
            DEFAULTS="/usr/share/applications/defaults.list"
            if [ -f "$DEFAULTS" ]; then
                sed -i '/^text\\/markdown=epy_slides.desktop$/d' "$DEFAULTS" || true
                sed -i '/^text\\/x-markdown=epy_slides.desktop$/d' "$DEFAULTS" || true
                sed -i '/^text\\/x-quarto-markdown=epy_slides.desktop$/d' "$DEFAULTS" || true
            fi

            exit 0
        """)
        _tar_add_data(tf, "./prerm", prerm.encode(), mode=0o755)

        # postrm
        postrm = textwrap.dedent("""\
            #!/bin/sh
            set -e

            # The runtime virtualenv is created by postinst at install
            # time, so dpkg does not track it.  Remove it on uninstall /
            # purge and drop the now-empty package directory.
            if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
                rm -rf /usr/lib/epy-slides/venv
                rmdir /usr/lib/epy-slides 2>/dev/null || true
            fi

            exit 0
        """)
        _tar_add_data(tf, "./postrm", postrm.encode(), mode=0o755)

    return buf.getvalue()


# ---------------------------------------------------------------------------
# Build data.tar.gz
# ---------------------------------------------------------------------------

def _build_data_tar(png_path: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        # Directory entries (required for correct dpkg extraction)
        for d in [
            "./usr",
            "./usr/bin",
            "./usr/lib",
            f"./usr/lib/{PKG_NAME}",
            f"./usr/lib/{PKG_NAME}/epy_slides",
            f"./usr/lib/{PKG_NAME}/pypandoc",
            "./usr/share",
            "./usr/share/applications",
            "./usr/share/mime",
            "./usr/share/mime/packages",
            "./usr/share/icons",
            "./usr/share/icons/hicolor",
            "./usr/share/icons/hicolor/256x256",
            "./usr/share/icons/hicolor/256x256/apps",
        ]:
            _tar_add_dir(tf, d)

        # /usr/bin/epy_slides launcher shell script
        # Run from the dedicated virtualenv the postinst builds: it holds
        # PySide6/pypdf/reportlab (PEP 668 keeps these out of the system
        # Python).  sys.path is extended with /usr/lib/epy-slides so the
        # bundled epy_slides package and pypandoc shim are importable on top
        # of the venv's site-packages.
        launcher = textwrap.dedent("""\
            #!/bin/sh
            exec /usr/lib/epy-slides/venv/bin/python -c "import sys; sys.path.insert(0, '/usr/lib/epy-slides'); from epy_slides.app import main; sys.exit(main())" "$@"
        """)
        _tar_add_data(tf, f"./usr/bin/{PKG_NAME}", launcher.encode(),
                      mode=0o755)

        # epy_slides Python package
        _tar_add_tree(tf, SRC_PKG,
                      f"./usr/lib/{PKG_NAME}/epy_slides")

        # pypandoc — pure-Python only; the pandoc binary is NOT vendored
        # because on Ubuntu the `pandoc` apt package is already listed in
        # Depends and is the correct architecture-native binary.
        for path in sorted(PYPANDOC_SRC.rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            # Skip any binary executables (pandoc, pandoc.exe, etc.)
            if path.is_file() and path.stem in ("pandoc",):
                continue
            if path.is_file() and path.suffix in (".exe", ".bin", ".so"):
                continue
            rel = path.relative_to(PYPANDOC_SRC)
            arcname = f"./usr/lib/{PKG_NAME}/pypandoc/{rel}".replace("\\", "/")
            if path.is_dir():
                _tar_add_dir(tf, arcname)
            else:
                _tar_add_data(tf, arcname, path.read_bytes())

        # .desktop file
        desktop = textwrap.dedent(f"""\
            [Desktop Entry]
            Version=1.0
            Type=Application
            Name=epy_slides
            Comment={DESCRIPTION_SHORT}
            Exec=epy-slides %F
            Icon=epy_slides
            Terminal=false
            Categories=Office;TextEditor;
            MimeType=text/markdown;text/x-markdown;text/x-quarto-markdown;
            StartupNotify=true
        """)
        _tar_add_data(tf, "./usr/share/applications/epy_slides.desktop",
                      desktop.encode(), mode=0o644)

        # MIME type definition for text/x-quarto-markdown (*.qmd)
        mime_xml = textwrap.dedent("""\
            <?xml version="1.0" encoding="UTF-8"?>
            <mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
              <mime-type type="text/x-quarto-markdown">
                <comment>Quarto Markdown document</comment>
                <acronym>QMD</acronym>
                <expanded-acronym>Quarto Markdown Document</expanded-acronym>
                <glob pattern="*.qmd"/>
                <sub-class-of type="text/plain"/>
              </mime-type>
            </mime-info>
        """)
        _tar_add_data(tf, "./usr/share/mime/packages/epy_slides.xml",
                      mime_xml.encode(), mode=0o644)

        # App icon (256x256 PNG)
        if png_path.exists():
            icon_data = png_path.read_bytes()
            _tar_add_data(
                tf,
                "./usr/share/icons/hicolor/256x256/apps/epy_slides.png",
                icon_data,
                mode=0o644,
            )
        else:
            print(
                f"  WARNING: {png_path} not found — icon will be missing from .deb.",
                file=sys.stderr,
            )

    return buf.getvalue()


# ---------------------------------------------------------------------------
# ar writer
# ---------------------------------------------------------------------------

def _write_ar(path: Path, members: list[tuple[str, bytes]]) -> None:
    """Write an ar archive to path with the given (name, data) members."""
    with open(path, "wb") as fh:
        fh.write(AR_MAGIC)
        for name, data in members:
            fh.write(_ar_header(name, len(data)))
            fh.write(_ar_pad(data))


# ---------------------------------------------------------------------------
# Verify
# ---------------------------------------------------------------------------

def _verify_deb(path: Path) -> None:
    """Read the ar archive back and print member names + sizes."""
    print(f"\nVerification — ar members in {path.name}:")
    with open(path, "rb") as fh:
        magic = fh.read(8)
        if magic != AR_MAGIC:
            raise ValueError(f"Bad ar magic: {magic!r}")
        while True:
            header = fh.read(60)
            if not header:
                break
            if len(header) < 60:
                raise ValueError("Truncated ar header")
            name = header[0:16].decode("ascii").rstrip()
            size = int(header[48:58].decode("ascii").strip())
            print(f"  {name:<20} {size:>10,} bytes")
            # Skip content (+padding)
            fh.read(size + (size % 2))
    print("  (structure OK)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_path = PKG_ROOT / "assets_build" / "epy_slides.png"

    print("Building control.tar.gz ...")
    control_tar = _build_control_tar()

    print("Building data.tar.gz ...")
    data_tar = _build_data_tar(png_path)

    deb_name = f"{PKG_NAME}_{PKG_VERSION}_{PKG_ARCH}.deb"
    deb_path = OUT_DIR / deb_name

    print(f"Writing {deb_path} ...")
    _write_ar(deb_path, [
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", control_tar),
        ("data.tar.gz", data_tar),
    ])
    size_kb = deb_path.stat().st_size / 1024
    print(f"  -> {deb_path}  ({size_kb:,.1f} KB)")

    _verify_deb(deb_path)


if __name__ == "__main__":
    main()
