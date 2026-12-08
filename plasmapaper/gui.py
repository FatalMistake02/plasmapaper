import copy
import uuid
import time
import json
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF, QTimer, QFileSystemWatcher, QThread, pyqtSignal, QSize, QPointF, QEvent, QRect, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QImage, QImageReader, QIcon, QAction, QKeySequence, QPainterPath, QFont
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QListWidget, QListWidgetItem, QFrame, QFormLayout, QComboBox,
    QDoubleSpinBox, QSpinBox, QCheckBox, QFileDialog,
    QMenu, QScrollArea, QSlider, QStyledItemDelegate, QStyle,
    QAbstractSpinBox, QSizePolicy, QGraphicsOpacityEffect)
from .appearance import DARK, LIGHT, palette, stylesheet, icon, Button, ElidedLabel
from . import plasma, modals, engine, engine_gui, engine_preview, profile_previews
from .chrome import TitleBar, create_grips, place_grips
from .core import MODES, default_spec, compose, monitor_match, preview_source
from .motion import StatusButton, RevealSlot, AnimatedMenu, AnimatedIconButton, motion_enabled, fade_in
from .desktop import sync_desktop


class Worker(QThread):
    completed = pyqtSignal(object)
    partial = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.completed.emit(self.fn())
        except Exception as exc:
            self.failed.emit(str(exc))


class StartupSwitch(QCheckBox):
    def __init__(self, text, window):
        super().__init__(text)
        self.window = window
        self.setMinimumHeight(28)

    def sizeHint(self):
        return QSize(185, 30)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        t = self.window.tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, (self.height()-18)/2, 32, 18)
        p.setPen(QPen(QColor(t['line']), 1))
        p.setBrush(QColor(t['primary'] if self.isChecked() else t['raised']))
        p.drawRoundedRect(track, 9, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t['primary_text'] if self.isChecked() else t['muted']))
        p.drawEllipse(QRectF(track.x()+(17 if self.isChecked() else 3),track.y()+3,12,12))
        p.setPen(QColor(t['text']))
        p.drawText(self.rect().adjusted(42,0,0,0),Qt.AlignmentFlag.AlignVCenter,self.text())


