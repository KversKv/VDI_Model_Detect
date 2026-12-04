import logging
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from version import __version__
from vdi_model_detect.ui.main_window import MainWindow


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)
    app.setApplicationName("VDI Model Detect")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("VDI")
    app.setStyle("Fusion")
    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    app_icon = QIcon(str(base_dir / "assets" / "app_icon.png"))
    app.setWindowIcon(app_icon)
    families = set(QFontDatabase.families())
    for family in ("Microsoft YaHei UI", "Microsoft YaHei", "SimSun"):
        if family in families:
            app.setFont(QFont(family, 10))
            break
    window = MainWindow()
    window.setWindowIcon(app_icon)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
