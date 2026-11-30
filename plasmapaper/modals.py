from PyQt6.QtCore import Qt, QEvent, QEventLoop
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QApplication, QWidget, QFrame, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QGridLayout)
from .appearance import Button, icon


class Modal(QWidget):
    def __init__(self, owner, title, action, width=420):
        super().__init__(owner.centralWidget())
        self.owner=owner
        self.result=False
        self.loop=None
        self.previous_focus=QApplication.focusWidget()
        self.setObjectName('modalOverlay')
        self.setAccessibleName(title)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation,True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,False)
        self.setGeometry(self.parentWidget().rect())
        self.parentWidget().installEventFilter(self)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(20,20,20,20)
        outer.addStretch()
        row=QHBoxLayout()
        row.addStretch()
        self.card=QFrame()
        self.card.setObjectName('modalCard')
        self.card.setFixedWidth(min(width,self.width()-40))
        self.card.setAccessibleName(title)
        self.layout=QVBoxLayout(self.card)
        self.layout.setContentsMargins(24,22,24,22)
        self.layout.setSpacing(16)
        head=QHBoxLayout()
        label=QLabel(title)
        label.setObjectName('modalTitle')
        label.setTextFormat(Qt.TextFormat.PlainText)
        head.addWidget(label,1)
        close=Button('')
        close.setIcon(icon('close',owner.tokens['muted']))
        close.setProperty('variant','ghost')
        close.setProperty('iconOnly',True)
        close.setFixedSize(32,32)
        close.setAccessibleName('Close dialog')
        close.clicked.connect(self.reject)
        head.addWidget(close)
        self.layout.addLayout(head)
        self.body=QVBoxLayout()
        self.body.setSpacing(12)
        self.layout.addLayout(self.body)
        self.error=QLabel('')
        self.error.setWordWrap(True)
        self.error.setObjectName('modalError')
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.hide()
        self.layout.addWidget(self.error)
        footer=QHBoxLayout()
        footer.addStretch()
        self.cancel=Button('Cancel')
        self.cancel.clicked.connect(self.reject)
        footer.addWidget(self.cancel)
        self.submit=Button(action)
        self.submit.setProperty('variant','primary')
        self.submit.clicked.connect(self.accept)
        footer.addWidget(self.submit)
        self.layout.addLayout(footer)
        row.addWidget(self.card)
        row.addStretch()
        outer.addLayout(row)
        outer.addStretch()
        self.validate=lambda:True
        self.setVisible(False)
        self.desired_width=width

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor(0,0,0,135))

    def eventFilter(self,obj,event):
        if obj is self.parentWidget() and event.type()==QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
            self.card.setFixedWidth(min(self.desired_width,max(250,self.width()-40)))
        if self.isVisible() and event.type()==QEvent.Type.KeyPress:
            if event.key()==Qt.Key.Key_Escape:
                self.reject();return True
            if event.key() in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                widgets=[w for w in self.card.findChildren(QWidget) if w.isVisible() and w.isEnabled() and w.focusPolicy() & Qt.FocusPolicy.TabFocus and not w.parentWidget().inherits('QAbstractSpinBox')]
                if widgets:
                    current=QApplication.focusWidget()
                    i=widgets.index(current) if current in widgets else -1
                    backwards=event.key()==Qt.Key.Key_Backtab or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    widgets[(i+(-1 if backwards else 1))%len(widgets)].setFocus()
                return True
            if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
                current=QApplication.focusWidget()
                if isinstance(current,QLineEdit):
                    if current.property('navigateOnReturn'):
                        return False
                if current is self.cancel:
                    self.reject()
                else:
                    self.accept()
                return True
        return super().eventFilter(obj,event)

    def show_error(self,text):
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def accept(self):
        try:
            if self.validate():
                self.finish(True)
        except Exception as exc:
            self.show_error(str(exc))

    def reject(self):
        self.finish(False)

    def finish(self,result):
        self.result=result
        self.hide()
        if self.loop:
            self.loop.quit()

    def exec(self,focus=None):
        if getattr(self.owner,'modal',None):
            self.deleteLater()
            return False
        self.owner.modal=self
        actions=[(a,a.isEnabled()) for a in self.owner.actions()]
        for a,_ in actions:a.setEnabled(False)
        siblings=[(w,w.isEnabled()) for w in self.parentWidget().findChildren(QWidget,options=Qt.FindChildOption.FindDirectChildrenOnly) if not isinstance(w,Modal)]
        for widget,_ in siblings:widget.setEnabled(False)
        app=QApplication.instance()
        self.loop=QEventLoop(self)
        app.installEventFilter(self)
        self.show()
        from .motion import fade_in
        fade_in(self.card)
        self.raise_()
        (focus or self.submit).setFocus()
        self.loop.exec()
        app.removeEventFilter(self)
        self.parentWidget().removeEventFilter(self)
        for a,enabled in actions:a.setEnabled(enabled)
        for widget,enabled in siblings:widget.setEnabled(enabled)
        self.owner.modal=None
        if self.previous_focus and self.previous_focus.isVisible():
            self.previous_focus.setFocus()
        self.deleteLater()
        return self.result


def name(owner,default,title='Profile name'):
    modal=Modal(owner,title,'Save')
    edit=QLineEdit(default)
    edit.setMaxLength(100)
    edit.setAccessibleName('Profile name')
    edit.setPlaceholderText('Profile name')
    edit.selectAll()
    modal.body.addWidget(edit)
    modal.validate=lambda:bool(edit.text().strip()) or modal.show_error('Enter a name.')
    return edit.text().strip() if modal.exec(edit) else None


def confirm(owner,title,action,description=''):
    modal=Modal(owner,title,action)
    if description:
        label=QLabel(description)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setProperty('role','muted')
        modal.body.addWidget(label)
    return modal.exec(modal.cancel)


def choose_color(owner,initial):
    modal=Modal(owner,'Background color','Choose')
    swatch=QLabel();swatch.setFixedHeight(64);swatch.setObjectName('colorPreview')
    modal.body.addWidget(swatch)
    edit=QLineEdit(initial.upper());edit.setMaxLength(7);edit.setAccessibleName('Hex color')
    modal.body.addWidget(edit)
    grid=QGridLayout();grid.setSpacing(8)
    for i,color in enumerate(['#000000','#181818','#353535','#707070','#B9B9B9','#FFFFFF',
                              '#21352D','#3C5548','#64786A','#233347','#4C657E','#8BA4B9',
                              '#352A41','#685773','#A48DA8','#49352E','#8E6655','#C69B7D']):
        button=Button('');button.setFixedSize(48,30);button.setAccessibleName(color)
        button.setStyleSheet(f'background:{color};border:none;border-radius:6px;padding:0;min-height:0;')
        button.clicked.connect(lambda checked=False,value=color:edit.setText(value))
        grid.addWidget(button,i//6,i%6)
    modal.body.addLayout(grid)
    def update(text):
        color=QColor(text)
        if color.isValid():swatch.setStyleSheet(f'background:{color.name()};border-radius:8px;')
    edit.textChanged.connect(update);update(initial)
    modal.validate=lambda:bool(len(edit.text())==7 and edit.text().startswith('#') and QColor(edit.text()).isValid()) or modal.show_error('Enter a color such as #18232A.')
    return QColor(edit.text()).name() if modal.exec(edit) else None
