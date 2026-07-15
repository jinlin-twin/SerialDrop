import sys
from app.logging_setup import setup_logging
def main():
    setup_logging()
    from PySide6.QtWidgets import QApplication
    from app.ui.main_window import MainWindow
    app=QApplication(sys.argv); app.setApplicationName("HC08FileTransfer"); window=MainWindow(); window.show(); return app.exec()
if __name__=="__main__": raise SystemExit(main())
