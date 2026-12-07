import copy
import re
from pathlib import Path
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap, QDesktopServices
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QListWidget,QListWidgetItem,
                            QComboBox,QDoubleSpinBox,QSpinBox,QCheckBox,QFileDialog,QScrollArea,QSizePolicy)
from . import engine,modals
from .appearance import Button,icon


def choose(owner):
    modal=modals.Modal(owner,'Wallpaper Engine','Choose',width=720)
    search=QLineEdit();search.setPlaceholderText('Search wallpapers');search.setAccessibleName('Search wallpapers')
    modal.body.addWidget(search)
    listing=QListWidget();listing.setObjectName('profiles');listing.setIconSize(QSize(112,64));listing.setSpacing(4)
    listing.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);listing.setTextElideMode(Qt.TextElideMode.ElideRight)
    listing.setMinimumHeight(240);listing.setMaximumHeight(360)
    modal.body.addWidget(listing)
    items=engine.wallpapers()
    def populate():
        listing.clear()
        for value in items:
            if search.text().casefold() not in value['title'].casefold():continue
            row=QListWidgetItem(value['title']);row.setData(Qt.ItemDataRole.UserRole,value)
            row.setSizeHint(QSize(250,74))
            if value['preview']:
                pix=QPixmap(value['preview'])
                if not pix.isNull():row.setIcon(QIcon(pix.scaled(112,64,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)))
            listing.addItem(row)
        modal.submit.setEnabled(bool(listing.count()))
        if listing.count():listing.setCurrentRow(0)
    empty=QLabel('Install Wallpaper Engine in Steam and subscribe to wallpapers.');empty.setWordWrap(True)
    modal.body.addWidget(empty)
    row=QHBoxLayout()
    steam=Button('Open Steam');steam.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('steam://install/431960')))
    row.addWidget(steam)
    folder=Button('Open folder…')
    def open_folder():
        path=QFileDialog.getExistingDirectory(owner,'Wallpaper Engine project',str(Path.home()))
        if not path:return
        try:
            roots=engine.libraries()
            library=next((str(r) for r in roots if (r/'steamapps/common/wallpaper_engine/assets').is_dir()),'')
            items.append(engine.project(path,library));populate();listing.setCurrentRow(listing.count()-1)
        except (ValueError,OSError) as exc:modal.show_error(str(exc))
    folder.clicked.connect(open_folder);row.addWidget(folder);row.addStretch()
    if not engine.installed():
        setup=Button('Enable playback')
        def enable():
            from .engine_setup import install
            modal.reject()
            owner.run_task(install,lambda message:owner.report(message),'Setting up playback…',owner.apply_button)
        setup.clicked.connect(enable);row.addWidget(setup)
    refresh=Button('Refresh')
    def reload():
        items[:]=engine.wallpapers();populate();empty.setVisible(not items)
    refresh.clicked.connect(reload);row.addWidget(refresh)
    modal.body.addLayout(row)
    search.textChanged.connect(populate)
    listing.itemDoubleClicked.connect(lambda _:modal.accept())
    modal.validate=lambda:bool(listing.currentItem())
    populate();empty.setVisible(not items)
    return engine.spec(listing.currentItem().data(Qt.ItemDataRole.UserRole)) if modal.exec(search) else None


