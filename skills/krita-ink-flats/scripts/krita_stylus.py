"""Play an authored cubic stroke through the visible Krita 5 / Qt 5 brush."""
import math
import time
from bisect import bisect_right


def sample_stroke(controls, pressure, spacing=3.0):
    """Return document-space (x, y, pressure) samples at even arc-length intervals."""
    controls = [tuple(map(float, point)) for point in controls]
    weights = list(map(float, pressure))
    if len(controls) < 4 or (len(controls) - 1) % 3:
        raise ValueError('Supply a start and three control points per cubic segment')
    if any(len(p) != 2 or not all(map(math.isfinite, p)) for p in controls):
        raise ValueError('Expected finite (x, y) document coordinates')
    if not weights or not all(0 <= p <= 1 for p in weights):
        raise ValueError('Pressure must be in [0, 1]')
    if not math.isfinite(spacing) or spacing <= 0:
        raise ValueError('Spacing must be positive')

    path = [controls[0]]
    distance = [0.0]
    for i in range(0, len(controls) - 1, 3):
        curve = controls[i:i + 4]
        polygon_length = sum(math.dist(a, b) for a, b in zip(curve, curve[1:]))
        if polygon_length == 0:
            continue
        count = max(6, math.ceil(2 * polygon_length / spacing))
        for j in range(1, count + 1):
            t = j / count
            u = 1 - t
            coefficients = (u**3, 3*u*u*t, 3*u*t*t, t**3)
            point = tuple(sum(c * v for c, v in zip(coefficients, axis)) for axis in zip(*curve))
            step = math.dist(path[-1], point)
            if step > 0:
                distance.append(distance[-1] + step)
                path.append(point)
    if distance[-1] == 0:
        raise ValueError('A stroke needs measurable travel')
    steps = max(4, math.ceil(distance[-1] / spacing))
    samples = []
    for i in range(steps + 1):
        fraction = i / steps
        at = fraction * distance[-1]
        k = min(bisect_right(distance, at) - 1, len(path) - 2)
        mix = (at - distance[k]) / (distance[k + 1] - distance[k])
        x, y = (a + (b - a) * mix for a, b in zip(path[k], path[k + 1]))
        pos = fraction * (len(weights) - 1)
        n = int(pos)
        force = weights[n] + (weights[min(n + 1, len(weights) - 1)] - weights[n]) * (pos - n)
        samples.append((x, y, force))
    return samples


