from PyQt6.QtCore import QObject, QEvent, QTimer, pyqtSignal, QTime, Qt
from PyQt6.QtWidgets import QLineEdit


class FilterTab(QObject):
    """On pressing "tab" move to next input"""

    def __init__(self, entries: dict, defaults: dict, parent: QObject | None = None):
        super().__init__()
        self.entries = entries
        self.defaults = defaults

    def eventFilter(self, source, event):
        if event.type() == QEvent.Type.FocusOut:
            if source in self.entries.values():
                if not source.text():
                    key = self._find_key(source)
                    if key:
                        source.setText(str(self.defaults[key]()))
        return super().eventFilter(source, event)

    def _find_key(self, widget: QLineEdit):
        for k, v in self.entries.items():
            if v is widget:
                return k
        return None


class FilterHighlight(QObject):
    """On clicking an input which contains a value, highlight it"""

    def __init__(self, entries: dict, parent: QObject | None = None):
        super().__init__()
        self.entries = entries

    def eventFilter(self, source, event):
        if event.type() == QEvent.Type.FocusIn:
            if isinstance(source, QLineEdit) and source in self.entries.values():
                if source.text():
                    QTimer.singleShot(0, source.selectAll)
        return super().eventFilter(source, event)


# class OverlayMouseEventFilter(QObject):
#     """Event filter that passes mouse events to children, but blocks others from passing through"""
#     def __init__(self, overlay_widget, button_widget):
#         super().__init__()
#         self.overlay = overlay_widget
#         self.button = button_widget
#         self.overlay.setMouseTracking(True)
#         self.button.setMouseTracking(True)

#     def eventFilter(self, obj, event):
#         if event.type() == QEvent.Type.MouseMove:
#             mouse_pos = self.button.mapFrom(self.overlay, event.pos())

#             if self.button.rect().contains(mouse_pos):
#                 print("over button")
#                 return False
#             else:
#                 print("not over button")
#                 return True

#         return False


class singleClick(QObject):
    Pressed = pyqtSignal()

    def eventFilter(self, a0, a1):
        if a1.type() == a1.Type.MouseButtonPress:
            # print(f"Widgete pressed: {a0}")
            self.Pressed.emit()
        return super().eventFilter(a0, a1)


class doubleClick(QObject):
    doubleClicked = pyqtSignal(object)

    def __init__(self, double_click_interval=100):
        super().__init__()
        self.interval = double_click_interval
        self.last_click_time = QTime()

    def eventFilter(self, a0, a1):
        if a1.type() == a1.Type.MouseButtonDblClick:
            now = QTime.currentTime()

            if (
                self.last_click_time.isValid()
                and self.last_click_time.msecsTo(now) <= self.interval
            ):
                self.doubleClicked.emit(a0)
                self.last_click_time = QTime()
                # print(f"double clicked {a0}")

                return True

            self.last_click_time = now
            # return False
        elif a1.type() == a1.Type.MouseButtonPress:
            now = QTime.currentTime()

            if (
                self.last_click_time.isValid()
                and self.last_click_time.msecsTo(now) <= self.interval
            ):
                self.doubleClicked.emit(a0)
                self.last_click_time = QTime()
                # print(f"double clicked {a0}")

                return True

            self.last_click_time = now
        return False
        # return super().eventFilter(a0, a1)


class DebugFilter(QObject):
    def eventFilter(self, a0, a1):
        print(a0, a1.type())
        return False
