from PyQt6.QtWidgets import QVBoxLayout, QWidget
from PyQt6.QtCore import QObject


# class MoveWidget(QObject):
class MoveWidget:
    """
    Move a widget from one one parent widget to another
    Uses:
        -   Used for moving endoscope camera feed
    """

    def move_widget(self, widget: QWidget, parent_widget: QWidget):
        """Moves widget, creates a layout if needed"""
        old_parent = widget.parentWidget()
        if old_parent and old_parent.layout():
            old_parent.layout().removeWidget(widget)

        widget.setParent(parent_widget)
        layout = parent_widget.layout()
        if layout is None:
            layout = QVBoxLayout(parent_widget)
            parent_widget.setLayout(layout)
        layout.addWidget(widget)
        widget.show()

    def create_widget(self, widget: QWidget, parent_widget: QWidget):
        """Creates layout for the widget"""
        if parent_widget.layout() is None:
            layout = QVBoxLayout(parent_widget)
            parent_widget.setLayout(layout)
        else:
            layout = parent_widget.layout()
        layout.addWidget(widget)
        widget.show()