def stroke(document, layer, controls, pressure=(.14, .78, .96, .68, .08), *, spacing=3.0, interval_ms=10):
    """Use the current preset and foreground colour. Return after the actual pen lifts."""
    from krita import Krita
    from PyQt5 import sip
    from PyQt5.QtCore import QEvent, QEventLoop, QPointF, QRectF, Qt, QTimer
    from PyQt5.QtGui import QColor, QPainter, QPen, QTabletEvent
    from PyQt5.QtWidgets import QApplication, QMdiArea, QWidget

    class Nib(QWidget):
        cancelled = False

        def paintEvent(self, event):
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            for color, width in (('#4b4351', 2.4), ('#fff8ed', 1.0)):
                painter.setPen(QPen(QColor(color), width))
                painter.drawEllipse(QRectF(3.5, 3.5, 7, 7))

        def eventFilter(self, watched, event):
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.cancelled = True
            return False

    if not isinstance(interval_ms, int) or interval_ms < 1:
        raise ValueError('Use a positive event interval in milliseconds')
    samples = sample_stroke(controls, pressure, spacing)
    app = Krita.instance()
    qt = QApplication.instance()
    win = app.activeWindow()
    view = win.activeView() if win else None
    if not view or document is None or layer is None or layer.type() != 'paintlayer':
        raise ValueError('Select a paint layer on the intended open document')
    doc_id, layer_id = document.rootNode().uniqueId(), layer.uniqueId()

    def target_matches():
        current = win.activeView()
        return (current is not None and current.document().rootNode().uniqueId() == doc_id
                and current.document().activeNode().uniqueId() == layer_id)

    if not target_matches() or layer.locked() or not layer.visible():
        raise RuntimeError('Select the intended visible, unlocked paint layer')
    if qt.activeModalWidget() is not None or qt.property('kritaInkFlatsStroke'):
        raise RuntimeError('Close the modal dialog or finish the current stroke first')
    foreground = qt.activeWindow()
    if foreground is not None and foreground != win.qwindow():
        raise RuntimeError('Return focus to the painting window before starting the stroke')
    mdi = win.qwindow().findChild(QMdiArea)
    pane = mdi.activeSubWindow() if mdi else None
    classes = {'KisOpenGLCanvas2', 'KisQPainterCanvas', 'KisCanvasWidget', 'KisQPainterCanvasBase'}
    widgets = [w for w in (pane or win.qwindow()).findChildren(QWidget)
               if w.isVisible() and w.metaObject().className() in classes]
    if len(widgets) != 1:
        raise RuntimeError('Could not identify a single visible Krita canvas')
    widget = widgets[0]
    app.action('KritaShape/KisToolBrush').trigger()
    image_to_flake, ok = view.flakeToImageTransform().inverted()
    if not ok:
        raise RuntimeError('The current canvas transform is singular')
    canvas = view.flakeToCanvasTransform()
    points = [(canvas.map(image_to_flake.map(QPointF(x, y))), p) for x, y, p in samples]
    if any(not widget.rect().contains(pos.toPoint()) for pos, _ in points):
        raise ValueError('Pan or zoom so the entire stroke is visible')

    def emit(kind, pos, force):
        pixel = pos.toPoint()
        screen = QPointF(widget.mapToGlobal(pixel)) + pos - QPointF(pixel)
        button = Qt.NoButton if kind == QEvent.TabletMove else Qt.LeftButton
        buttons = Qt.NoButton if kind == QEvent.TabletRelease else Qt.LeftButton
        event = QTabletEvent(kind, pos, screen, QTabletEvent.Stylus, QTabletEvent.Pen, force,
                             0, -12, 0., 0., 0, Qt.NoModifier, 27159, button, buttons)
        event.setTimestamp(int(time.monotonic() * 1000))
        qt.sendEvent(widget, event)

    nib = Nib(widget)
    nib.setAttribute(Qt.WA_TransparentForMouseEvents)
    nib.setAttribute(Qt.WA_NoSystemBackground)
    nib.setFocusPolicy(Qt.NoFocus)
    nib.resize(15, 15)
    qt.installEventFilter(nib)
    qt.setProperty('kritaInkFlatsStroke', True)
    loop = QEventLoop()
    pressed = False
    last = points[0][0]
    try:
        emit(QEvent.TabletPress, last, points[0][1])
        pressed = True
        for pos, force in points:
            if nib.cancelled:
                raise InterruptedError('The stroke was cancelled with Escape')
            if sip.isdeleted(widget) or not widget.isVisible() or qt.activeModalWidget() is not None:
                raise InterruptedError('The canvas became unavailable during the stroke')
            if not target_matches():
                raise InterruptedError('The active document or paint layer changed during the stroke')
            if view.flakeToCanvasTransform() != canvas:
                raise InterruptedError('The canvas panned, zoomed or rotated during the stroke')
            last = pos
            nib.move(round(pos.x()) - 7, round(pos.y()) - 7)
            nib.show()
            nib.raise_()
            emit(QEvent.TabletMove, pos, force)
            QTimer.singleShot(interval_ms, loop.quit)
            loop.exec_()
    finally:
        try:
            if pressed and not sip.isdeleted(widget):
                emit(QEvent.TabletRelease, last, 0.)
        finally:
            qt.setProperty('kritaInkFlatsStroke', False)
            if not sip.isdeleted(nib):
                qt.removeEventFilter(nib)
                nib.hide()
                nib.deleteLater()
