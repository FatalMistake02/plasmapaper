import math
import time
from PyQt6.QtCore import Qt, QTimer, QSettings, QPropertyAnimation, QEasingCurve, QRectF, QVariantAnimation, QEvent
from PyQt6.QtGui import QColor, QPainter, QPen, QPainterPath
from PyQt6.QtWidgets import QWidget, QGraphicsOpacityEffect, QStyleOptionButton, QStyle, QHBoxLayout, QMenu
from PyQt6.QtGui import QIcon
from .appearance import Button


def motion_enabled():
    settings = QSettings(str(__import__('pathlib').Path.home()/'.config/kdeglobals'), QSettings.Format.IniFormat)
    try:
        return float(settings.value('KDE/AnimationDurationFactor', 1)) > 0
    except (ValueError, TypeError):
        return True


def fade_in(widget):
    if not motion_enabled():
        return
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    previous = getattr(widget, '_fade', None)
    if previous:
        previous.stop()
    animation = QPropertyAnimation(effect,b'opacity',widget)
    animation.setDuration(150)
    animation.setStartValue(.25)
    animation.setEndValue(1.)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    widget._fade = animation
    animation.start()


class StatusIndicator(QWidget):
    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,True)
        self.owner = owner
        self.setFixedSize(18,18)
        self.status = 'idle'
        self.phase = 0.
        self.morph = 0.
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)
        self.started = time.monotonic()

    def set_status(self, status):
        previous = self.status
        now = time.monotonic()
        phase = ((now-self.started)/.620)%1 if previous=='saving' else 0.
        self.status = status
        self.setAccessibleName({'saving':'Saving','saved':'Saved','error':'Error'}.get(status,''))
        self.timer.stop()
        if status == 'saving':
            self.started = now
            self.phase = self.morph = 0.
        elif status == 'saved':
            self.start_phase = phase
            self.end_phase = 1.3
            remaining = 1.3 if phase<=.001 else 1.3-phase
            self.finish_duration = max(.120,remaining*.620)
            self.started = now
            self.phase = phase
            self.morph = 0.
        if motion_enabled() and status in ('saving','saved'):
            self.timer.start()
        elif status == 'saved':
            self.phase = .3
            self.morph = 1.
        self.update()

    def tick(self):
        elapsed = time.monotonic()-self.started
        if self.status == 'saving':
            self.phase = elapsed/.620
        elif self.status == 'saved':
            if elapsed < self.finish_duration:
                self.phase = self.start_phase+(self.end_phase-self.start_phase)*elapsed/self.finish_duration
            else:
                self.phase = .3
                progress = min(1.,(elapsed-self.finish_duration)/.320)
                self.morph = 1-(1-progress)**3
                if progress == 1:
                    self.timer.stop()
        self.update()

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self,event):
        if self.status == 'idle':
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(.9,.9)
        primary = self.parentWidget() and self.parentWidget().property('variant')=='primary'
        color = QColor(self.owner.tokens['primary_text' if primary else 'text'])
        p.setPen(QPen(color,1.9,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        circumference = 2*math.pi*6.7
        dash = .72*circumference
        start = 45-self.phase*360-self.morph*dash/circumference*360
        length = dash+(.01-dash)*self.morph
        p.drawArc(QRectF(3.3,3.3,13.4,13.4),round(start*16),-round(length/circumference*360*16))
        opacity = min(1,self.morph/.25)
        check_fraction = max(0,(self.morph-.35)/.65)
        if opacity>0 and check_fraction>0:
            p.setOpacity(opacity)
            p.setPen(QPen(color,2.05,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            path = QPainterPath()
            path.moveTo(15.2,6.6)
            path.lineTo(8.3,13.7)
            path.lineTo(5,10.5)
            length = min(path.length(),16*check_fraction)
            reveal = QPainterPath()
            reveal.moveTo(path.pointAtPercent(0))
            for i in range(1,33):
                reveal.lineTo(path.pointAtPercent(path.percentAtLength(length*i/32)))
            p.drawPath(reveal)


class StatusButton(Button):
    def __init__(self,text,owner):
        super().__init__(text)
        self.indicator = StatusIndicator(owner,self)
        self.indicator.hide()
        self.glyph_opacity = QGraphicsOpacityEffect(self.indicator)
        self.indicator.setGraphicsEffect(self.glyph_opacity)
        self.glyph_opacity.setOpacity(0.)
        self.layout_progress = 0.
        self.feedback_visible = False
        self.content_animation = QVariantAnimation(self)
        self.content_animation.setDuration(200)
        self.content_animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.content_animation.valueChanged.connect(self.animate_content)
        self.content_animation.finished.connect(self.finish_content)
        self.setAccessibleName(text)

    def set_status(self,status):
        visible = status!='idle'
        if visible:
            self.indicator.show()
            self.indicator.set_status(status)
        self.setAccessibleName(self.text() + ({'saving':': saving','saved':': complete','error':': failed'}.get(status,'')))
        if visible!=self.feedback_visible:
            self.feedback_visible=visible
            self.content_animation.stop()
            target=1. if visible else 0.
            if motion_enabled():
                self.content_animation.setStartValue(self.layout_progress)
                self.content_animation.setEndValue(target)
                self.content_animation.start()
            else:
                self.animate_content(target)
                self.finish_content()
        self.place_indicator()
        self.update()

    def animate_content(self,value):
        self.layout_progress=value
        self.glyph_opacity.setOpacity(value)
        self.place_indicator()
        self.update()

    def finish_content(self):
        if not self.feedback_visible:
            self.indicator.set_status('idle')
            self.indicator.hide()
        self.update()

    def place_indicator(self):
        width=self.fontMetrics().horizontalAdvance(self.text())+26*self.layout_progress
        self.indicator.move(round((self.width()-width)/2),round((self.height()-18)/2))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.place_indicator()

    def paintEvent(self,event):
        if self.layout_progress==0 and not self.feedback_visible:
            return super().paintEvent(event)
        option=QStyleOptionButton()
        self.initStyleOption(option)
        option.text=''
        option.icon=QIcon()
        option.state |= QStyle.StateFlag.State_Enabled
        painter=QPainter(self)
        self.style().drawControl(QStyle.ControlElement.CE_PushButton,option,painter,self)
        primary=self.property('variant')=='primary'
        painter.setPen(QColor(self.indicator.owner.tokens['primary_text' if primary else 'text']))
        width=self.fontMetrics().horizontalAdvance(self.text())
        left=(self.width()-width)/2+13*self.layout_progress
        painter.drawText(QRectF(left,0,width,self.height()),Qt.AlignmentFlag.AlignCenter,self.text())


class RevealSlot(QWidget):
    def __init__(self,button,parent):
        super().__init__(parent)
        self.button=button
        layout=QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(button)
        self.expanded=False
        self.animation=QVariantAnimation(self)
        self.animation.setDuration(180)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.valueChanged.connect(lambda v:self.setFixedWidth(round(v)))
        self.animation.finished.connect(self.finish)
        self.setFixedWidth(0)
        self.hide()
        parent.installEventFilter(self)

    def target_width(self):
        margins=self.parentWidget().layout().contentsMargins()
        return max(self.button.sizeHint().width(),round((self.parentWidget().width()-margins.left()-margins.right()-8)/2))

    def reveal(self,visible):
        if visible==self.expanded:
            return
        self.expanded=visible
        self.animation.stop()
        if visible:
            self.show()
            self.button.show()
        target=self.target_width() if visible else 0
        if motion_enabled():
            self.animation.setStartValue(float(self.width()))
            self.animation.setEndValue(float(target))
            self.animation.start()
        else:
            self.setFixedWidth(target)
            self.finish()

    def finish(self):
        if not self.expanded:
            self.button.hide()
            self.hide()

    def eventFilter(self,obj,event):
        if event.type()==QEvent.Type.Resize and self.expanded:
            if self.animation.state()==self.animation.State.Running:
                self.animation.setEndValue(float(self.target_width()))
            else:
                self.setFixedWidth(self.target_width())
        return super().eventFilter(obj,event)


class AnimatedMenu(QMenu):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True)
        self.opacity_effect=QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity_effect)
        self.open_animation=QPropertyAnimation(self.opacity_effect,b'opacity',self)
        self.open_animation.setDuration(110)
        self.open_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def showEvent(self,event):
        super().showEvent(event)
        self.open_animation.stop()
        self.opacity_effect.setOpacity(1.)
        if motion_enabled():
            self.open_animation.setStartValue(0.)
            self.open_animation.setEndValue(1.)
            self.open_animation.start()

    def hideEvent(self,event):
        self.open_animation.stop()
        super().hideEvent(event)


class AnimatedIconButton(Button):
    def __init__(self,text='',parent=None):
        super().__init__(text,parent)
        self.icon_progress=0.
        self.icon_mode=None
        self.previous_icon=QIcon()
        self.icon_animation=QVariantAnimation(self)
        self.icon_animation.setStartValue(0.)
        self.icon_animation.setEndValue(1.)
        self.icon_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.icon_animation.valueChanged.connect(self.icon_frame)
        self.icon_animation.finished.connect(self.finish_icon)

    def spin(self):
        if self.icon_mode=='spin' and self.icon_animation.state()==self.icon_animation.State.Running:
            return
        self.start_icon('spin',620)

    def transition_icon(self,previous):
        self.previous_icon=previous
        self.start_icon('swap',240)

    def start_icon(self,mode,duration):
        self.icon_animation.stop()
        self.icon_mode=mode
        self.icon_progress=0.
        if motion_enabled():
            self.icon_animation.setDuration(duration)
            self.icon_animation.start()
        else:
            self.finish_icon()

    def icon_frame(self,value):
        self.icon_progress=value
        self.update()

    def finish_icon(self):
        self.icon_mode=None
        self.previous_icon=QIcon()
        self.update()

    def paintEvent(self,event):
        if not self.icon_mode:
            return super().paintEvent(event)
        option=QStyleOptionButton()
        self.initStyleOption(option)
        option.icon=QIcon()
        painter=QPainter(self)
        self.style().drawControl(QStyle.ControlElement.CE_PushButton,option,painter,self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(self.width()/2,self.height()/2)
        size=self.iconSize()
        target=QRectF(-size.width()/2,-size.height()/2,size.width(),size.height())
        def draw(icon,opacity,angle):
            painter.save()
            painter.setOpacity(opacity)
            painter.rotate(angle)
            painter.drawPixmap(target,icon.pixmap(size*2),QRectF(0,0,size.width()*2,size.height()*2))
            painter.restore()
        if self.icon_mode=='spin':
            draw(self.icon(),1,self.icon_progress*360)
        else:
            draw(self.previous_icon,1-self.icon_progress,-90*self.icon_progress)
            draw(self.icon(),self.icon_progress,90*(1-self.icon_progress))
