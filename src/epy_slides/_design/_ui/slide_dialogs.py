"""Dialogs that build slide skeletons and presentation content blocks.

Every dialog follows the same contract as the reused epy_reports dialogs: it
collects a few fields and exposes ``build_markdown()`` returning the
Markdown snippet the editor drops at the caret. The New-Slide skeletons
come from the slide-type catalogue (``slide_types.epyson``), the one
source of every slide type.
"""

from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from epy_slides._core import _i18n as i18n
from epy_slides._core import _slide_types as slide_types
from epy_slides._design._ui._previews import LAYOUT_THUMB, layout_preview


class NewSlideDialog(QDialog):
    """Pick a predefined layout and build its slide skeleton."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the layout picker with a title and optional image."""
        super().__init__(parent)
        self.setWindowTitle("New slide")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Choose a slide layout:"))

        self._list = QListWidget(self)
        self._list.setIconSize(LAYOUT_THUMB)
        language = i18n.current_language()
        for slide in slide_types.types().values():
            if slide.generated:
                continue  # the title slide comes from the deck properties
            layout_id = slide.id
            item = QListWidgetItem(
                f"{slide.label[language]}  —  {slide.description[language]}"
            )
            item.setIcon(QIcon(layout_preview(layout_id)))
            item.setData(0x0100, layout_id)  # Qt.UserRole
            self._list.addItem(item)
        self._list.setCurrentRow(1)  # title + bullets
        self._list.currentRowChanged.connect(self._on_layout_changed)
        layout.addWidget(self._list)

        form = QFormLayout()
        self._title = QLineEdit(self)
        self._title.setText(i18n.tr("Slide title"))
        form.addRow("Title:", self._title)

        self._image = QLineEdit(self)
        self._image.setPlaceholderText("figures/image.png")
        self._browse = QPushButton("Browse…", self)
        self._browse.clicked.connect(self._pick_image)
        image_row = QHBoxLayout()
        image_row.addWidget(self._image)
        image_row.addWidget(self._browse)
        self._image_widget = QWidget(self)
        self._image_widget.setLayout(image_row)
        form.addRow("Image:", self._image_widget)

        self._caption = QLineEdit(self)
        self._caption.setPlaceholderText("Caption")
        form.addRow("Caption:", self._caption)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._on_layout_changed(self._list.currentRow())
        i18n.translate_widget(self)

    def _pick_image(self) -> None:
        """Pick an image file and store its path."""
        from PySide6.QtWidgets import QFileDialog  # noqa: PLC0415

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Choose image",
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.svg *.webp *.bmp)"
            ";;All files (*)",
        )
        if filename:
            self._image.setText(filename)

    def selected_layout(self) -> str:
        """Return the chosen layout id."""
        item = self._list.currentItem()
        return item.data(0x0100) if item is not None else "title-content"

    def _on_layout_changed(self, _row: int) -> None:
        """Enable the image fields only for image layouts."""
        slide = slide_types.get(self.selected_layout())
        self._image_widget.setEnabled(
            any(r.kind == "image" for r in slide.regions)
        )
        self._caption.setEnabled(
            any(r.id == "caption" for r in slide.regions)
        )

    def build_markdown(self) -> str:
        """Return the slide skeleton for the chosen layout."""
        slide = slide_types.get(self.selected_layout())
        title = self._title.text().strip() or i18n.tr("Slide title")
        values = {"title": title}
        image = self._image.text().strip()
        caption = self._caption.text().strip()
        for region in slide.regions:
            if region.kind == "image" and image:
                values[region.id] = image
            if region.id == "caption" and caption:
                values[region.id] = caption
        md = slide_types.skeleton(
            slide.id, values, i18n.current_language()
        )
        return "\n" + md + "\n"


class BulletListDialog(QDialog):
    """Insert a bullet list, optionally revealed incrementally."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the item count + incremental/ordered options."""
        super().__init__(parent)
        self.setWindowTitle("Bullet list")

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._count = QSpinBox(self)
        self._count.setRange(1, 20)
        self._count.setValue(3)
        form.addRow("Items:", self._count)
        self._ordered = QCheckBox("Numbered list", self)
        form.addRow("", self._ordered)
        self._incremental = QCheckBox("Reveal one at a time", self)
        form.addRow("", self._incremental)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        i18n.translate_widget(self)

    def build_markdown(self) -> str:
        """Return the bullet-list Markdown, wrapped if incremental."""
        count = self._count.value()
        ordered = self._ordered.isChecked()
        items = [
            (f"{i + 1}. " if ordered else "- ") + f"Item {i + 1}"
            for i in range(count)
        ]
        body = "\n".join(items)
        if self._incremental.isChecked():
            body = f"::: {{.incremental}}\n{body}\n:::"
        return "\n" + body + "\n"


class SpeakerNotesDialog(QDialog):
    """Insert speaker notes shown only in the presenter view / PowerPoint."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the notes text area."""
        super().__init__(parent)
        self.setWindowTitle("Speaker notes")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Speaker notes (hidden on the slide):"))
        self._text = QPlainTextEdit(self)
        self._text.setPlaceholderText("Notes for the presenter…")
        layout.addWidget(self._text)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        i18n.translate_widget(self)

    def build_markdown(self) -> str:
        """Return the ``::: {.notes}`` block."""
        body = self._text.toPlainText().strip() or "Speaker notes."
        return f"\n::: {{.notes}}\n{body}\n:::\n"


class TwoColumnDialog(QDialog):
    """Insert a two-column block with an adjustable split."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the left/right content and split fields."""
        super().__init__(parent)
        self.setWindowTitle("Two columns")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._left = QLineEdit(self)
        self._left.setText("Left column")
        form.addRow("Left:", self._left)
        self._right = QLineEdit(self)
        self._right.setText("Right column")
        form.addRow("Right:", self._right)
        self._split = QSpinBox(self)
        self._split.setRange(20, 80)
        self._split.setValue(50)
        self._split.setSuffix(" %")
        form.addRow("Left width:", self._split)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        i18n.translate_widget(self)

    def build_markdown(self) -> str:
        """Return the ``.columns`` / ``.column`` block."""
        left_w = self._split.value()
        right_w = 100 - left_w
        left = self._left.text().strip() or "Left column"
        right = self._right.text().strip() or "Right column"
        return (
            "\n:::: {.columns}\n"
            f'::: {{.column width="{left_w}%"}}\n{left}\n:::\n'
            f'::: {{.column width="{right_w}%"}}\n{right}\n:::\n'
            "::::\n"
        )


class QuoteDialog(QDialog):
    """Insert a blockquote with an optional attribution."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the quote and attribution fields."""
        super().__init__(parent)
        self.setWindowTitle("Quote")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Quotation:"))
        self._quote = QPlainTextEdit(self)
        self._quote.setPlaceholderText("The quotation…")
        layout.addWidget(self._quote)
        form = QFormLayout()
        self._attribution = QLineEdit(self)
        self._attribution.setPlaceholderText("Author, Source")
        form.addRow("Attribution:", self._attribution)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        i18n.translate_widget(self)

    def build_markdown(self) -> str:
        """Return the blockquote with an em-dash attribution line."""
        quote = self._quote.toPlainText().strip() or "Your quotation."
        lines = "\n".join(f"> {ln}" for ln in quote.splitlines())
        attribution = self._attribution.text().strip()
        if attribution:
            lines += f"\n>\n> — {attribution}"
        return "\n" + lines + "\n"
