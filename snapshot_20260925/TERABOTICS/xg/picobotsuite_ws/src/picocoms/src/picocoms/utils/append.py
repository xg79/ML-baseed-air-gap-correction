from PyQt6.QtWidgets import QPlainTextEdit
from PyQt6.QtCore import QTimer
import logging


def append_bottom(widget: QPlainTextEdit, text: str) -> None:
    """
    Append text to the bottom of a QPlainTextEdit widget
    and scroll to the bottom.
    """
    scroll_bar = widget.verticalScrollBar()
    at_bottom = scroll_bar.value() == scroll_bar.maximum()

    widget.appendPlainText(text)

    if at_bottom:
        scroll_bar.setValue(scroll_bar.maximum())


def thread_safe_append_bottom(widget: QPlainTextEdit, text: str) -> None:
    """
    Thread-safe version of append_bottom using QTimer.singleShot.
    Schedules the append operation to be executed in the main thread.

    NEW NOTE:
    Cannot run in worker thread. Must run in main thread
    """
    QTimer.singleShot(0, lambda: append_bottom(widget, text))


def append_child_logger(parent: logging.Logger, name: str) -> logging.Logger:
    return logging.getLogger(f"{parent.name}.{name}")
