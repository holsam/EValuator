'''
EValuator: zoomable slice canvas for visualise gui
'''

# Import external dependencies
import numpy
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPixmap, QWheelEvent
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

# SliceCanvas: shows one rendered RGBA slice, ctrl/cmd + wheel zooms, right drag pans, plain wheel asks for another slice
class SliceCanvas(QGraphicsView):
    # z_scrolled: wheel steps, positive is up
    z_scrolled = Signal(int)

    # __init__: empty canvas
    def __init__(self) -> None:
        super().__init__()
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap = self._scene.addPixmap(QPixmap())
        self._size = (0, 0)
        self._pan: QPointF | None = None
        self._wheel = 0
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor('black'))
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    # image_size: (width, height) of the image shown in pixels, (0, 0) if none
    def image_size(self) -> tuple[int, int]:
        return self._size

    # set_image: show RGBA pixels, fitting the view the first time only so zoom and pan survive slice changes
    def set_image(self, pixels: numpy.ndarray) -> None:
        h, w, _ = pixels.shape
        first = self._size == (0, 0)
        # copy so the image owns its pixels once the array is gone
        self._pixmap.setPixmap(QPixmap.fromImage(QImage(pixels.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()))
        self._scene.setSceneRect(0, 0, w, h)
        self._size = (w, h)
        if first:
            self.fit()

    # fit: zoom to show the whole slice
    def fit(self) -> None:
        self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    # mousePressEvent: right button starts a pan
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._pan = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            super().mousePressEvent(event)

    # mouseMoveEvent: pan with the scroll bars
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pan is None:
            super().mouseMoveEvent(event)
            return
        delta = event.position() - self._pan
        self._pan = event.position()
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))

    # mouseReleaseEvent: end a pan
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton and self._pan is not None:
            self._pan = None
            self.unsetCursor()
        else:
            super().mouseReleaseEvent(event)

    # wheelEvent: zoom with Ctrl or Cmd, else scroll z one slice per notch
    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            factor = 1.25 ** (event.angleDelta().y() / 120)
            self.scale(factor, factor)
            return
        self._wheel += event.angleDelta().y()
        steps = int(self._wheel / 120)
        if steps:
            self._wheel -= steps * 120
            self.z_scrolled.emit(steps)
