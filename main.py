import sys

from PyQt6.QtWidgets import QApplication

from app import APP_NAME
from app.logging_setup import setup_logging
from app.ui.main_window import MainWindow
from app.ui.styles import apply_light_theme


def main():
    setup_logging()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    apply_light_theme(app)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
