from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from typing import Any

_HK_PATH = Path(__file__).resolve().parent.parent / "housekeeper.py"


def _load_housekeeper() -> Any:
    """Load housekeeper.py as a module from its absolute path.

    Returns:
        The loaded module. Typed Any because the tests below set
        attributes on it -- LIB_ROOT, the quality-check hooks -- and
        a ModuleType has none of them declared. Replacing a module's
        globals is exactly the dynamic boundary a checker cannot see
        across; what keeps it honest is that every name assigned here
        is read back by the script under test.

    Raises:
        ImportError: Naming the file. A spec that is None, or one
            with no loader, used to surface as an AttributeError on
            None that named nothing.
    """
    spec = importlib.util.spec_from_file_location("housekeeper", _HK_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load the housekeeper at {_HK_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build_sandbox(base: Path) -> dict[str, Path]:
    """Create a fake library tree for housekeeper tests.

    Structure::
        base/
          src/
            mylib/__pycache__/          ← cache dir to collect
              module.cpython-310.pyc   ← .pyc to collect
            mylib/module.py            ← protected source
          tests/
            .pytest_cache/             ← cache dir to collect
          build/
            artifact.pyo               ← .pyo to collect
          .ruff_cache/                 ← cache dir to collect (top-level)
          housekeeper.py               ← protected
          pyproject.toml               ← protected
    """
    paths = {}

    # Protected source
    src = base / "src" / "mylib"
    src.mkdir(parents=True)
    (src / "module.py").write_text("# source", encoding="utf-8")
    paths["source_py"] = src / "module.py"

    # __pycache__ dir + .pyc inside
    pycache = src / "__pycache__"
    pycache.mkdir()
    pyc = pycache / "module.cpython-310.pyc"
    pyc.write_bytes(b"fake")
    paths["pycache_dir"] = pycache
    paths["pyc_file"] = pyc

    # .pytest_cache dir (inside tests/)
    test_dir = base / "tests"
    test_dir.mkdir()
    pytest_cache = test_dir / ".pytest_cache"
    pytest_cache.mkdir()
    paths["pytest_cache"] = pytest_cache

    # .ruff_cache at top level
    ruff_cache = base / ".ruff_cache"
    ruff_cache.mkdir()
    paths["ruff_cache"] = ruff_cache

    # .pyo file inside a build directory
    build_dir = base / "build"
    build_dir.mkdir()
    pyo = build_dir / "artifact.pyo"
    pyo.write_bytes(b"fake")
    paths["pyo_file"] = pyo

    # Protected file at root
    (base / "housekeeper.py").write_text("# housekeeper", encoding="utf-8")
    (base / "pyproject.toml").write_text("[project]", encoding="utf-8")

    return paths


class TestCollectTargets:
    def test_collects_pytest_cache(self, tmp_path):
        """collect_targets finds dotted cache dirs.

        .pytest_cache and .ruff_cache included.
        """
        hk = _load_housekeeper()
        _build_sandbox(tmp_path)
        targets = hk.collect_targets(tmp_path)
        names = [t.name for t in targets]
        assert ".pytest_cache" in names

    def test_collects_ruff_cache(self, tmp_path):
        hk = _load_housekeeper()
        _build_sandbox(tmp_path)
        targets = hk.collect_targets(tmp_path)
        names = [t.name for t in targets]
        assert ".ruff_cache" in names

    def test_collects_pyc_file(self, tmp_path):
        """collect_targets picks up .pyc files anywhere.

        The parent directory does not matter.
        """
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        targets = hk.collect_targets(tmp_path)
        assert paths["pyc_file"] in targets

    def test_collects_pyo_file(self, tmp_path):
        """collect_targets picks up .pyo files."""
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        targets = hk.collect_targets(tmp_path)
        assert paths["pyo_file"] in targets

    def test_does_not_collect_source_py(self, tmp_path):
        """collect_targets never collects plain .py source files."""
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        targets = hk.collect_targets(tmp_path)
        assert paths["source_py"] not in targets

    def test_empty_dir_returns_empty_list(self, tmp_path):
        hk = _load_housekeeper()
        empty = tmp_path / "empty_lib"
        empty.mkdir()
        assert hk.collect_targets(empty) == []

    def test_returns_list(self, tmp_path):
        hk = _load_housekeeper()
        result = hk.collect_targets(tmp_path)
        assert isinstance(result, list)

    def test_dotted_cache_dirs_collected_as_dirs(self, tmp_path):
        """Dotted DIRS_TO_DELETE entries collect as directories.

        Their children are not listed separately.
        """
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        targets = hk.collect_targets(tmp_path)
        # .pytest_cache dir should be in targets (not just its children)
        assert paths["pytest_cache"] in targets


class TestMainDryRun:
    def _run_main(self, hk, argv: list[str], sandbox: Path) -> None:
        """Patch LIB_ROOT + sys.argv and call main()."""
        hk.LIB_ROOT = sandbox
        original_argv = sys.argv[:]
        sys.argv = ["housekeeper.py"] + argv
        try:
            hk.main()
        finally:
            sys.argv = original_argv

    def test_dry_run_does_not_delete_targets(self, tmp_path, capsys):
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        self._run_main(hk, [], tmp_path)
        assert paths["pycache_dir"].exists()
        assert paths["pyc_file"].exists()

    def test_dry_run_prints_items(self, tmp_path, capsys):
        hk = _load_housekeeper()
        _build_sandbox(tmp_path)
        self._run_main(hk, [], tmp_path)
        out = capsys.readouterr().out
        assert "Total items" in out or "__pycache__" in out or ".pyc" in out

    def test_apply_deletes_pyc_file(self, tmp_path, capsys):
        """--apply removes .pyc compilation artifacts."""
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        self._run_main(hk, ["--apply"], tmp_path)
        assert not paths["pyc_file"].exists()

    def test_apply_deletes_pytest_cache(self, tmp_path, capsys):
        """--apply removes .pytest_cache directories."""
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        self._run_main(hk, ["--apply"], tmp_path)
        assert not paths["pytest_cache"].exists()

    def test_apply_deletes_ruff_cache(self, tmp_path, capsys):
        """--apply removes .ruff_cache directories."""
        hk = _load_housekeeper()
        paths = _build_sandbox(tmp_path)
        self._run_main(hk, ["--apply"], tmp_path)
        assert not paths["ruff_cache"].exists()

    def test_apply_prints_done(self, tmp_path, capsys):
        hk = _load_housekeeper()
        _build_sandbox(tmp_path)
        self._run_main(hk, ["--apply"], tmp_path)
        out = capsys.readouterr().out
        assert "DONE" in out or "removed" in out.lower()

    def test_clean_lib_prints_clean(self, tmp_path, capsys):
        hk = _load_housekeeper()
        # No cache dirs at all
        (tmp_path / "src").mkdir()
        self._run_main(hk, [], tmp_path)
        out = capsys.readouterr().out
        assert "clean" in out.lower()


class TestMainQualityBranch:
    def _run_main_no_quality(self, hk, sandbox: Path) -> str:
        """Run main() with --quality when quality module is unavailable."""
        hk.LIB_ROOT = sandbox
        hk._QUALITY_CHECK_AVAILABLE = False
        original_argv = sys.argv[:]
        sys.argv = ["housekeeper.py", "--quality"]
        try:
            hk.main()
            # capsys isn't available here but that's fine — we just confirm it
            # runs
            return "ok"
        finally:
            sys.argv = original_argv

    def test_quality_unavailable_does_not_raise(self, tmp_path, capsys):
        hk = _load_housekeeper()
        hk.LIB_ROOT = tmp_path
        hk._QUALITY_CHECK_AVAILABLE = False
        original_argv = sys.argv[:]
        sys.argv = ["housekeeper.py", "--quality"]
        try:
            hk.main()
        finally:
            sys.argv = original_argv
        # If we got here without exception — pass
        out = capsys.readouterr().out
        assert "--quality requires" in out

    def test_quality_flag_prints_requires_message(self, tmp_path, capsys):
        hk = _load_housekeeper()
        hk.LIB_ROOT = tmp_path
        hk._QUALITY_CHECK_AVAILABLE = False
        original_argv = sys.argv[:]
        sys.argv = ["housekeeper.py", "--quality"]
        try:
            hk.main()
        finally:
            sys.argv = original_argv
        out = capsys.readouterr().out
        assert "quality_check.py" in out

    def test_quality_available_calls_run_qc(self, tmp_path, capsys):
        hk = _load_housekeeper()
        hk.LIB_ROOT = tmp_path

        call_log = []

        def fake_run_qc(root):
            call_log.append(root)
            return {"issues": []}

        def fake_print_qr(result, name):
            pass

        hk._QUALITY_CHECK_AVAILABLE = True
        hk._run_qc = fake_run_qc
        hk._print_qr = fake_print_qr

        original_argv = sys.argv[:]
        sys.argv = ["housekeeper.py", "--quality"]
        try:
            hk.main()
        finally:
            sys.argv = original_argv

        assert len(call_log) == 1

    def test_quality_available_passes_lib_root(self, tmp_path, capsys):
        hk = _load_housekeeper()
        hk.LIB_ROOT = tmp_path

        received = {}

        def fake_run_qc(root):
            received["root"] = root
            return {}

        def fake_print_qr(result, name):
            pass

        hk._QUALITY_CHECK_AVAILABLE = True
        hk._run_qc = fake_run_qc
        hk._print_qr = fake_print_qr

        original_argv = sys.argv[:]
        sys.argv = ["housekeeper.py", "--quality"]
        try:
            hk.main()
        finally:
            sys.argv = original_argv

        assert received["root"] == tmp_path


SRC = Path(__file__).resolve().parents[1] / "src"


PACKAGE = next(
    p for p in SRC.iterdir() if p.is_dir() and p.name.startswith("epy_")
)


def _own_imports(path: Path, tree: ast.AST, package: str) -> list[str]:
    """Dotted names a file imports from its OWN package.

    Absolute and RELATIVE both. Some packages here are written
    almost entirely in relative imports, and a dead one breaks in
    exactly the same way -- skipping them would leave the scan
    reaching nothing in the repositories that need it most.
    """
    # The file's own PACKAGE, which is what a relative import counts
    # from: drop the module name, and for a package __init__ that
    # name is "__init__" -- the same one step either way.
    here = path.relative_to(SRC).with_suffix("").parts[:-1]
    dotted: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            dotted += [
                alias.name
                for alias in node.names
                if alias.name.split(".")[0] == package
            ]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = here[: len(here) - node.level + 1]
                if not base:
                    continue
                stem = ".".join([*base, node.module or ""]).rstrip(".")
            elif node.module and node.module.split(".")[0] == package:
                stem = node.module
            else:
                continue
            dotted += [f"{stem}.{a.name}" for a in node.names]
    return dotted


def _resolves(dotted: str) -> bool:
    """Whether ``dotted`` is a module, a package, or a name inside one."""
    target = SRC.joinpath(*dotted.split("."))
    if target.with_suffix(".py").is_file() or target.is_dir():
        return True
    parent = SRC.joinpath(*dotted.split(".")[:-1])
    leaf = dotted.rsplit(".", 1)[-1]
    for candidate in (parent.with_suffix(".py"), parent / "__init__.py"):
        if candidate.is_file():
            source = candidate.read_text(encoding="utf-8", errors="replace")
            return leaf in ast.dump(ast.parse(source))
    return False


def _source_files() -> list[Path]:
    return [
        path
        for path in sorted(PACKAGE.rglob("*.py"))
        if "__pycache__" not in path.parts
    ]


def test_no_source_file_imports_a_module_that_does_not_exist() -> None:
    # A lazy import inside a function is invisible until that line runs,
    # and the line that shipped broken was one nothing ran.
    dead: list[str] = []
    for path in _source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for dotted in _own_imports(path, tree, PACKAGE.name):
            if not _resolves(dotted):
                dead.append(f"{path.relative_to(SRC)} imports {dotted}")
    assert not dead, "imports naming nothing on disk: " + "; ".join(dead)


def test_the_check_can_see_a_missing_module() -> None:
    # The control. A resolver that answered True for everything would
    # pass the test above over any amount of rot.
    package = PACKAGE.name
    probe = PACKAGE / "__init__.py"
    tree = ast.parse(f"from {package}._core import _gone_module")
    assert _own_imports(probe, tree, package) == [
        f"{package}._core._gone_module"
    ]
    assert not _resolves(f"{package}._core._gone_module")


def test_the_check_can_see_a_missing_name_in_a_real_module() -> None:
    # The second control, and the half that actually shipped: the module
    # exists, the name in it does not. A module-only resolver says yes.
    package = PACKAGE.name
    probe = PACKAGE / "__init__.py"
    tree = ast.parse(f"from {package} import _a_name_that_is_not_there")
    assert _own_imports(probe, tree, package) == [
        f"{package}._a_name_that_is_not_there"
    ]
    assert not _resolves(f"{package}._a_name_that_is_not_there")


def test_the_scan_reaches_the_files_it_is_meant_to_guard() -> None:
    # The third control: a green run over zero files is not a green run.
    seen = sum(
        len(
            _own_imports(
                p, ast.parse(p.read_text(encoding="utf-8")), PACKAGE.name
            )
        )
        for p in _source_files()
    )
    assert seen >= 10, f"only {seen} own-package import(s) seen"
