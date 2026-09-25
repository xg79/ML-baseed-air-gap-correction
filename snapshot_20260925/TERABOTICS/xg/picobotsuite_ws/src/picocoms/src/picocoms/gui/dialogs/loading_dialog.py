from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QWidget,
    QApplication,
    QStackedWidget,
)
from PyQt6.uic import loadUi
from picocoms.utils.paths import BASE
from PyQt6.QtCore import Qt, pyqtSignal, QThread, QObject
import sys


class LoadingWorker(QObject):
    finished = pyqtSignal()
    progress = pyqtSignal(str, int)  # message, percentage

    def __init__(self):
        super().__init__()

    def run(self):
        try:
            QThread.msleep(3000)  # Brief delay

        except Exception as e:
            import traceback

            traceback.print_exc()
        finally:
            self.finished.emit()


class LoadingDialog(QDialog):
    """Splash screen shown during application initialization"""

    file_path = BASE / "gui" / "ui" / "loading_dialog.ui"
    finished = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__()

        loadUi(self.file_path, self)

        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)

        screen = parent.screen() if parent else None
        if screen:
            geometry = screen.geometry()
            x = (geometry.width() - self.width()) // 2
            y = (geometry.height() - self.height()) // 2
            self.move(x, y)

        self.worker_thread = None

    def start_loading(self, main_window, chosen_display):
        self.show()
        QApplication.processEvents()

        self.worker = LoadingWorker()

        self.worker_thread = QThread()
        self.worker.moveToThread(self.worker_thread)

        self.worker_thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.finished.emit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker.finished.connect(self.accept)
        self.worker_thread.start()


def main():
    app = QApplication(sys.argv)

    main_window = QWidget()
    main_window.resize(800, 600)

    # chosen_display = QStackedWidget()
    # for i in range(5):
    #     page = QWidget()
    #     layout = QVBoxLayout(page)
    #     label = QLabel(f"Page {i + 1}")
    #     layout.addWidget(label)
    #     chosen_display.addWidget(page)

    loading_screen = LoadingDialog(main_window)
    loading_screen.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
