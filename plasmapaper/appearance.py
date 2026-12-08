from pathlib import Path
from PyQt6.QtCore import Qt, QRectF, QSize, QByteArray
from PyQt6.QtWidgets import QPushButton, QLabel, QSizePolicy
from PyQt6.QtGui import QColor, QPalette, QPainter, QPixmap, QIcon
from functools import lru_cache

class ElidedLabel(QLabel):
    def __init__(self,text='',parent=None):
        super().__init__(text,parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        text=self.fontMetrics().elidedText(self.text(),Qt.TextElideMode.ElideMiddle,self.contentsRect().width())
        painter.drawText(self.contentsRect(),Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,text)


class Button(QPushButton):
    def __init__(self,text='',parent=None):
        super().__init__(text,parent)
        self.setFixedHeight(36)
        self.setIconSize(QSize(18,18))

    def sizeHint(self):
        if self.property('iconOnly'):
            return QSize(self.height(),self.height())
        hint=super().sizeHint()
        content=max((self.fontMetrics().horizontalAdvance(line) for line in self.text().splitlines()),default=0)
        if not self.icon().isNull():content+=self.iconSize().width()+8
        return QSize(max(hint.width(),self.height(),content+32),self.height())

    def minimumSizeHint(self):
        return self.sizeHint()


DARK = dict(page='#141414', surface='#1d1d1d', field='#181818', raised='#272727',
            selected='#313131', text='#e8e8e8', muted='#b9b9b9', dim='#969696',
            line='#353535', focus='#aaaaa0', primary='#e8e8e3', primary_text='#191919',
            danger='#ff9898', success='#afd0b1')
LIGHT = dict(page='#f5f5f3', surface='#ffffff', field='#f0f0ed', raised='#e9e9e6',
             selected='#e2e2dd', text='#191919', muted='#555550', dim='#686862',
             line='#d5d5cf', focus='#74746b', primary='#292929', primary_text='#ffffff',
             danger='#b32e35', success='#3c6945')


def palette(tokens):
    p = QPalette()
    for role, key in ((QPalette.ColorRole.Window,'page'),(QPalette.ColorRole.WindowText,'text'),
                      (QPalette.ColorRole.Base,'field'),(QPalette.ColorRole.AlternateBase,'surface'),
                      (QPalette.ColorRole.Text,'text'),(QPalette.ColorRole.Button,'raised'),
                      (QPalette.ColorRole.ButtonText,'text'),(QPalette.ColorRole.Highlight,'selected'),
                      (QPalette.ColorRole.HighlightedText,'text'),(QPalette.ColorRole.ToolTipBase,'raised'),
                      (QPalette.ColorRole.ToolTipText,'text'),(QPalette.ColorRole.PlaceholderText,'dim')):
        p.setColor(role,QColor(tokens[key]))
    p.setColor(QPalette.ColorGroup.Disabled,QPalette.ColorRole.Text,QColor(tokens['dim']))
    p.setColor(QPalette.ColorGroup.Disabled,QPalette.ColorRole.ButtonText,QColor(tokens['dim']))
    return p


def stylesheet(t):
    t = {**t, 'chevron': str(Path(__file__).parent / 'assets/chevron.svg')}
    return '''
QFrame#modalCard {background: %(surface)s; border: 1px solid %(line)s; border-radius: 12px;}
QLabel#modalTitle {font-size: 18px; font-weight: 600;}
QLabel#modalError {color: %(danger)s;}
QLineEdit {background: %(field)s; border: 1px solid %(line)s; border-radius: 8px; min-height: 20px; padding: 7px 10px; selection-background-color: %(selected)s; selection-color: %(text)s;}
QTreeView#imageBrowser {background: %(field)s; border: 1px solid %(line)s; border-radius: 8px; padding: 6px; outline: none;}
QTreeView::item {height: 30px; border-radius: 5px;}
QTreeView::item:selected {background: %(selected)s; color: %(text)s;}
QLabel#filePreview {background: %(field)s; border: 1px solid %(line)s; border-radius: 8px;}
QMainWindow, QWidget#shell {background: %(page)s; color: %(text)s;}
QWidget {outline: none; font-family: "Noto Sans", "Segoe UI", sans-serif; font-size: 13px; color: %(text)s;}
QFrame#sidebar, QFrame#inspector {background: %(surface)s; border: none;}
QFrame#sidebar {border-right: 1px solid %(line)s;}
QFrame#inspector {border-left: 1px solid %(line)s;}
QFrame#topbar, QFrame#bottomBar {background: %(surface)s; border: none;}
QFrame#topbar {border-bottom: 1px solid %(line)s;}
QFrame#bottomBar {border-top: 1px solid %(line)s;}
QFrame#inspectorActions {background: %(surface)s; border-top: 1px solid %(line)s;}
QFrame#divider {background: %(line)s; border: none; max-height: 1px;}
QLabel {background: transparent; border: none;}
QLabel[role="muted"] {color: %(muted)s;}
QLabel[role="caption"] {color: %(dim)s; font-size: 11px;}
QLabel[role="panelTitle"] {font-size: 13px; font-weight: 600;}
QLabel[role="section"] {color: %(dim)s; font-size: 11px; font-weight: 600;}
QLabel#brand {font-size: 18px; font-weight: 600; letter-spacing: -0.6px;}
QLabel#profileTitle {font-size: 23px; font-weight: 600;}
QLabel#inspectorTitle {font-size: 16px; font-weight: 600;}
QLabel#fileName {font-size: 12px; font-weight: 500;}
QLabel#stateBadge {background: %(selected)s; color: %(muted)s; padding: 4px 9px; border-radius: 10px; font-size: 11px;}
QPushButton {background: %(raised)s; border: none; border-radius: 8px; padding: 8px 16px; min-height: 20px;}
QPushButton:hover {background: %(selected)s;}
QPushButton:pressed {background: %(field)s;}
QPushButton:disabled {color: %(dim)s; background: %(surface)s;}
QPushButton[variant="ghost"] {background: transparent;}
QPushButton[variant="ghost"]:hover {background: %(raised)s;}
QPushButton[variant="primary"] {background: %(primary)s; color: %(primary_text)s; font-weight: 600; padding-left: 20px; padding-right: 20px;}
QPushButton[variant="primary"]:hover {background: %(muted)s;}
QPushButton[variant="primary"]:pressed {background: %(focus)s;}
QPushButton[variant="primary"]:disabled {background: %(raised)s; color: %(dim)s;}
QPushButton[iconOnly="true"] {padding: 0; min-height: 0; min-width: 0;}
QPushButton[variant="view"] {background: transparent; color: %(dim)s; padding: 6px 16px; min-height: 0;}
QPushButton[variant="view"]:checked {background: %(selected)s; color: %(text)s;}
QPushButton[variant="toggle"] {background: %(field)s; color: %(muted)s;}
QPushButton[variant="toggle"]:hover {background: %(raised)s;}
QPushButton[variant="toggle"]:checked {background: %(selected)s; color: %(text)s;}
QPushButton[variant="displayTab"] {background: %(surface)s; text-align: left; font-size: 11px; padding: 10px 12px;}
QPushButton[variant="displayTab"]:checked {background: %(selected)s;}
QPushButton#windowClose:hover {background: #b93843;}
QComboBox, QSpinBox, QDoubleSpinBox {background: %(field)s; border: 1px solid %(line)s; border-radius: 8px; min-height: 20px; padding: 7px 10px; selection-background-color: %(selected)s; selection-color: %(text)s;}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {border-color: %(dim)s;}
QComboBox {padding-right: 25px;}
QComboBox::drop-down {width: 24px; border: none;}
QComboBox::down-arrow {image: url("%(chevron)s"); width: 12px; height: 12px;}
QComboBox QAbstractItemView {background: %(surface)s; color: %(text)s; border: 1px solid %(line)s; padding: 5px; selection-background-color: %(selected)s; outline: none;}
QListWidget#profiles {background: transparent; border: 1px solid transparent; outline: none; padding: 0;}
QCheckBox {spacing: 8px; font-size: 12px;}
QSlider::groove:horizontal {height: 3px; background: %(line)s; border-radius: 1px;}
QSlider::sub-page:horizontal {background: %(muted)s; border-radius: 1px;}
QSlider::handle:horizontal {width: 12px; height: 12px; margin: -5px 0; border-radius: 7px; background: %(primary)s; border: 1px solid %(focus)s;}
QScrollArea {background: transparent; border: none;}
QWidget#displayStripContent {background: %(page)s;}
QWidget#inspectorContent {background: %(surface)s;}
QScrollBar:horizontal {background: transparent; height: 6px;}
QScrollBar::handle:horizontal {background: %(line)s; border-radius: 3px; min-width: 20px;}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {width: 0;}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {background: transparent;}
QScrollBar:vertical {background: transparent; width: 7px; margin: 2px;}
QScrollBar::handle:vertical {background: %(line)s; border-radius: 3px; min-height: 24px;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height: 0;}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background: transparent;}
QMenu {background: %(surface)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 8px; padding: 5px;}
QMenu::item {padding: 8px 20px; border-radius: 5px;}
QMenu::item:selected {background: %(selected)s;}
QMenu::separator {height: 1px; background: %(line)s; margin: 4px 8px;}
QToolTip {background: %(raised)s; color: %(text)s; border: 1px solid %(line)s; padding: 6px;}
QSplitter::handle {background: %(line)s; width: 1px;}
''' % t


LUCIDE_NAMES = {'plus':'plus', 'more':'ellipsis', 'monitor':'monitor', 'image':'image',
                'flip_horizontal':'flip-horizontal', 'flip_vertical':'flip-vertical', 'undo':'undo-2', 'redo':'redo-2', 'refresh':'refresh-cw', 'check':'check',
                'minimize':'minus', 'maximize':'square', 'restore':'copy', 'close':'x', 'sun':'sun', 'moon':'moon'}


@lru_cache(maxsize=64)
def icon(kind, color='#b9b9b9'):
    source = Path(__file__).parent/'assets/lucide'/(LUCIDE_NAMES[kind]+'.svg')
    svg = source.read_text().replace('currentColor',color)
    svg = svg.replace('width="24"','width="48"').replace('height="24"','height="48"')
    pixmap = QPixmap()
    pixmap.loadFromData(QByteArray(svg.encode()),"SVG")
    return QIcon(pixmap)