class ZoomSlider(QSlider):
    def __init__(self, window):
        super().__init__(Qt.Orientation.Horizontal)
        self.window = window
        self.setFixedHeight(22)

    def paintEvent(self, event):
        t = self.window.tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = 8 + (self.width()-16)*(self.value()-self.minimum())/max(1,self.maximum()-self.minimum())
        y = self.height()/2
        p.setPen(QPen(QColor(t['line']),3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(8,y),QPointF(self.width()-8,y))
        p.setPen(QPen(QColor(t['muted']),3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(8,y),QPointF(x,y))
        p.setPen(QPen(QColor(t['focus']),1));p.setBrush(QColor(t['primary']))
        p.drawEllipse(QPointF(x,y),6,6)
    def move_to(self, event):
        self.setValue(QStyle.sliderValueFromPosition(self.minimum(),self.maximum(),round(event.position().x())-8,max(1,self.width()-16)))
        event.accept()

    def mousePressEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.setFocus();self.setSliderDown(True);self.move_to(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():self.move_to(event)
        else:super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.move_to(event);self.setSliderDown(False)
        else:super().mouseReleaseEvent(event)


class ProfileDelegate(QStyledItemDelegate):
    def __init__(self,window):
        super().__init__(window)
        self.window=window

    def sizeHint(self,option,index):
        return QSize(194,128)

    def paint(self,painter,option,index):
        t=self.window.tokens
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        selected=bool(option.state & QStyle.StateFlag.State_Selected)
        hover=bool(option.state & QStyle.StateFlag.State_MouseOver)
        r=QRectF(option.rect).adjusted(1,1,-1,-1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t['selected'] if selected else t['raised'] if hover else t['surface']))
        painter.drawRoundedRect(r,10,10)
        art=QRectF(r.x()+8,r.y()+8,r.width()-16,80)
        path=QPainterPath();path.addRoundedRect(art,6,6)
        painter.setClipPath(path)
        painter.fillRect(art,QColor(t['field']))
        pix=self.window.profile_thumbs.get(index.data(Qt.ItemDataRole.UserRole))
        if pix:
            scaled=pix.scaled(art.size().toSize(),Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(round(art.center().x()-scaled.width()/2),round(art.center().y()-scaled.height()/2),scaled)
        else:
            icon('image',t['dim']).paint(painter,art.adjusted(65,25,-65,-25).toRect())
        painter.setClipping(False)
        text_rect=QRectF(r.x()+12,r.y()+94,r.width()-38,22)
        font=painter.font();font.setPixelSize(12);font.setWeight(QFont.Weight.Medium)
        painter.setFont(font);painter.setPen(QColor(t['text']))
        painter.drawText(text_rect,Qt.AlignmentFlag.AlignVCenter,painter.fontMetrics().elidedText(index.data(),Qt.TextElideMode.ElideRight,int(text_rect.width())))
        if index.data(Qt.ItemDataRole.UserRole+2):
            painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor(t['success']))
            painter.drawEllipse(QPointF(r.right()-16,r.y()+105),3,3)
        painter.restore()


class DisplayMap(QWidget):
    selected = pyqtSignal(int)

    def __init__(self,window):
        super().__init__()
        self.window=window
        self.setMinimumHeight(240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Display layout. Use left and right arrow keys to select a monitor.")
        self.live,self.specs,self.thumbs,self.rects=[],[],{},[]
        self.index=0
        self.image_keys={}
        self.old_thumbs={}
        self.transition=1.
        from PyQt6.QtCore import QVariantAnimation, QEasingCurve
        self.animation=QVariantAnimation(self)
        self.animation.setStartValue(0.)
        self.animation.setEndValue(1.)
        self.animation.setDuration(140)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.animate_frame)
        self.animation.finished.connect(self.old_thumbs.clear)

    def animate_frame(self,value):
        self.transition=value
        self.update()

    def set_thumbs(self,thumbs):
        from .motion import motion_enabled
        self.animation.stop()
        self.old_thumbs=self.thumbs
        self.thumbs=thumbs
        if self.old_thumbs and motion_enabled():
            self.animation.start()
        else:
            self.transition=1.
            self.old_thumbs={}
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t=self.window.tokens
        p.fillRect(self.rect(),QColor(t['page']))
        if not self.live:
            p.setPen(QColor(t['muted']))
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"No connected displays")
            return
        minx=min(m['geometry'][0] for m in self.live)
        miny=min(m['geometry'][1] for m in self.live)
        maxx=max(m['geometry'][0]+m['geometry'][2] for m in self.live)
        maxy=max(m['geometry'][1]+m['geometry'][3] for m in self.live)
        scale=min((self.width()-24)/max(1,maxx-minx),(self.height()-24)/max(1,maxy-miny))
        ox=(self.width()-(maxx-minx)*scale)/2
        oy=(self.height()-(maxy-miny)*scale)/2
        self.rects=[]
        for i,m in enumerate(self.live):
            x,y,w,h=m['geometry']
            rect=QRectF(ox+(x-minx)*scale,oy+(y-miny)*scale,w*scale,h*scale)
            self.rects.append(rect)
            path=QPainterPath();path.addRoundedRect(rect,3,3)
            p.setClipPath(path)
            p.fillRect(rect,QColor(self.specs[i]['color']) if i<len(self.specs) else QColor(t['field']))
            if self.old_thumbs.get(i) and self.transition<1:
                p.drawPixmap(rect.toRect(),self.old_thumbs[i])
            if self.thumbs.get(i):
                p.setOpacity(self.transition if self.old_thumbs.get(i) else 1.)
                p.drawPixmap(rect.toRect(),self.thumbs[i])
                p.setOpacity(1.)
            p.setPen(QPen(QColor(t['focus'] if i==self.index else t['line']),1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(0.5,0.5,-0.5,-0.5),3,3)
            p.setClipping(False)
    def mousePressEvent(self,event):
        self.setFocus()
        for i,rect in enumerate(self.rects):
            if rect.contains(event.position()):
                self.selected.emit(i)
                break

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Left,Qt.Key.Key_Right) and self.live:
            self.selected.emit((self.index+(1 if event.key()==Qt.Key.Key_Right else -1))%len(self.live))
        else:
            super().keyPressEvent(event)


class Window(QMainWindow):
    def __init__(self, store, once=False):
        super().__init__()
        self.once = once
        self.once_completed = False
        self.store = store
        self.state = store.load()
        self.live, self.specs, self.entries = [], [], []
        self.profile_id = None
        self.loaded_profile = None
        primary = QApplication.primaryScreen()
        self.selected_connector = primary.name() if primary else None
        self.dirty = False
        self.baseline = []
        self.edit_snapshot = []
        self.undo_stack, self.redo_stack = [], []
        self.last_edit = None
        self.frame_cache = {}
        self.busy = False
        self.topology_stale = False
        self.loading = False
        self.worker = None
        self.preview_worker = None
        self.preview_revision = 0
        self.preview_cache = {}
        self.profile_thumbs = {}
        self.profile_thumb_versions = {}
        self.profile_disk_versions = {}
        self.dark_appearance = QApplication.palette().window().color().lightness() < 128
        QApplication.setStyle("Fusion")
        QApplication.setEffectEnabled(Qt.UIEffect.UI_AnimateMenu,False)
        QApplication.setEffectEnabled(Qt.UIEffect.UI_FadeMenu,False)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("PlasmaPaper")
        self.setWindowIcon(QIcon(str(Path(__file__).parent / "assets/plasmapaper.svg")))
        self.modal = None
        self.resize(1180, 760)
        self.setMinimumSize(1000, 660)
        self.feedback_timer = QTimer(self)
        self.feedback_timer.setSingleShot(True)
        self.feedback_timer.timeout.connect(lambda:self.report(""))
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(45)
        self.preview_timer.timeout.connect(self.make_previews)
        self.build()
        self.resize_grips = create_grips(self)
        place_grips(self)
        self.populate_profiles()
        self.refresh(initial=True)
        self.state_timer=QTimer(self)
        self.state_timer.setSingleShot(True)
        self.state_timer.setInterval(100)
        self.state_timer.timeout.connect(self.sync_external_state)
        self.store.root.mkdir(parents=True,exist_ok=True)
        self.state_watcher=QFileSystemWatcher([str(self.store.root)],self)
        self.state_watcher.directoryChanged.connect(lambda _:self.state_timer.start())
        app = QApplication.instance()
        app.screenAdded.connect(lambda _: self.topology_changed())
        app.screenRemoved.connect(lambda _: self.topology_changed())
        self.observed_screens = set()
        self.watch_screens()
        self.tray=None
        self.quitting=False
        if not self.once:
            from PyQt6.QtWidgets import QSystemTrayIcon
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray=QSystemTrayIcon(self.windowIcon(),self)
                menu=QMenu(self)
                menu.addAction('Open PlasmaPaper',self.show_from_tray)
                menu.addSeparator()
                menu.addAction('Quit',self.quit_app)
                self.tray.setContextMenu(menu)
                self.tray.activated.connect(lambda reason:self.show_from_tray() if reason==QSystemTrayIcon.ActivationReason.Trigger else None)
                self.tray.show()

    def show_from_tray(self):
        self.showNormal();self.raise_();self.activateWindow()

    def quit_app(self):
        self.quitting=True
        if not self.close():self.quitting=False

    def build(self):
        self.tokens = DARK if self.dark_appearance else LIGHT
        self.icon_buttons = []
        central = QWidget()
        central.setObjectName("shell")
        root = QVBoxLayout(central)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)

        top = TitleBar(self)
        self.title_bar = top
        bar = QHBoxLayout(top)
        bar.setContentsMargins(14,7,6,7)
        bar.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(30,30))
        logo.setAccessibleName("PlasmaPaper logo")
        logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bar.addWidget(logo)
        bar.addSpacing(2)
        brand = QLabel("PlasmaPaper")
        brand.setObjectName("brand")
        brand.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bar.addWidget(brand)
        bar.addStretch()
        self.refresh_button = self.tool_button("Refresh displays", "refresh", self.refresh, icon_only=True)
        bar.addWidget(self.refresh_button)
        self.appearance_button = self.tool_button("Switch light / dark appearance", "theme", self.toggle_appearance, icon_only=True)
        bar.addWidget(self.appearance_button)
        bar.addSpacing(12)
        self.minimize_button = self.tool_button("Minimize", "minimize", self.showMinimized, icon_only=True)
        self.maximize_button = self.tool_button("Maximize", "maximize", self.toggle_maximized, icon_only=True)
        self.maximize_button.setIconSize(QSize(14,14))
        self.close_button = self.tool_button("Close", "close", self.close, icon_only=True)
        self.close_button.setObjectName("windowClose")
        self.close_button.installEventFilter(top)
        for button in (self.minimize_button,self.maximize_button,self.close_button):
            button.setFixedSize(34,34)
            bar.addWidget(button)
        root.addWidget(top)

        body = QHBoxLayout()
        body.setSpacing(0)
        body.setContentsMargins(0,0,0,0)
        sidebar = QFrame()
        self.sidebar = sidebar
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(228)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14,16,14,16)
        side.setSpacing(12)
        side_head = QHBoxLayout()
        side_head.addWidget(self.label("Profiles", "panelTitle"))
        side_head.addStretch()
        self.new_button = self.tool_button("New from desktop", "plus", self.new_profile, icon_only=True)
        side_head.addWidget(self.new_button)
        side.addLayout(side_head)
        self.profiles = QListWidget()
        self.profiles.setObjectName("profiles")
        self.profiles.setAccessibleName("Saved wallpaper profiles")
        self.profiles.setSpacing(5)
        self.profiles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.profiles.setItemDelegate(ProfileDelegate(self))
        self.profiles.currentItemChanged.connect(lambda item, previous: self.select_profile(item) if item else None)
        self.profiles.itemDoubleClicked.connect(self.apply_profile_item)
        self.profiles.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.profiles.customContextMenuRequested.connect(self.profile_menu)
        side.addWidget(self.profiles,1)
        self.empty_profiles = self.label("No profiles", "muted")
        side.addWidget(self.empty_profiles)
        side.addWidget(self.divider())
        self.login = StartupSwitch("Apply at login", self)
        self.login.setChecked(self.state["login"])
        self.login.toggled.connect(self.toggle_login)
        side.addWidget(self.login)
        body.addWidget(sidebar)

        workspace = QWidget()
        center = QVBoxLayout(workspace)
        center.setContentsMargins(24,20,24,16)
        center.setSpacing(16)
        profile_row = QHBoxLayout()
        self.profile_title = QLabel("Current desktop")
        self.profile_title.setTextFormat(Qt.TextFormat.PlainText)
        self.profile_title.setObjectName("profileTitle")
        profile_row.addWidget(self.profile_title,1)
        self.state_badge = QLabel("Unsaved")
        self.state_badge.setObjectName("stateBadge")
        self.state_badge.setFixedHeight(25)
        profile_row.addWidget(self.state_badge,0,Qt.AlignmentFlag.AlignVCenter)
        self.undo_button = self.tool_button("Undo", "undo", self.undo, icon_only=True)
        self.redo_button = self.tool_button("Redo", "redo", self.redo, icon_only=True)
        profile_row.addWidget(self.undo_button)
        profile_row.addWidget(self.redo_button)
        self.more_button = self.tool_button("Profile options", "more", self.show_profile_options, icon_only=True)
        profile_row.addWidget(self.more_button)
        center.addLayout(profile_row)
        self.display_map = DisplayMap(self)
        self.display_map.selected.connect(self.select_monitor)
        center.addWidget(self.display_map,1)
        body.addWidget(workspace,1)

        inspector = QFrame()
        inspector.setObjectName("inspector")
        inspector.setFixedWidth(282)
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(0,0,0,0)
        inspector_layout.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inspector_content = QWidget()
        inspector_content.setObjectName("inspectorContent")
        self.inspector_content = inspector_content
        controls = QVBoxLayout(inspector_content)
        controls.setContentsMargins(20,22,20,20)
        controls.setSpacing(14)
        self.inspector_title = QLabel("Display")
        self.inspector_title.setObjectName("inspectorTitle")
        controls.addWidget(self.inspector_title)
        self.display_identity = self.label("", "muted")
        self.display_identity.setWordWrap(True)
        controls.addWidget(self.display_identity)
        self.details = self.label("", "caption")
        controls.addWidget(self.details)
        controls.addSpacing(8)
        controls.addWidget(self.label("Wallpaper","panelTitle"))
        self.filename = ElidedLabel("Choose an image")
        self.filename.setObjectName("fileName")
        self.filename.setTextFormat(Qt.TextFormat.PlainText)
        controls.addWidget(self.filename)
        self.choose_button = self.button("Change wallpaper…",self.choose_wallpaper)
        self.choose_button.setIcon(icon("image"))
        controls.addWidget(self.choose_button)
        controls.addSpacing(8)
        controls.addWidget(self.divider())
        controls.addSpacing(4)
        controls.addWidget(self.label("Framing","panelTitle"))
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.label("Scale","muted"))
        self.mode = QComboBox()
        for key,name in MODES.items():self.mode.addItem(name,key)
        self.mode.currentIndexChanged.connect(self.changed)
        self.mode.setAccessibleName('Wallpaper scaling')
        mode_row.addWidget(self.mode,1)
        controls.addLayout(mode_row)
        controls.addWidget(self.label("Flip","muted"))
        flip_row=QHBoxLayout()
        flip_row.setSpacing(8)
        self.flip_x=self.tool_button("Horizontal","flip_horizontal",self.changed)
        self.flip_y=self.tool_button("Vertical","flip_vertical",self.changed)
        for button,label in ((self.flip_x,"Flip horizontally"),(self.flip_y,"Flip vertically")):
            button.setCheckable(True)
            button.setProperty("variant","toggle")
            button.setAccessibleName(label)
            flip_row.addWidget(button,1)
        controls.addLayout(flip_row)
        self.zoom_row=QWidget()
        zoom_row = QHBoxLayout(self.zoom_row)
        zoom_row.setContentsMargins(0,0,0,0)
        zoom_row.addWidget(self.label("Zoom", "muted"))
        zoom_row.addStretch()
        self.zoom = QDoubleSpinBox()
        self.zoom.setDecimals(0)
        self.zoom.setRange(10,500)
        self.zoom.setValue(100)
        self.zoom.setSuffix(" %")
        self.zoom.setSingleStep(5)
        self.zoom.setFixedWidth(86)
        self.zoom.setAccessibleName("Wallpaper zoom percent")
        self.zoom.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.zoom.valueChanged.connect(self.zoom_changed)
        zoom_row.addWidget(self.zoom)
        controls.addWidget(self.zoom_row)
        self.zoom_slider = ZoomSlider(self)
        self.zoom_slider.setRange(10,500)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setAccessibleName("Wallpaper zoom")
        self.zoom_slider.valueChanged.connect(self.zoom.setValue)
        controls.addWidget(self.zoom_slider)
        self.offsets_row=QWidget()
        offsets = QHBoxLayout(self.offsets_row)
        offsets.setContentsMargins(0,0,0,0)
        offsets.setSpacing(10)
        self.offset_x,self.offset_y = QSpinBox(),QSpinBox()
        for spin,label in ((self.offset_x,"X offset"),(self.offset_y,"Y offset")):
            field = QVBoxLayout()
            field.setSpacing(6)
            field.addWidget(self.label(label,"muted"))
            spin.setRange(-32768,32768)
            spin.setSuffix(" px")
            spin.setSingleStep(10)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setMinimumWidth(0)
            spin.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            spin.setAccessibleName(label + " in pixels")
            spin.valueChanged.connect(self.changed)
            field.addWidget(spin)
            offsets.addLayout(field)
        controls.addWidget(self.offsets_row)
        color_row = QHBoxLayout()
        color_row.addWidget(self.label("Background", "muted"))
        color_row.addStretch()
        self.color = "#10141c"
        self.color_button = self.button(self.color,self.choose_color)
        self.color_button.setAccessibleName("Choose background color")
        color_row.addWidget(self.color_button)
        controls.addLayout(color_row)
        reset = self.button("Reset framing",self.reset_position)
        self.reset_button=reset
        reset.setProperty("variant","ghost")
        controls.addWidget(reset)
        self.engine_controls=engine_gui.Controls(self)
        controls.addWidget(self.engine_controls)
        controls.addStretch()
        scroll.setWidget(inspector_content)
        inspector_layout.addWidget(scroll,1)
        bottom = QFrame()
        bottom.setObjectName("inspectorActions")
        footer = QVBoxLayout(bottom)
        footer.setContentsMargins(20,12,20,16)
        footer.setSpacing(10)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setProperty("role","muted")
        self.message.hide()
        self.status_row = QWidget()
        status_layout = QHBoxLayout(self.status_row)
        status_layout.setContentsMargins(0,0,0,0)
        status_layout.setSpacing(8)
        status_layout.addWidget(self.message,1)
        self.status_row.hide()
        footer.addWidget(self.status_row)
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.save_button = StatusButton("Save",self)
        self.save_button.clicked.connect(self.save_only)
        self.apply_button = StatusButton("Apply",self)
        self.apply_button.clicked.connect(self.apply_current)
        self.feedback_button = None
        self.status_indicator = self.save_button.indicator
        self.apply_button.setProperty("variant","primary")
        self.apply_button.setDefault(True)
        self.save_slot = RevealSlot(self.save_button,bottom)
        action_row.addWidget(self.save_slot)
        action_row.addWidget(self.apply_button,1)
        footer.addLayout(action_row)
        inspector_layout.addWidget(bottom)
        body.addWidget(inspector)
        root.addLayout(body,1)
        self.setCentralWidget(central)
        self.apply_appearance()
        if self.once:
            self.sidebar.hide()
            self.more_button.hide()
        for key,fn in (("Ctrl+S",self.save_only),("Ctrl+Return",self.apply_current),("Ctrl+N",self.new_profile),("Ctrl+Z",self.undo),("Ctrl+Shift+Z",self.redo),("Ctrl+Y",self.redo)):
            if self.once and key in ("Ctrl+S","Ctrl+N"):
                continue
            action=QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(fn)
            self.addAction(action)

    @staticmethod
    def label(text,role):
        label=QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setProperty("role",role)
        return label

    @staticmethod
    def divider():
        frame=QFrame()
        frame.setObjectName("divider")
        frame.setFixedHeight(1)
        return frame

    def tool_button(self,text,kind,fn,icon_only=False):
        if icon_only:
            button=AnimatedIconButton('')
            button.clicked.connect(lambda:fn())
        else:
            button=self.button(text,fn)
        button.setProperty("variant","ghost")
        button.setAccessibleName(text)
        if icon_only:
            button.setProperty("iconOnly",True)
            button.setFixedSize(34,34)
        self.icon_buttons.append((button,kind))
        return button

    def apply_appearance(self):
        self.setPalette(palette(self.tokens))
        self.setStyleSheet(stylesheet(self.tokens))
        for button,kind in self.icon_buttons:
            if kind=="maximize" and self.isMaximized():kind="restore"
            if kind=="theme":
                kind='sun' if self.tokens is DARK else 'moon'
                button.setAccessibleName('Switch to light appearance' if self.tokens is DARK else 'Switch to dark appearance')
            button.setIcon(icon(kind,self.tokens['muted']))
        self.choose_button.setIcon(icon('image',self.tokens['muted']))
        self.display_map.update()
        self.profiles.viewport().update()

    def toggle_appearance(self):
        central=self.centralWidget()
        body=QRect(0,self.title_bar.height(),central.width(),central.height()-self.title_bar.height())
        snapshot=central.grab(body) if motion_enabled() and self.isVisible() else None
        previous=self.appearance_button.icon()
        old_overlay=getattr(self,'theme_overlay',None)
        if old_overlay:
            old_overlay.hide()
            old_overlay.deleteLater()
        self.theme_overlay=None
        self.tokens=LIGHT if self.tokens is DARK else DARK
        self.apply_appearance()
        self.appearance_button.transition_icon(previous)
        if snapshot:
            overlay=QLabel(central)
            self.theme_overlay=overlay
            overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,True)
            overlay.setPixmap(snapshot)
            overlay.setGeometry(body)
            overlay.setScaledContents(True)
            effect=QGraphicsOpacityEffect(overlay)
            overlay.setGraphicsEffect(effect)
            animation=QPropertyAnimation(effect,b'opacity',overlay)
            animation.setDuration(200)
            animation.setStartValue(1.)
            animation.setEndValue(0.)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            overlay._fade=animation
            def done():
                if self.theme_overlay is overlay:
                    self.theme_overlay=None
                overlay.deleteLater()
            animation.finished.connect(done)
            overlay.show()
            overlay.raise_()
            animation.start()

    def zoom_changed(self,value):
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(round(value))
        self.zoom_slider.blockSignals(False)
        self.changed()

    def show_profile_options(self):
        if self.once:
            return
        menu=AnimatedMenu(self)
        if self.profile():
            menu.addAction("Rename profile…",self.rename)
            menu.addAction("Duplicate profile…",self.duplicate)
            menu.addSeparator()
            menu.addAction("Delete profile…",self.delete)
            menu.addSeparator()
        menu.addAction("Restore original desktop",self.restore_original)
        menu.exec(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def update_selection(self):
        self.color_button.setText(self.color.upper())
        pix=QPixmap(14,14)
        pix.fill(QColor(self.color))
        self.color_button.setIcon(QIcon(pix))
        p=self.profile()
        self.state_badge.setText('Unsaved' if self.dirty else 'Active' if p and p['id']==self.state['active'] else 'Preview')
        was_visible = not self.state_badge.isHidden()
        self.state_badge.setVisible(self.dirty and not self.once)
        if self.dirty and not was_visible:
            fade_in(self.state_badge)
        self.save_button.setEnabled(self.dirty)
        self.save_slot.reveal(not self.once and (self.dirty or self.feedback_button is self.save_button))
        self.apply_button.setEnabled(bool(self.live) and bool(p or self.dirty) and not self.topology_stale)
        self.undo_button.setEnabled(bool(self.undo_stack))
        self.redo_button.setEnabled(bool(self.redo_stack))

    @staticmethod
    def heading(text):
        label = QLabel(text)
        label.setProperty("role", "section")
        return label

    @staticmethod
    def button(text, fn):
        button = Button(text)
        button.clicked.connect(lambda: fn())
        return button

    def report(self, message, error=False):
        self.feedback_timer.stop()
        button = self.feedback_button
        complete = message in ("Applied","Saved","Restored") and not error
        inline = button and (self.busy or complete) and not error and bool(message)
        self.message.setText('' if inline else message)
        self.message.setVisible(bool(message) and not inline)
        self.status_row.setVisible(bool(message) and not inline)
        self.message.setStyleSheet("color: " + self.tokens["danger"] + ";" if error else "")
        self.message.setAccessibleName('' if inline else message)
        if button:
            button.set_status('saved' if complete else 'saving' if inline else 'idle')
            if not message or error:
                self.feedback_button = None
        if complete:
            self.feedback_timer.start(1600)
        self.save_slot.reveal(not self.once and (self.dirty or self.feedback_button is self.save_button))
        if message and not inline:
            fade_in(self.status_row)

    def profile(self):
        return next((p for p in self.state["profiles"] if p["id"] == self.profile_id), None)

    def populate_profiles(self):
        self.profiles.blockSignals(True)
        existing = [self.profiles.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.profiles.count())]
        expected = [p['id'] for p in self.state['profiles']]
        if existing != expected:
            self.profiles.clear()
            for p in self.state['profiles']:
                self.profiles.addItem(QListWidgetItem(p['name']))
        for i,p in enumerate(self.state['profiles']):
            path=profile_previews.image_path(self.store,p['id'])
            try:
                modified=path.stat().st_mtime_ns
                if self.profile_disk_versions.get(p['id'])!=modified:
                    image=QImage(str(path))
                    if not image.isNull():
                        self.profile_thumbs[p['id']]=QPixmap.fromImage(image)
                        self.profile_thumb_versions[p['id']]=image.text('plasmapaper_source')
                        self.profile_disk_versions[p['id']]=modified
            except OSError:pass
            item = self.profiles.item(i)
            item.setText(p['name'])
            item.setData(Qt.ItemDataRole.UserRole,p['id'])
            item.setData(Qt.ItemDataRole.UserRole+1,len(p['entries']))
            item.setData(Qt.ItemDataRole.UserRole+2,p['id']==self.state['active'])
            if p['id']==self.profile_id:
                self.profiles.setCurrentItem(item)
        if self.profile_id not in expected:
            self.profiles.setCurrentRow(-1)
        self.profiles.blockSignals(False)
        self.profiles.viewport().update()
        self.empty_profiles.setVisible(not self.state['profiles'])

    def apply_profile_item(self,item):
        if self.busy or self.modal:
            return
        profile_id = item.data(Qt.ItemDataRole.UserRole)
        if self.profile_id != profile_id:
            self.select_profile(item)
        if self.profile_id == profile_id:
            self.apply_current()

    def may_discard(self):
        if self.busy or self.modal:
            return False
        return self.once or not self.dirty or modals.confirm(self,"Discard changes?","Discard")

    def watch_screens(self):
        for screen in QApplication.screens():
            if screen not in self.observed_screens:
                self.observed_screens.add(screen)
                screen.geometryChanged.connect(lambda _: self.topology_changed())
                screen.physicalDotsPerInchChanged.connect(lambda _: self.topology_changed())

    def topology_changed(self):
        self.topology_stale = True
        self.watch_screens()
        self.apply_button.setEnabled(False)
        self.report("Display layout changed. Refresh displays before applying. Unsaved edits are still here.")

    def refresh(self, initial=False):
        if not initial and not self.may_discard():
            return
        if not initial:
            self.refresh_button.spin()
        try:
            self.live = plasma.monitors()
            self.topology_stale = False
            if initial and self.state["active"]:
                self.profile_id = self.state["active"]
            if self.profile():
                self.load_profile()
            else:
                self.profile_id = None
                self.entries = plasma.current_profile(self.live)
                self.show_entries()
            self.update_selection()
            self.report("")
        except Exception as exc:
            self.report(str(exc), True)
            self.apply_button.setEnabled(False)

    def sync_external_state(self):
        if self.busy:
            self.state_timer.start(250);return
        self.state_timer.setInterval(100)
        try:latest=self.store.load()
        except (OSError,ValueError):return
        if latest['revision']==self.state['revision']:return
        old_profile=copy.deepcopy(self.profile())
        old_active=self.state['active']
        self.state=latest
        if not self.dirty:
            if self.profile_id==old_active:self.profile_id=latest['active']
            if self.profile():
                if old_profile!=self.profile():self.load_profile()
            elif old_profile:
                self.profile_id=None
                self.show_entries()
        elif old_profile and not self.profile():
            self.profile_id=None
            self.pending_name=old_profile['name']
        self.populate_profiles()
        self.update_selection()

    def select_profile(self, item):
        if item.data(Qt.ItemDataRole.UserRole)==self.profile_id:
            return
        if not self.may_discard():
            self.populate_profiles()
            return
        self.profile_id = item.data(Qt.ItemDataRole.UserRole)
        self.load_profile()

    def load_profile(self):
        self.loaded_profile=copy.deepcopy(self.profile())
        self.entries = copy.deepcopy(self.profile()["entries"])
        self.show_entries()
        self.populate_profiles()

    def show_entries(self):
        matches, missing = monitor_match(self.entries, self.live)
        self.specs = []
        for m in self.live:
            entry = next((e for e, live in matches if live is m), None)
            self.specs.append(copy.deepcopy(entry["spec"]) if entry else default_spec())
        self.display_map.live = self.live
        self.display_map.specs = self.specs
        self.preview_revision += 1
        self.dirty = False
        self.baseline = copy.deepcopy(self.specs)
        self.edit_snapshot = copy.deepcopy(self.specs)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.last_edit = None
        self.profile_title.setText("Wallpaper" if self.once else self.profile()["name"] if self.profile() else "Current desktop")
        index = next((i for i,m in enumerate(self.live) if m['connector']==self.selected_connector),0)
        self.select_monitor(index)
        self.preview_timer.start()
        if missing:
            self.report("Saved displays unavailable or ambiguous: " + ", ".join(missing) + ". Their settings are kept.")

    def select_monitor(self, index):
        if self.loading or not 0 <= index < len(self.live):
            return
        if self.display_map.index != index:
            self.last_edit = None
        self.loading = True
        self.display_map.index = index
        self.selected_connector = self.live[index]['connector']
        spec, m = self.specs[index], self.live[index]
        self.mode.setCurrentIndex(self.mode.findData(spec["mode"]))
        self.zoom.setValue(spec["zoom"]*100)
        self.offset_x.setValue(spec["x"])
        self.offset_y.setValue(spec["y"])
        self.flip_x.setChecked(spec.get("flip_x",False))
        self.flip_y.setChecked(spec.get("flip_y",False))
        self.color = spec["color"]
        self.filename.setText((spec.get("label") or Path(spec["image"]).name) if spec["image"] else "Choose an image for this display")
        self.color_button.setText(self.color.upper())
        animated=bool(spec.get('engine'))
        for control in (self.zoom_row,self.zoom_slider,self.offsets_row,self.reset_button):control.setVisible(True)
        for i in range(self.mode.count()):
            self.mode.model().item(i).setEnabled(not animated or self.mode.itemData(i) in ('fill','fit','stretch','crop'))
        self.engine_controls.set_spec(spec)
        w,h = m["pixels"]
        self.inspector_title.setText(f"Display {index+1}")
        self.display_identity.setText(f"{m['model']} · {m['connector']}")
        self.details.setText(f"{w} × {h} px · {'Portrait' if h > w else 'Landscape'}")
        self.update_selection()
        self.display_map.update()
        self.loading = False

    def changed(self, *_):
        if self.loading or not self.specs:
            return
        spec = self.specs[self.display_map.index]
        spec.update(mode=self.mode.currentData(), zoom=self.zoom.value()/100, x=self.offset_x.value(), y=self.offset_y.value(), color=self.color, flip_x=self.flip_x.isChecked(), flip_y=self.flip_y.isChecked())
        if self.specs == self.edit_snapshot:
            return
        now = time.monotonic()
        sender = self.sender()
        key = (self.display_map.index, sender)
        if sender is None or self.last_edit is None or self.last_edit[0] != key or now-self.last_edit[1] > .45:
            self.undo_stack.append(copy.deepcopy(self.edit_snapshot))
            del self.undo_stack[:-100]
        self.last_edit = (key,now) if sender is not None else None
        self.redo_stack.clear()
        self.edit_snapshot = copy.deepcopy(self.specs)
        self.dirty = self.specs != self.baseline
        self.preview_revision += 1
        self.update_selection()
        self.preview_timer.start()

    def undo(self):
        self.restore_edit(self.undo_stack, self.redo_stack)

    def redo(self):
        self.restore_edit(self.redo_stack, self.undo_stack)

    def restore_edit(self, source, destination):
        if self.busy or self.modal or not source:
            return
        previous = self.specs
        destination.append(copy.deepcopy(previous))
        self.specs = source.pop()
        changed_index = next((i for i,(a,b) in enumerate(zip(previous,self.specs)) if a != b), self.display_map.index)
        self.display_map.specs = self.specs
        self.edit_snapshot = copy.deepcopy(self.specs)
        self.dirty = self.specs != self.baseline
        self.last_edit = None
        self.preview_revision += 1
        self.select_monitor(changed_index)
        self.preview_timer.start()

    def make_previews(self):
        self.preview_timer.setInterval(45)
        if self.preview_worker:
            self.preview_timer.start()
            return
        revision = self.preview_revision
        specs, live = copy.deepcopy(self.specs), copy.deepcopy(self.live)
        cache = self.frame_cache.copy()
        thumbnail_sources = []
        profile_state=copy.deepcopy(self.state)
        export_retry=[False]
        for profile in self.state['profiles']:
            if profile['entries']:
                entry = max(profile['entries'],key=lambda e:e['monitor']['pixels'][0]/e['monitor']['pixels'][1])
                thumbnail_sources.append((profile['id'],copy.deepcopy(entry)))
        def task():
            import json
            images, errors = {}, []
            def frame_key(spec,m,frame):
                path=Path(frame['image'])
                return json.dumps([spec,m['pixels'],str(path),path.stat().st_mtime_ns],sort_keys=True)
            def compose_frame(i,spec,m,frame):
                if not frame['image']:return
                key=frame_key(spec,m,frame)
                if key in cache:
                    images[i]=(key,cache[key]);return
                img=compose(frame,m['pixels'],preview=(750,400))
                qimage=QImage(img.tobytes(),img.width,img.height,img.width*3,QImage.Format.Format_RGB888).copy()
                images[i]=(key,qimage)
            for i,(spec,m) in enumerate(zip(specs,live)):
                if not spec['image'] and not spec.get('engine'):continue
                try:
                    frame=engine_preview.preview_spec(spec,m['pixels'],generate=False)
                    compose_frame(i,spec,m,frame)
                except Exception as exc:errors.append(str(exc))
            worker.partial.emit((revision,images.copy(),[],{}))
            for i,(spec,m) in enumerate(zip(specs,live)):
                if not spec.get('engine'):continue
                if revision!=self.preview_revision:return revision,images,[],{}
                try:
                    frame=engine_preview.preview_spec(spec,m['pixels'])
                    compose_frame(i,spec,m,frame)
                    worker.partial.emit((revision,images.copy(),[],{}))
                except Exception as exc:
                    errors.append('Rendered frame unavailable for '+spec.get('label','wallpaper'))
            thumbnails = {}
            exports = {}
            for profile_id,entry in thumbnail_sources:
                try:
                    frame_spec=engine_preview.preview_spec(entry['spec'],entry['monitor']['pixels'],generate=False)
                    key=profile_previews.source_key(entry,frame_spec)
                    if self.profile_thumb_versions.get(profile_id)==key:continue
                    thumb=profile_previews.thumbnail(entry)
                    exports[profile_id]=thumb
                    thumbnails[profile_id] = (key,QImage(thumb.tobytes(),256,144,256*3,QImage.Format.Format_RGB888).copy())
                except (OSError, ValueError):
                    continue
            try:
                with self.store.locked():
                    if self.store.load()['revision']==profile_state['revision']:
                        profile_previews.publish(self.store,profile_state,exports)
            except RuntimeError:export_retry[0]=True
            return revision,images,errors,thumbnails
        def done(result):
            rev, images, errors, thumbnails = result
            for key,image in images.values():
                self.frame_cache[key] = image
            while len(self.frame_cache)>48:
                del self.frame_cache[next(iter(self.frame_cache))]
            if rev != self.preview_revision:
                self.preview_timer.start()
                return
            self.preview_cache = images
            keys = {i:key for i,(key,_) in images.items()}
            if keys != getattr(self.display_map,'image_keys',None):
                self.display_map.image_keys = keys
                self.display_map.set_thumbs({i:QPixmap.fromImage(image) for i,(_,image) in images.items()})
            self.display_map.update()
            self.update_selection()
            for profile_id,(key,image) in thumbnails.items():
                self.profile_thumbs[profile_id] = QPixmap.fromImage(image)
                self.profile_thumb_versions[profile_id] = key
            self.profiles.viewport().update()
            if export_retry[0]:
                for profile_id in thumbnails:self.profile_thumb_versions.pop(profile_id,None)
                self.preview_timer.start(250)
            if errors:
                self.report("Preview: " + errors[0],True)
        def finished():
            self.preview_worker.deleteLater()
            self.preview_worker = None
        self.preview_worker = worker = Worker(task)
        self.preview_worker.partial.connect(done)
        self.preview_worker.completed.connect(done)
        self.preview_worker.failed.connect(lambda msg:self.report("Preview: " + msg,True))
        self.preview_worker.finished.connect(finished)
        self.preview_worker.start()

    def choose_wallpaper(self):
        if self.once:return self.choose_image()
        menu=AnimatedMenu(self)
        menu.addAction('Image…',self.choose_image)
        menu.addAction('Wallpaper Engine…',self.choose_engine)
        if engine.installed() and not engine.framing_installed():
            menu.addAction('Enable custom framing',self.enable_engine_framing)
        elif engine.installed() and not engine.playback_updated():
            menu.addAction('Update playback',self.enable_engine_framing)
        menu.exec(self.choose_button.mapToGlobal(self.choose_button.rect().bottomLeft()))

    def enable_engine_framing(self):
        from .engine_setup import ensure_framing
        self.run_task(ensure_framing,lambda message:self.report(message),'Setting up framing…',self.apply_button)

    def choose_engine(self):
        chosen=engine_gui.choose(self)
        if chosen:
            self.specs[self.display_map.index]=chosen
            self.select_monitor(self.display_map.index)
            self.changed()

    def choose_image(self):
        if not self.live:
            return
        folder = getattr(self, "image_folder", str(Path.home() / "Pictures"))
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose image", folder,
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All files (*)")
        if path:
            try:
                from PIL import Image
                with Image.open(path) as img:
                    if getattr(img, "is_animated", False):
                        raise ValueError("Choose a still image.")
                    img.verify()
                self.specs[self.display_map.index].pop("engine",None)
                self.specs[self.display_map.index]["image"] = path
                self.image_folder = str(Path(path).parent)
                self.specs[self.display_map.index]["label"] = Path(path).name
                self.filename.setText(Path(path).name)
                self.select_monitor(self.display_map.index)
                self.changed()
            except Exception as exc:
                self.report(str(exc), True)

    def choose_color(self):
        color = modals.choose_color(self,self.color)
        if color:
            self.color = color
            self.color_button.setText(self.color.upper())
            self.changed()

    def reset_position(self):
        self.loading = True
        self.mode.setCurrentIndex(0)
        self.zoom.setValue(100)
        self.offset_x.setValue(0)
        self.offset_y.setValue(0)
        self.flip_x.setChecked(False)
        self.flip_y.setChecked(False)
        self.loading = False
        self.changed()

    def ask_name(self, default):
        return modals.name(self,default)

    def new_profile(self):
        if not self.may_discard():
            return
        name = self.ask_name("My desktop")
        if not name:
            return
        try:
            self.profile_id = None
            self.entries = plasma.current_profile(self.live)
            self.show_entries()
            self.pending_name = name
            self.dirty = True
            self.save_only()
        except Exception as exc:
            self.report(str(exc), True)

    def duplicate(self):
        if self.busy:
            return
        name = self.ask_name((self.profile()["name"] if self.profile() else "Desktop") + " copy")
        if name:
            self.profile_id = None
            self.pending_name = name
            self.dirty = True
            self.save_only()

    def rename(self):
        p = self.profile()
        if not p or self.busy:
            return
        name = self.ask_name(p["name"])
        if name and name != p["name"]:
            try:
                with self.store.locked():
                    draft = self.store.load()
                    next(x for x in draft["profiles"] if x["id"] == p["id"])["name"] = name
                    self.store.save(draft)
                    self.state = draft
                    sync_desktop(self.store, self.state)
                if self.loaded_profile and self.loaded_profile['id']==p['id']:self.loaded_profile['name']=name
                self.populate_profiles()
                self.profile_title.setText(name)
            except Exception as exc:
                self.report(str(exc), True)

    def profile_menu(self, pos):
        item = self.profiles.itemAt(pos)
        if not item:
            return
        profile_id = item.data(Qt.ItemDataRole.UserRole)
        self.select_profile(item)
        if self.profile_id != profile_id:
            return
        menu = AnimatedMenu(self)
        menu.addAction("Apply profile", self.apply_current)
        menu.addAction("Rename…", self.rename)
        menu.addAction("Duplicate…", self.duplicate)
        menu.addSeparator()
        menu.addAction("Delete profile…", self.delete)
        menu.exec(self.profiles.mapToGlobal(pos))

    def delete(self):
        p = self.profile()
        if not p or self.busy:
            return
        if not modals.confirm(self,"Delete profile?","Delete",p["name"]):
            return
        try:
            with self.store.locked():
                draft = self.store.load()
                draft["profiles"] = [x for x in draft["profiles"] if x["id"] != p["id"]]
                if draft["active"] == p["id"]:
                    draft["active"] = None
                self.store.save(draft)
                self.state = draft
                sync_desktop(self.store, self.state)
            self.profile_id = None
            self.dirty = False
            self.populate_profiles()
            self.refresh(initial=True)
        except Exception as exc:
            self.report(str(exc),True)

    def toggle_login(self, checked):
        try:
            with self.store.locked():
                draft = self.store.load()
                draft["login"] = checked
                self.store.save(draft)
                self.state = draft
                sync_desktop(self.store, self.state)
            self.report("")
        except Exception as exc:
            self.login.blockSignals(True)
            self.login.setChecked(self.state["login"])
            self.login.blockSignals(False)
            self.report(str(exc), True)

    def prepare(self, saving=True):
        p = self.profile()
        name = p["name"] if p else getattr(self, "pending_name", None) or (self.ask_name("My desktop") if saving else "Current desktop")
        if not name:
            return None
        entries = copy.deepcopy(self.entries)
        matches,_ = monitor_match(entries,self.live)
        for spec,m in zip(self.specs,self.live):
            if not spec["image"] and not spec.get("engine"):
                continue
            old = next((e for e,live in matches if live is m), None)
            item = {"monitor":m, "spec":copy.deepcopy(spec)}
            if old:
                entries[entries.index(old)] = item
            else:
                entries.append(item)
        if not entries or any(not e["spec"]["image"] and not e["spec"].get("engine") for e in entries):
            raise ValueError("Choose an image for each display in the profile.")
        return {"id":p["id"] if p else str(uuid.uuid4()), "name":name,
                "activity":p.get("activity") if p else plasma.snapshot(self.live)["activity"], "entries":entries}

    def save_only(self):
        if not self.once:
            self.save(False)

    def apply_current(self):
        if self.busy or not self.live or self.topology_stale or (not self.dirty and not self.profile()):
            return
        try:
            profile=copy.deepcopy(self.profile()) if not self.dirty else self.prepare(saving=False)
            live=plasma.monitors()
            if live!=self.live:
                raise RuntimeError("Display layout changed. Refresh before applying.")
            active_id=self.profile_id if not self.dirty else None
            def task():
                with self.store.locked():
                    state=self.store.load()
                    result=plasma.apply_wallpapers(self.store,profile,live)
                    resolved_id=active_id if any(p['id']==active_id and p==profile for p in state['profiles']) else None
                    if state['active']!=resolved_id:
                        state['active']=resolved_id
                        self.store.save(state)
                    return state,result
            def applied(result):
                self.state,(targets,missing)=result
                if self.once:
                    self.dirty=False
                    self.once_completed=True
                self.populate_profiles()
                self.update_selection()
                self.report("Unavailable: "+", ".join(missing) if missing else "Applied")
            self.run_task(task,applied,"Preparing wallpapers…",self.apply_button)
        except Exception as exc:
            self.report(str(exc),True)

    def save(self, apply=False):
        if apply:
            return self.apply_current()
        if self.busy or not self.dirty:
            return
        try:
            profile=self.prepare()
            if not profile:
                return
            def task():
                with self.store.locked():
                    latest=self.store.load()
                    previous=next((p for p in latest['profiles'] if p['id']==profile['id']),None)
                    if previous is not None and self.loaded_profile is not None and previous!=self.loaded_profile:
                        raise RuntimeError("This profile was edited elsewhere. Your unsaved changes are still here.")
                    state=latest
                    for entry in profile['entries']:
                        if not entry['spec'].get('engine'):
                            entry['spec']['image']=self.store.import_image(entry['spec']['image'])
                    state['profiles']=[profile if p['id']==profile['id'] else p for p in state['profiles']]
                    if not any(p['id']==profile['id'] for p in state['profiles']):
                        state['profiles'].append(profile)
                    self.store.save(state)
                    sync_desktop(self.store,state)
                    return state,profile,None
            self.run_task(task,self.saved,"Saving profile…",self.save_button)
        except Exception as exc:
            self.report(str(exc),True)

    def run_task(self, fn, callback, message, button=None):
        self.report('')
        self.feedback_button = button
        if button:
            self.status_indicator = button.indicator
        self.busy = True
        QApplication.instance().installEventFilter(self)
        self.report(message)
        self.worker = Worker(fn)
        self.worker.completed.connect(callback)
        self.worker.failed.connect(lambda msg: self.report(msg, True))
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def finished(self):
        self.busy = False
        QApplication.instance().removeEventFilter(self)
        self.worker.deleteLater()
        self.worker = None
        self.update_selection()
        if self.once_completed:
            self.busy=True
            QApplication.instance().installEventFilter(self)
            QTimer.singleShot(1500,self.finish_once)

    def finish_once(self):
        self.busy=False
        QApplication.instance().removeEventFilter(self)
        self.close()

    def eventFilter(self,obj,event):
        blocked = (QEvent.Type.MouseButtonPress,QEvent.Type.MouseButtonRelease,
                   QEvent.Type.MouseButtonDblClick,QEvent.Type.Wheel,QEvent.Type.KeyPress,
                   QEvent.Type.KeyRelease,QEvent.Type.Shortcut,QEvent.Type.ShortcutOverride,
                   QEvent.Type.ContextMenu,QEvent.Type.InputMethod,QEvent.Type.Drop,
                   QEvent.Type.TouchBegin,QEvent.Type.TouchUpdate,QEvent.Type.TouchEnd)
        if self.busy and event.type() in blocked and isinstance(obj,QWidget) and obj.window() is self:
            if obj is not self.title_bar and not self.title_bar.isAncestorOf(obj):
                return True
        return super().eventFilter(obj,event)

    def saved(self, result):
        self.state, p, applied = result
        self.loaded_profile=copy.deepcopy(p)
        self.profile_id = p["id"]
        self.pending_name = None
        self.entries = copy.deepcopy(p['entries'])
        matches,_ = monitor_match(self.entries,self.live)
        previous = self.specs
        self.specs = [copy.deepcopy(next((entry['spec'] for entry,monitor in matches if monitor is m),previous[i]))
                      for i,m in enumerate(self.live)]
        for i,(old,new,m) in enumerate(zip(previous,self.specs,self.live)):
            if not old['image'] or not new['image']:
                continue
            try:
                old_key=json.dumps([old,m['pixels'],Path(old['image']).stat().st_mtime_ns],sort_keys=True)
                new_key=json.dumps([new,m['pixels'],Path(new['image']).stat().st_mtime_ns],sort_keys=True)
                if old_key in self.frame_cache:
                    image=self.frame_cache[old_key]
                    self.frame_cache[new_key]=image
                    self.preview_cache[i]=(new_key,image)
                    self.display_map.image_keys[i]=new_key
            except OSError:
                pass
        self.display_map.specs = self.specs
        self.preview_revision += 1
        self.baseline = copy.deepcopy(self.specs)
        self.edit_snapshot = copy.deepcopy(self.specs)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.last_edit = None
        self.dirty = False
        self.profile_title.setText(p['name'])
        self.populate_profiles()
        self.update_selection()
        self.preview_timer.start()
        if applied:
            targets,missing = applied
            self.report("Unavailable: " + ", ".join(missing) if missing else "Applied")
        else:
            self.report("Saved")

    def restore_original(self):
        if not self.may_discard():
            return
        live = plasma.monitors()
        def task():
            with self.store.locked():
                state=self.store.load()
                result = plasma.restore_original(self.store,state,live)
                sync_desktop(self.store,state)
                return state,result
        def done(result):
            self.state,_ = result
            self.profile_id = None
            self.dirty = False
            self.populate_profiles()
            self.entries = plasma.current_profile(self.live)
            self.show_entries()
            self.report("Restored")
        self.run_task(task,done,"Restoring original desktop…")

    def toggle_maximized(self):
        if self.isMaximized():self.showNormal()
        else:self.showMaximized()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        place_grips(self)

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.WindowStateChange and hasattr(self,'maximize_button'):
            maximized=self.isMaximized()
            self.maximize_button.setIcon(icon('restore' if maximized else 'maximize',self.tokens['muted']))
            self.maximize_button.setAccessibleName('Restore' if maximized else 'Maximize')
            place_grips(self)

    def closeEvent(self,event):
        if self.tray and not self.quitting and not self.once:
            if self.modal:self.modal.reject()
            self.hide();event.ignore();return
        if self.once_completed:
            self.busy=False
            QApplication.instance().removeEventFilter(self)
        if self.modal:
            self.modal.reject()
            event.ignore()
            return
        if self.may_discard():
            self.preview_timer.stop()
            self.state_timer.stop()
            self.state_watcher.blockSignals(True)
            if self.preview_worker:
                self.preview_worker.wait()
            event.accept()
        else:
            event.ignore()
