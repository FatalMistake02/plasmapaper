from PyQt6.QtCore import Qt, QEvent
from PyQt6.QtWidgets import QWidget, QFrame
from .appearance import icon


class TitleBar(QFrame):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.drag_origin=None
        self.window_origin=None
        self.setObjectName('topbar')

    def eventFilter(self,obj,event):
        if obj.objectName()=='windowClose':
            if event.type()==QEvent.Type.Enter:obj.setIcon(icon('close','#ffffff'))
            elif event.type()==QEvent.Type.Leave:obj.setIcon(icon('close',self.owner.tokens['muted']))
        return super().eventFilter(obj,event)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.drag_origin=None
            handle=self.owner.windowHandle()
            if handle and handle.startSystemMove():
                event.accept();return
            if not self.owner.isMaximized():
                self.drag_origin=event.globalPosition().toPoint()
                self.window_origin=self.owner.pos()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self.drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.owner.move(self.window_origin+event.globalPosition().toPoint()-self.drag_origin)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        self.drag_origin=None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.drag_origin=None
            self.owner.toggle_maximized()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class ResizeGrip(QWidget):
    def __init__(self,owner,edges,cursor):
        super().__init__(owner)
        self.owner=owner
        self.edges=edges
        self.setCursor(cursor)
        self.origin=None
        self.initial=None

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.origin=None
            handle=self.owner.windowHandle()
            if handle and handle.startSystemResize(self.edges):
                event.accept();return
            self.origin=event.globalPosition().toPoint()
            self.initial=self.owner.geometry()
            event.accept()

    def mouseMoveEvent(self,event):
        if self.origin is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        delta=event.globalPosition().toPoint()-self.origin
        rect=self.initial.adjusted(0,0,0,0)
        if self.edges & Qt.Edge.LeftEdge:rect.setLeft(min(self.initial.left()+delta.x(),self.initial.right()-self.owner.minimumWidth()+1))
        if self.edges & Qt.Edge.RightEdge:rect.setRight(max(self.initial.right()+delta.x(),self.initial.left()+self.owner.minimumWidth()-1))
        if self.edges & Qt.Edge.TopEdge:rect.setTop(min(self.initial.top()+delta.y(),self.initial.bottom()-self.owner.minimumHeight()+1))
        if self.edges & Qt.Edge.BottomEdge:rect.setBottom(max(self.initial.bottom()+delta.y(),self.initial.top()+self.owner.minimumHeight()-1))
        self.owner.setGeometry(rect)

    def mouseReleaseEvent(self,event):
        self.origin=None
        super().mouseReleaseEvent(event)


def create_grips(owner):
    L,R,T,B=Qt.Edge.LeftEdge,Qt.Edge.RightEdge,Qt.Edge.TopEdge,Qt.Edge.BottomEdge
    return [ResizeGrip(owner,edges,cursor) for edges,cursor in (
        (L,Qt.CursorShape.SizeHorCursor),(R,Qt.CursorShape.SizeHorCursor),
        (T,Qt.CursorShape.SizeVerCursor),(B,Qt.CursorShape.SizeVerCursor),
        (L|T,Qt.CursorShape.SizeFDiagCursor),(R|B,Qt.CursorShape.SizeFDiagCursor),
        (R|T,Qt.CursorShape.SizeBDiagCursor),(L|B,Qt.CursorShape.SizeBDiagCursor))]


def place_grips(owner):
    if not hasattr(owner,'resize_grips'):return
    w,h=owner.width(),owner.height()
    thickness,corner=4,9
    boxes=[(0,corner,thickness,h-2*corner),(w-thickness,corner,thickness,h-2*corner),
           (corner,0,w-2*corner,thickness),(corner,h-thickness,w-2*corner,thickness),
           (0,0,corner,corner),(w-corner,h-corner,corner,corner),
           (w-corner,0,corner,corner),(0,h-corner,corner,corner)]
    for grip,box in zip(owner.resize_grips,boxes):
        grip.setGeometry(*box)
        grip.setVisible(not owner.isMaximized() and not owner.isFullScreen())
        grip.raise_()