class Controls(QWidget):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.layout=QVBoxLayout(self);self.layout.setContentsMargins(0,0,0,0);self.layout.setSpacing(14)
        self.rows=[]

    def clear(self):
        while self.layout.count():
            item=self.layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.rows=[]

    def set_spec(self,spec):
        self.clear();self.spec=spec
        self.setVisible(bool(spec.get('engine')))
        if not spec.get('engine'):return
        try:self.item=engine.project(spec['engine']['folder'],spec['engine'].get('library',''))
        except (OSError,ValueError) as exc:
            label=QLabel(str(exc));label.setWordWrap(True);self.layout.addWidget(label);return
        main_layout=self.layout
        playback=QWidget();self.layout=QVBoxLayout(playback);self.layout.setContentsMargins(0,0,0,0);self.layout.setSpacing(14)
        self.heading('Playback')
        for key,title,minimum,maximum,step in (('fps','Frame rate',1,144,1),('speed','Speed',.1,4,.1),('volume','Volume',0,100,1)):
            control=QDoubleSpinBox() if key=='speed' else QSpinBox()
            control.setRange(minimum,maximum);control.setSingleStep(step)
            if key=='speed':control.setDecimals(1)
            control.setValue(spec['engine'][key]);control.valueChanged.connect(lambda value,k=key:self.set_option(k,value))
            self.add_row(title,control)
        for key,title in (('mute','Mute audio'),('mouse','Mouse interaction')):
            control=QCheckBox(title);control.setChecked(spec['engine'][key]);control.toggled.connect(lambda value,k=key:self.set_option(k,value))
            self.layout.addWidget(control)
        pause=QComboBox()
        for title,value in (('Never',0),('Any window',1),('Maximized window',2),('Focused window',3),('Fullscreen window',5)):
            pause.addItem(title,value)
        pause.setCurrentIndex(pause.findData(spec['engine']['pause']))
        pause.currentIndexChanged.connect(lambda _:self.set_option('pause',pause.currentData()))
        self.add_row('Pause',pause)
        self.layout=main_layout
        definitions=self.item['properties']
        if definitions:self.heading('Customize')
        values=spec['engine']['properties']
        for key,prop in sorted(definitions.items(),key=lambda pair:pair[1].get('order',0) if isinstance(pair[1],dict) else 0):
            if not isinstance(prop,dict):continue
            kind=str(prop.get('type','')).lower(); value=values.get(key,prop.get('value'))
            title=re.sub('<[^>]+>','',str(prop.get('text') or key)).replace('&amp;','&')
            if title.startswith('ui_'):title=key.replace('_',' ').capitalize()
            control=None
            if kind=='bool':
                control=QCheckBox();control.setChecked(bool(value));control.toggled.connect(lambda v,k=key:self.set_property(k,v))
                row=self.add_row(title,control)
            else:
                if kind=='slider':
                    control=QDoubleSpinBox();control.setDecimals(min(6,max(0,int(prop.get('precision',2)))))
                    control.setRange(float(prop.get('min',0)),float(prop.get('max',1)))
                    control.setSingleStep(float(prop.get('step') or .01));control.setValue(float(value or 0))
                    control.valueChanged.connect(lambda v,k=key:self.set_property(k,v))
                elif kind=='combo':
                    control=QComboBox()
                    for opt in prop.get('options',[]):control.addItem(str(opt.get('label',opt.get('value',''))),opt.get('value'))
                    control.setCurrentIndex(control.findData(value));control.currentIndexChanged.connect(lambda _,c=control,k=key:self.set_property(k,c.currentData()))
                elif kind=='textinput':
                    control=QLineEdit(str(value or ''));control.textEdited.connect(lambda v,k=key:self.set_property(k,v))
                elif kind=='color':
                    control=Button(self.color_text(value));control.clicked.connect(lambda _,c=control,k=key:self.pick_color(k,c))
                elif kind in ('file','directory'):
                    control=Button('Choose…');control.clicked.connect(lambda _,k=key,t=kind:self.pick_file(k,t))
                elif kind=='text':
                    control=QLabel(title);control.setTextFormat(Qt.TextFormat.PlainText);control.setWordWrap(True)
                if control is None:continue
                row=self.add_row(title,control) if kind!='text' else control
                if kind=='text':self.layout.addWidget(row)
            control.setAccessibleName(title)
            self.rows.append((row,prop.get('condition')))
        reset=Button('Reset customization');reset.setProperty('variant','ghost');reset.clicked.connect(self.reset)
        self.layout.addWidget(reset)
        self.layout.addWidget(playback)
        self.update_conditions()

    def heading(self,text):
        label=QLabel(text);label.setProperty('role','panelTitle');self.layout.addWidget(label)

    def add_row(self,title,control):
        row=QWidget();layout=QVBoxLayout(row);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        label=QLabel(title);label.setTextFormat(Qt.TextFormat.PlainText);label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        layout.addWidget(label);layout.addWidget(control)
        control.setMinimumWidth(0);control.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        control.setAccessibleName(title);self.layout.addWidget(row)
        return row

    def set_option(self,key,value):
        self.spec['engine'][key]=value;self.owner.changed()

    def set_property(self,key,value):
        self.spec['engine']['properties'][key]=value;self.owner.changed();self.update_conditions()

    def update_conditions(self):
        for row,condition in self.rows:
            row.setVisible(engine.condition_visible(condition,self.item['properties'],self.spec['engine']['properties']))

    def color_text(self,value):
        try:
            parts=[float(v) for v in str(value).split()][:3]
            if len(parts)==3:return '#'+''.join(f'{max(0,min(255,round(v*255))):02x}' for v in parts)
        except ValueError:pass
        return '#ffffff'

    def pick_color(self,key,control):
        value=modals.choose_color(self.owner,control.text())
        if value:
            control.setText(value)
            self.set_property(key,' '.join(str(round(int(value[i:i+2],16)/255,6)) for i in (1,3,5)))

    def pick_file(self,key,kind):
        if kind=='directory':value=QFileDialog.getExistingDirectory(self.owner,'Choose folder')
        else:value,_=QFileDialog.getOpenFileName(self.owner,'Choose file')
        if value:self.set_property(key,value)

    def reset(self):
        self.spec['engine']['properties']={};self.owner.changed();self.set_spec(self.spec)
