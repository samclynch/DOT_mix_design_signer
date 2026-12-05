import sys
from pathlib import Path
from datetime import date
import fitz

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QFont, QPixmap, QPen, QBrush
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QListWidget, QFileDialog, QComboBox, QLineEdit, QMessageBox,
    QProgressBar, QGroupBox, QFormLayout, QAbstractItemView, QSlider,
    QDialog, QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QGraphicsRectItem, QCheckBox, QSpinBox
)

RED = (0.55, 0.12, 0.16)
STAMP_W, STAMP_H = 270.0, 178.0
MARGIN = 18.0
STATUS_OPTIONS = [
    "Reviewed", "Reviewed - Comments in Red",
    "Revise and Resubmit", "Not Reviewed - Incomplete Submittal"
]

class PDFList(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()
        else: super().dragEnterEvent(event)

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                for f in sorted(p.glob('*.pdf')): self.add_pdf(f)
            elif p.suffix.lower() == '.pdf': self.add_pdf(p)
        event.acceptProposedAction()

    def add_pdf(self, path):
        from PySide6.QtWidgets import QListWidgetItem
        p = Path(path).resolve()
        if p.exists() and p.suffix.lower() == '.pdf':
            existing = {self.item(i).data(Qt.UserRole) for i in range(self.count())}
            if str(p) not in existing:
                item = QListWidgetItem(p.name); item.setToolTip(str(p)); item.setData(Qt.UserRole, str(p)); self.addItem(item)

class DraggableStamp(QGraphicsRectItem):
    def __init__(self, rect):
        super().__init__(rect)
        self.setPen(QPen(Qt.red, 2, Qt.DashLine))
        self.setBrush(QBrush(Qt.transparent))
        self.setFlags(QGraphicsRectItem.ItemIsMovable | QGraphicsRectItem.ItemIsSelectable)
        self.setZValue(5)

class PreviewDialog(QDialog):
    def __init__(self, pdf_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Stamp placement preview')
        self.resize(1000, 800)
        self.page_rect = None
        doc = fitz.open(pdf_path)
        page = doc[0]
        self.page_rect = page.rect
        pix = page.get_pixmap(matrix=fitz.Matrix(1.15, 1.15), alpha=False)
        image_path = Path(pdf_path).with_name('_scdot_preview_temp.png')
        pix.save(image_path)
        doc.close()
        self.pixmap_path = image_path
        self.scale_factor = pix.width / self.page_rect.width

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Drag the outlined stamp to the desired location. This placement can be reused for the batch.'))
        self.scene = QGraphicsScene(self)
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHints(self.view.renderHints())
        self.view.setDragMode(QGraphicsView.RubberBandDrag)
        bg = QGraphicsPixmapItem(QPixmap(str(image_path)))
        self.scene.addItem(bg)
        # Default preview position: upper-right with a little margin.
        w, h = STAMP_W*self.scale_factor, STAMP_H*self.scale_factor
        x = max(0, pix.width-w-22*self.scale_factor); y = 22*self.scale_factor
        self.stamp_item = DraggableStamp(QRectF(0, 0, w, h))
        self.stamp_item.setPos(x, y)
        self.scene.addItem(self.stamp_item)
        self.scene.setSceneRect(QRectF(0, 0, pix.width, pix.height))
        layout.addWidget(self.view, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton('Cancel'); cancel.clicked.connect(self.reject)
        use = QPushButton('Use this placement'); use.clicked.connect(self.accept)
        buttons.addWidget(cancel); buttons.addWidget(use)
        layout.addLayout(buttons)

    def normalized_position(self):
        p = self.stamp_item.pos()
        return (p.x()/self.scale_factor, p.y()/self.scale_factor)

    def closeEvent(self, event):
        try: self.pixmap_path.unlink(missing_ok=True)
        except Exception: pass
        super().closeEvent(event)

class StamperWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('SCDOT Submittal Stamper 2.0')
        self.resize(980, 800)
        self.signature_path = None
        self.manual_position = None
        self.build_ui()

    def build_ui(self):
        central = QWidget(); self.setCentralWidget(central)
        layout = QVBoxLayout(central); layout.setSpacing(10)
        title = QLabel('SCDOT SUBMITTAL STAMPER')
        title.setFont(QFont('Segoe UI', 18, QFont.Bold))
        subtitle = QLabel('Local PDF batch stamping • Adjustable size • Collision-aware placement')
        subtitle.setStyleSheet('color:#64748b;')
        layout.addWidget(title); layout.addWidget(subtitle)

        fg = QGroupBox('1. PDF documents'); fl = QVBoxLayout(fg)
        self.files = PDFList(); self.files.setMinimumHeight(150)
        fl.addWidget(self.files)
        row = QHBoxLayout()
        for label, fn in [('Add PDFs', self.add_files), ('Add Folder', self.add_folder), ('Remove Selected', self.remove_selected), ('Clear', self.files.clear)]:
            b=QPushButton(label); b.clicked.connect(fn); row.addWidget(b)
        fl.addLayout(row); layout.addWidget(fg)

        settings = QHBoxLayout()
        rg=QGroupBox('2. Review stamp'); rf=QFormLayout(rg)
        self.status=QComboBox(); self.status.addItems(STATUS_OPTIONS); rf.addRow('Review status:', self.status)
        self.date_field=QLineEdit(date.today().strftime('%m/%d/%Y')); rf.addRow('Stamp date:', self.date_field)
        self.signer=QLineEdit('Concrete Supervisor'); rf.addRow('Signer title:', self.signer)
        self.signature_label=QLabel('No signature image loaded')
        sb=QPushButton('Load Authorized Signature Image'); sb.clicked.connect(self.load_signature)
        rf.addRow(sb,self.signature_label)
        settings.addWidget(rg,1)

        pg=QGroupBox('3. Size, placement & output'); pf=QFormLayout(pg)
        self.size_slider=QSlider(Qt.Horizontal); self.size_slider.setRange(40,100); self.size_slider.setValue(85)
        self.size_value=QLabel('85%'); self.size_slider.valueChanged.connect(lambda v:self.size_value.setText(f'{v}%'))
        sr=QHBoxLayout(); sr.addWidget(self.size_slider,1); sr.addWidget(self.size_value); pf.addRow('Stamp size:',sr)
        self.placement=QComboBox(); self.placement.addItems(['Automatic - avoid existing content','Top Right','Top Left','Bottom Right','Bottom Left']); pf.addRow('Placement:',self.placement)
        self.manual_check=QCheckBox('Use manually positioned stamp from preview for every PDF')
        self.preview_button=QPushButton('Preview & Move Stamp…'); self.preview_button.clicked.connect(self.preview_stamp)
        pf.addRow(self.preview_button); pf.addRow(self.manual_check)
        self.scope=QComboBox(); self.scope.addItems(['First page only','Every page']); pf.addRow('Apply stamp to:',self.scope)
        self.output=QLineEdit(str(Path.home()/'Documents'/'SCDOT Stamped PDFs'))
        browse=QPushButton('Browse…'); browse.clicked.connect(self.choose_output)
        orow=QHBoxLayout(); orow.addWidget(self.output); orow.addWidget(browse); pf.addRow('Output folder:',orow)
        settings.addWidget(pg,1); layout.addLayout(settings)

        note=QLabel('Automatic placement scores whitespace using selectable text, vector drawings, and image regions. Scanned-page images are treated as occupied; OCR is not yet used to identify blank areas within a scan. Review the preview and output before issuing official documents.')
        note.setWordWrap(True); note.setStyleSheet('color:#64748b;'); layout.addWidget(note)
        self.progress=QProgressBar(); layout.addWidget(self.progress)
        bottom=QHBoxLayout(); self.count_label=QLabel('0 PDFs selected'); bottom.addWidget(self.count_label); bottom.addStretch()
        self.process_button=QPushButton('PROCESS ALL PDFs'); self.process_button.setMinimumHeight(44)
        self.process_button.setStyleSheet('QPushButton{background:#8c1f2d;color:white;font-weight:bold;padding:10px 24px;border-radius:6px} QPushButton:disabled{background:#94a3b8}')
        self.process_button.clicked.connect(self.process_all); bottom.addWidget(self.process_button); layout.addLayout(bottom)
        self.files.model().rowsInserted.connect(self.update_count); self.files.model().rowsRemoved.connect(self.update_count)

    def update_count(self,*a): self.count_label.setText(f'{self.files.count()} PDFs selected')
    def add_files(self):
        fs,_=QFileDialog.getOpenFileNames(self,'Select PDF files','','PDF files (*.pdf)')
        for f in fs:self.files.add_pdf(f)
        self.update_count()
    def add_folder(self):
        d=QFileDialog.getExistingDirectory(self,'Select folder containing PDFs')
        if d:
            for f in sorted(Path(d).glob('*.pdf')):self.files.add_pdf(f)
        self.update_count()
    def remove_selected(self):
        for it in self.files.selectedItems():self.files.takeItem(self.files.row(it))
        self.update_count()
    def choose_output(self):
        d=QFileDialog.getExistingDirectory(self,'Choose output folder',self.output.text())
        if d:self.output.setText(d)
    def load_signature(self):
        p,_=QFileDialog.getOpenFileName(self,'Load authorized signature image','','Images (*.png *.jpg *.jpeg *.bmp)')
        if p:self.signature_path=p;self.signature_label.setText(Path(p).name)

    def preview_stamp(self):
        if not self.files.count():
            QMessageBox.warning(self,'No PDFs','Add a PDF first to preview placement.');return
        p=self.files.item(0).data(Qt.UserRole)
        dlg=PreviewDialog(p,self)
        if dlg.exec():
            self.manual_position=dlg.normalized_position()
            self.manual_check.setChecked(True)

    def stamp_size(self,page):
        s=self.size_slider.value()/100.0
        w,h=STAMP_W*s,STAMP_H*s
        # Keep the stamp within page bounds, retaining proportions.
        fit=min(1.0,(page.rect.width-2*MARGIN)/w,(page.rect.height-2*MARGIN)/h)
        return w*fit,h*fit,s*fit

    def content_rects(self,page):
        rects=[]
        # Text blocks/spans: use individual line rectangles for tighter collision estimates.
        try:
            data=page.get_text('dict')
            for block in data.get('blocks',[]):
                if 'lines' in block:
                    for line in block['lines']:
                        r=fitz.Rect(line['bbox'])
                        if not r.is_empty:rects.append((r,3.0))
                elif block.get('type')==1:
                    r=fitz.Rect(block['bbox'])
                    if not r.is_empty:rects.append((r,5.0))
        except Exception:pass
        # Vector drawings include form borders, rules, and table lines.
        try:
            for drawing in page.get_drawings():
                r=fitz.Rect(drawing['rect'])
                if not r.is_empty:rects.append((r,1.5))
        except Exception:pass
        # Image rectangles (e.g. scanned form pages) count as occupied.
        try:
            for img in page.get_image_info(xrefs=True):
                r=fitz.Rect(img['bbox'])
                if not r.is_empty:rects.append((r,6.0))
        except Exception:pass
        return rects

    def auto_position(self,page,w,h):
        pr=page.rect; rects=self.content_rects(page)
        # Search a grid of plausible positions; penalize intersections and proximity.
        xs=[MARGIN, pr.width-w-MARGIN, (pr.width-w)/2]
        ys=[MARGIN, pr.height-h-MARGIN, (pr.height-h)/2]
        # More granular scan to find pockets of whitespace.
        step=max(24,min(w,h)/3)
        x=MARGIN
        while x+w<=pr.width-MARGIN:
            xs.append(x);x+=step
        y=MARGIN
        while y+h<=pr.height-MARGIN:
            ys.append(y);y+=step
        candidates=[]
        seen=set()
        for yy in ys:
            for xx in xs:
                xx=max(MARGIN,min(xx,pr.width-w-MARGIN));yy2=max(MARGIN,min(yy,pr.height-h-MARGIN))
                key=(round(xx,1),round(yy2,1))
                if key in seen:continue
                seen.add(key); candidates.append(fitz.Rect(xx,yy2,xx+w,yy2+h))
        # Preferred-corner tie-breaker based on selected corner.
        preferred=self.placement.currentText()
        def score(candidate):
            total=0.0
            for r,weight in rects:
                inter=candidate & r
                if not inter.is_empty:
                    total += inter.get_area()*weight
                # Add a modest proximity penalty to avoid tight adjacency.
                expanded=fitz.Rect(r.x0-5,r.y0-5,r.x1+5,r.y1+5)
                near=candidate & expanded
                if not near.is_empty and inter.is_empty: total += near.get_area()*0.04
            if preferred=='Top Right': target=(pr.width-w-MARGIN,MARGIN)
            elif preferred=='Top Left':target=(MARGIN,MARGIN)
            elif preferred=='Bottom Right':target=(pr.width-w-MARGIN,pr.height-h-MARGIN)
            elif preferred=='Bottom Left':target=(MARGIN,pr.height-h-MARGIN)
            else:target=(pr.width-w-MARGIN,MARGIN)
            total += (abs(candidate.x0-target[0])+abs(candidate.y0-target[1]))*0.35
            return total
        candidates.sort(key=score)
        best=candidates[0] if candidates else fitz.Rect(MARGIN,MARGIN,MARGIN+w,MARGIN+h)
        collision=sum((best & r).get_area()*weight for r,weight in rects if not (best & r).is_empty)
        return best, collision

    def draw_stamp(self,page,rect,scale):
        x0,y0=rect.x0,rect.y0;w,h=rect.width,rect.height
        # Scale typography relative to base stamp size.
        s=min(w/STAMP_W,h/STAMP_H)
        page.draw_rect(rect,color=RED,width=1.15*s,overlay=True)
        page.insert_text((x0+9*s,y0+25*s),'SCDOT',fontsize=19*s,fontname='hebo',color=RED,overlay=True)
        page.insert_text((x0+99*s,y0+17*s),'RESEARCH AND MATERIALS:',fontsize=8.3*s,fontname='hebo',color=RED,overlay=True)
        page.insert_text((x0+132*s,y0+30*s),'LABORATORY',fontsize=8.3*s,fontname='hebo',color=RED,overlay=True)
        start_y=y0+53*s;gap=24.5*s;bs=17*s
        for i,label in enumerate(STATUS_OPTIONS):
            yy=start_y+i*gap; box=fitz.Rect(x0+8*s,yy-12*s,x0+8*s+bs,yy-12*s+bs)
            page.draw_rect(box,color=RED,width=1.1*s,overlay=True)
            if i==self.status.currentIndex():
                page.draw_line((box.x0+3*s,box.y0+8*s),(box.x0+7*s,box.y0+13*s),color=RED,width=1.8*s,overlay=True)
                page.draw_line((box.x0+7*s,box.y0+13*s),(box.x1-2*s,box.y0+3*s),color=RED,width=1.8*s,overlay=True)
            page.insert_text((x0+34*s,yy+1*s),label,fontsize=(7.2 if i==3 else 8.4)*s,fontname='helv',color=RED,overlay=True)
        base=y0+h-27*s
        page.draw_line((x0+8*s,base),(x0+w-8*s,base),color=RED,width=1*s,overlay=True)
        page.insert_text((x0+8*s,base+14*s),(self.signer.text().strip() or 'CONCRETE SUPERVISOR').upper(),fontsize=8*s,fontname='hebo',color=RED,overlay=True)
        page.insert_text((x0+w-57*s,base+14*s),'DATE',fontsize=8*s,fontname='hebo',color=RED,overlay=True)
        page.insert_text((x0+w-57*s,base+27*s),self.date_field.text().strip(),fontsize=7.5*s,fontname='helv',color=RED,overlay=True)
        if self.signature_path:
            sig=fitz.Rect(x0+10*s,base-21*s,x0+w-67*s,base-2*s)
            page.insert_image(sig,filename=self.signature_path,keep_proportion=True,overlay=True)

    def process_all(self):
        if not self.files.count():QMessageBox.warning(self,'No PDFs','Add one or more PDFs first.');return
        if not self.date_field.text().strip():QMessageBox.warning(self,'Missing date','Enter a stamp date.');return
        out=Path(self.output.text()).expanduser()
        try:out.mkdir(parents=True,exist_ok=True)
        except Exception as e:QMessageBox.critical(self,'Output folder error',str(e));return
        self.process_button.setEnabled(False);self.progress.setMaximum(self.files.count());self.progress.setValue(0)
        success=[];failures=[];warnings=[]
        for i in range(self.files.count()):
            src=Path(self.files.item(i).data(Qt.UserRole))
            try:
                doc=fitz.open(src)
                if doc.is_encrypted:raise ValueError('PDF is password-protected')
                indices=range(len(doc)) if self.scope.currentIndex()==1 else range(min(1,len(doc)))
                for page_no in indices:
                    page=doc[page_no];w,h,scale=self.stamp_size(page)
                    if self.manual_check.isChecked() and self.manual_position:
                        x,y=self.manual_position
                        # Preview coordinates are normalized to page dimensions; clamp for each page.
                        x=max(MARGIN,min(x,page.rect.width-w-MARGIN));y=max(MARGIN,min(y,page.rect.height-h-MARGIN))
                        rect=fitz.Rect(x,y,x+w,y+h);collision=0
                    elif self.placement.currentIndex()==0:
                        rect,collision=self.auto_position(page,w,h)
                    else:
                        corners=[(page.rect.width-w-MARGIN,MARGIN),(MARGIN,MARGIN),(page.rect.width-w-MARGIN,page.rect.height-h-MARGIN),(MARGIN,page.rect.height-h-MARGIN)]
                        x,y=corners[self.placement.currentIndex()-1];rect=fitz.Rect(x,y,x+w,y+h);collision=0
                    self.draw_stamp(page,rect,scale)
                    if collision>1500:warnings.append(f'{src.name}, page {page_no+1}: no clear area found; stamp may overlap content')
                dest=out/f'{src.stem}_stamped.pdf';n=1
                while dest.exists():dest=out/f'{src.stem}_stamped_{n}.pdf';n+=1
                doc.save(dest,garbage=4,deflate=True);doc.close();success.append(dest.name)
            except Exception as e:failures.append(f'{src.name}: {e}')
            self.progress.setValue(i+1);QApplication.processEvents()
        self.process_button.setEnabled(True)
        msg=f'Completed.\n\nSuccessful: {len(success)}\nFailed: {len(failures)}\n\nOutput folder:\n{out}'
        if warnings:msg+='\n\nPlacement warnings (review these PDFs):\n'+'\n'.join(warnings[:10])
        if failures:msg+='\n\nFailures:\n'+'\n'.join(failures[:10])
        QMessageBox.information(self,'Batch processing finished',msg)

def main():
    app=QApplication(sys.argv);app.setStyle('Fusion');w=StamperWindow();w.show();sys.exit(app.exec())

if __name__=='__main__':main()
