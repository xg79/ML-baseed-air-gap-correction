from PyQt6.QtWidgets import QMainWindow
from PyQt6.QtCore import Qt, QPoint


class MovableWindow(QMainWindow):
    RESIZE_MARGIN = 4

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self._drag_active = False
        self._drag_position = QPoint()

        self._resizing = False
        self._resize_dir = None
        self._draggable_widgets = []

        self.setMouseTracking(True)

    def mousePressEvent(self, a0):
        if a0.button() == Qt.MouseButton.LeftButton:
            pos = a0.position().toPoint()
            global_pos = a0.globalPosition().toPoint()

            edge = self._check_edge(pos)
            if edge:
                self._resizing = True
                self._resize_dir = edge
                self._drag_position = global_pos
                return

            for header in self._draggable_widgets:
                if header.geometry().contains(pos):
                    self._drag_active = True
                    self._drag_position = global_pos - self.frameGeometry().topLeft()
                    a0.accept()
                    return

    def mouseMoveEvent(self, a0):
        global_pos = a0.globalPosition().toPoint()

        if self._resizing and a0.buttons() == Qt.MouseButton.LeftButton:
            self._resize_window(global_pos)
            a0.accept()
            return

        if self._drag_active and a0.buttons() == Qt.MouseButton.LeftButton:
            self.move(global_pos - self._drag_position)
            a0.accept()
            return
        edge = self._check_edge(a0.position().toPoint())
        self._update_cursor(edge)

    def mouseReleaseEvent(self, a0):
        if a0.button() == Qt.MouseButton.LeftButton:
            self._drag_active = False
            self._resizing = False
            self._resize_dir = None
            self.unsetCursor()
            a0.accept()
        # return super().mouseReleaseEvent(a0)

    def _check_edge(self, pos):
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        margin = self.RESIZE_MARGIN
        on_left = "left" if x <= margin else ""
        on_right = "right" if x >= w - margin else ""
        on_top = "top" if y <= margin else ""
        on_bottom = "bottom" if y >= h - margin else ""
        # print(on_bottom + on_top + on_left + on_right)
        return on_bottom + on_top + on_left + on_right

    def _update_cursor(self, edge):
        if not edge:
            self.unsetCursor()
            return
        cursors = {
            "left": Qt.CursorShape.SizeHorCursor,
            "right": Qt.CursorShape.SizeHorCursor,
            "bottom": Qt.CursorShape.SizeVerCursor,
            "top": Qt.CursorShape.SizeVerCursor,
            "topleft": Qt.CursorShape.SizeBDiagCursor,
            "topright": Qt.CursorShape.SizeBDiagCursor,
            "bottomleft": Qt.CursorShape.SizeFDiagCursor,
            "bottomright": Qt.CursorShape.SizeFDiagCursor,
            "": None,
        }
        # print(edge)
        self.setCursor(cursors[edge])

    def _resize_window(self, global_pos):
        geometry = self.geometry()

        min_w = self.minimumSizeHint().width()
        min_h = self.minimumSizeHint().height()

        resized = False

        if "left" in self._resize_dir:
            new_left = global_pos.x()
            new_width = geometry.right() - new_left

            if new_width >= min_w:
                geometry.setLeft(new_left)
                resized = True
        elif "right" in self._resize_dir:
            new_right = global_pos.x()
            new_width = new_right - geometry.left()
            if new_width >= min_w:
                geometry.setRight(new_right)
                resized = True

        if "top" in self._resize_dir:
            new_top = global_pos.y()
            new_height = geometry.bottom() - new_top

            if new_height >= min_h:
                geometry.setTop(new_top)
                resized = True
        elif "bottom" in self._resize_dir:
            new_bottom = global_pos.y()
            new_height = new_bottom - geometry.top()
            if new_height >= min_h:
                geometry.setBottom(new_bottom)
                resized = True

        if resized:
            self.setGeometry(geometry)
            self._drag_position = global_pos
