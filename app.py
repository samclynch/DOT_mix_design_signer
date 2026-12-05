import sys
from pathlib import Path
from datetime import date
import fitz  # PyMuPDF

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QListWidget, QFileDialog, QComboBox, QLineEdit, QCheckBox,
    QMessageBox, QProgressBar, QGroupBox, QFormLayout, QAbstractItemView
)

RED = (0.55, 0.12, 0.16)

STATUS_OPTIONS = [
    ("Reviewed", 0),
    ("Reviewed - Comments in Red", 1),
    ("Revise and Resubmit", 2),
    ("Not Reviewed - Incomplete Submittal", 3),
]

class PDFList(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.is_dir():
                for pdf in sorted(path.glob("*.pdf")):
                    self.add_pdf(pdf)
            elif path.suffix.lower() == ".pdf":
                self.add_pdf(path)
        event.acceptProposedAction()

    def add_pdf(self, path: Path):
        path = path.resolve()
        existing = {self.item(i).data(Qt.UserRole) for i in range(self.count())}
        if path.exists() and path.suffix.lower() == ".pdf" and str(path) not in existing:
            from PySide6.QtWidgets import QListWidgetItem
            item = QListWidgetItem(path.name)
            item.setToolTip(str(path))
            item.setData(Qt.UserRole, str(path))
            self.addItem(item)

class StamperWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SCDOT Submittal Stamper")
        self.resize(850, 700)
        self.signature_path = None
        self.build_ui()

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(12)

        title = QLabel("SCDOT SUBMITTAL STAMPER")
        title.setFont(QFont("Segoe UI", 18, QFont.Bold))
        subtitle = QLabel("Local PDF batch stamping • Original files are never overwritten")
        subtitle.setStyleSheet("color: #64748b;")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        files_group = QGroupBox("1. PDF documents")
        files_layout = QVBoxLayout(files_group)
        self.files = PDFList()
        self.files.setMinimumHeight(190)
        self.files.setStyleSheet("QListWidget { border: 1px solid #cbd5e1; border-radius: 6px; padding: 6px; }")
        files_layout.addWidget(self.files)
        file_buttons = QHBoxLayout()
        add_files = QPushButton("Add PDFs")
        add_files.clicked.connect(self.add_files)
        add_folder = QPushButton("Add Folder")
        add_folder.clicked.connect(self.add_folder)
        remove = QPushButton("Remove Selected")
        remove.clicked.connect(self.remove_selected)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.files.clear)
        for b in (add_files, add_folder, remove, clear):
            file_buttons.addWidget(b)
        files_layout.addLayout(file_buttons)
        layout.addWidget(files_group)

        settings_row = QHBoxLayout()

        review_group = QGroupBox("2. Review stamp")
        review_form = QFormLayout(review_group)
        self.status = QComboBox()
        for label, _ in STATUS_OPTIONS:
            self.status.addItem(label)
        review_form.addRow("Review status:", self.status)

        self.date_field = QLineEdit(date.today().strftime("%m/%d/%Y"))
        review_form.addRow("Stamp date:", self.date_field)

        self.signer = QLineEdit()
        self.signer.setPlaceholderText("e.g. Concrete Supervisor")
        self.signer.setText("Concrete Supervisor")
        review_form.addRow("Signer title:", self.signer)

        self.signature_label = QLabel("No signature image loaded")
        self.signature_label.setStyleSheet("color: #64748b;")
        sig_button = QPushButton("Load Authorized Signature Image")
        sig_button.clicked.connect(self.load_signature)
        review_form.addRow(sig_button, self.signature_label)
        settings_row.addWidget(review_group, 1)

        placement_group = QGroupBox("3. Placement & output")
        placement_form = QFormLayout(placement_group)
        self.position = QComboBox()
        self.position.addItems(["Top Right", "Top Left", "Bottom Right", "Bottom Left"])
        placement_form.addRow("Page position:", self.position)

        self.page_scope = QComboBox()
        self.page_scope.addItems(["First page only", "Every page"])
        placement_form.addRow("Apply stamp to:", self.page_scope)

        self.output = QLineEdit(str(Path.home() / "Documents" / "SCDOT Stamped PDFs"))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.choose_output)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output)
        output_row.addWidget(browse)
        placement_form.addRow("Output folder:", output_row)
        settings_row.addWidget(placement_group, 1)
        layout.addLayout(settings_row)

        note = QLabel("The stamp is added as PDF content. A loaded signature image is placed in the signature area.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #64748b;")
        layout.addWidget(note)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        bottom = QHBoxLayout()
        self.count_label = QLabel("0 PDFs selected")
        bottom.addWidget(self.count_label)
        bottom.addStretch()
        self.process_button = QPushButton("PROCESS ALL PDFs")
        self.process_button.setMinimumHeight(44)
        self.process_button.setStyleSheet("QPushButton { background: #8c1f2d; color: white; font-weight: bold; padding: 10px 24px; border-radius: 6px; } QPushButton:disabled { background: #94a3b8; }")
        self.process_button.clicked.connect(self.process_all)
        bottom.addWidget(self.process_button)
        layout.addLayout(bottom)

        self.files.model().rowsInserted.connect(self.update_count)
        self.files.model().rowsRemoved.connect(self.update_count)

    def update_count(self, *args):
        self.count_label.setText(f"{self.files.count()} PDFs selected")

    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Select PDF files", "", "PDF files (*.pdf)")
        for f in files:
            self.files.add_pdf(Path(f))
        self.update_count()

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select folder containing PDFs")
        if folder:
            for f in sorted(Path(folder).glob("*.pdf")):
                self.files.add_pdf(f)
        self.update_count()

    def remove_selected(self):
        for item in self.files.selectedItems():
            self.files.takeItem(self.files.row(item))
        self.update_count()

    def choose_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", self.output.text())
        if folder:
            self.output.setText(folder)

    def load_signature(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load authorized signature image", "",
            "Image files (*.png *.jpg *.jpeg *.bmp)"
        )
        if path:
            self.signature_path = path
            self.signature_label.setText(Path(path).name)

    def draw_stamp(self, page):
        # Size is deliberately modest and proportioned like the supplied reference stamp.
        page_rect = page.rect
        stamp_w, stamp_h = 270, 178
        margin = 24
        pos = self.position.currentText()
        if pos == "Top Right":
            x0, y0 = page_rect.width - stamp_w - margin, margin
        elif pos == "Top Left":
            x0, y0 = margin, margin
        elif pos == "Bottom Right":
            x0, y0 = page_rect.width - stamp_w - margin, page_rect.height - stamp_h - margin
        else:
            x0, y0 = margin, page_rect.height - stamp_h - margin

        # Scale down on smaller pages; do not enlarge on large pages.
        scale = min(1.0, (page_rect.width - 2 * margin) / stamp_w,
                    (page_rect.height - 2 * margin) / stamp_h)
        w, h = stamp_w * scale, stamp_h * scale
        if pos == "Top Right":
            x0, y0 = page_rect.width - w - margin, margin
        elif pos == "Top Left":
            x0, y0 = margin, margin
        elif pos == "Bottom Right":
            x0, y0 = page_rect.width - w - margin, page_rect.height - h - margin
        else:
            x0, y0 = margin, page_rect.height - h - margin

        r = fitz.Rect(x0, y0, x0 + w, y0 + h)
        line = 1.15 * scale
        page.draw_rect(r, color=RED, width=line, overlay=True)

        # Header
        page.insert_text((x0 + 9*scale, y0 + 25*scale), "SCDOT",
                         fontsize=19*scale, fontname="hebo", color=RED, overlay=True)
        page.insert_text((x0 + 99*scale, y0 + 17*scale), "RESEARCH AND MATERIALS:",
                         fontsize=8.3*scale, fontname="hebo", color=RED, overlay=True)
        page.insert_text((x0 + 132*scale, y0 + 30*scale), "LABORATORY",
                         fontsize=8.3*scale, fontname="hebo", color=RED, overlay=True)

        labels = [
            "REVIEWED",
            "REVIEWED - COMMENTS IN RED",
            "REVISE AND RESUBMIT",
            "NOT REVIEWED - INCOMPLETE SUBMITTAL",
        ]
        selected = STATUS_OPTIONS[self.status.currentIndex()][1]
        start_y = y0 + 53*scale
        row_gap = 24.5*scale
        box_size = 17*scale
        for i, label in enumerate(labels):
            yy = start_y + i * row_gap
            box = fitz.Rect(x0 + 8*scale, yy - 12*scale,
                            x0 + 8*scale + box_size, yy - 12*scale + box_size)
            page.draw_rect(box, color=RED, width=1.1*scale, overlay=True)
            if i == selected:
                page.draw_line((box.x0 + 3*scale, box.y0 + 8*scale),
                               (box.x0 + 7*scale, box.y0 + 13*scale),
                               color=RED, width=1.8*scale, overlay=True)
                page.draw_line((box.x0 + 7*scale, box.y0 + 13*scale),
                               (box.x1 - 2*scale, box.y0 + 3*scale),
                               color=RED, width=1.8*scale, overlay=True)
            fs = 8.4 if i != 3 else 7.2
            page.insert_text((x0 + 34*scale, yy + 1*scale), label,
                             fontsize=fs*scale, fontname="helv", color=RED, overlay=True)

        # Signature/date baseline
        base_y = y0 + h - 27*scale
        page.draw_line((x0 + 8*scale, base_y), (x0 + w - 8*scale, base_y),
                       color=RED, width=1.0*scale, overlay=True)
        page.insert_text((x0 + 8*scale, base_y + 14*scale),
                         self.signer.text().strip().upper() or "CONCRETE SUPERVISOR",
                         fontsize=8.0*scale, fontname="hebo", color=RED, overlay=True)
        date_text = self.date_field.text().strip()
        page.insert_text((x0 + w - 57*scale, base_y + 14*scale), "DATE",
                         fontsize=8.0*scale, fontname="hebo", color=RED, overlay=True)
        page.insert_text((x0 + w - 57*scale, base_y + 27*scale), date_text,
                         fontsize=7.5*scale, fontname="helv", color=RED, overlay=True)

        if self.signature_path:
            # Signature is supplied by the user; keep it within the signature area.
            sig_rect = fitz.Rect(x0 + 10*scale, base_y - 21*scale,
                                 x0 + w - 67*scale, base_y - 2*scale)
            page.insert_image(sig_rect, filename=self.signature_path, keep_proportion=True, overlay=True)

    def process_all(self):
        if self.files.count() == 0:
            QMessageBox.warning(self, "No PDFs selected", "Add one or more PDF files first.")
            return
        if not self.date_field.text().strip():
            QMessageBox.warning(self, "Missing date", "Enter a date for the stamp.")
            return
        out_dir = Path(self.output.text()).expanduser()
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            QMessageBox.critical(self, "Output folder error", str(e))
            return

        self.process_button.setEnabled(False)
        self.progress.setMaximum(self.files.count())
        self.progress.setValue(0)
        success, failures = [], []

        for i in range(self.files.count()):
            src = Path(self.files.item(i).data(Qt.UserRole))
            try:
                doc = fitz.open(src)
                if doc.is_encrypted:
                    raise ValueError("PDF is password-protected")
                pages = range(len(doc)) if self.page_scope.currentIndex() == 1 else range(min(1, len(doc)))
                for page_no in pages:
                    self.draw_stamp(doc[page_no])
                dest = out_dir / f"{src.stem}_stamped.pdf"
                # Avoid overwriting an earlier output.
                n = 1
                while dest.exists():
                    dest = out_dir / f"{src.stem}_stamped_{n}.pdf"
                    n += 1
                doc.save(dest, garbage=4, deflate=True)
                doc.close()
                success.append(dest.name)
            except Exception as e:
                failures.append(f"{src.name}: {e}")
            self.progress.setValue(i + 1)
            QApplication.processEvents()

        self.process_button.setEnabled(True)
        summary = f"Completed.\n\nSuccessful: {len(success)}\nFailed: {len(failures)}\n\nOutput folder:\n{out_dir}"
        if failures:
            summary += "\n\nFailures:\n" + "\n".join(failures[:12])
        QMessageBox.information(self, "Batch processing finished", summary)

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = StamperWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
