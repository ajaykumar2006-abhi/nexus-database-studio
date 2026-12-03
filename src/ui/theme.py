"""NEXUS visual language — warm ivory surfaces, indigo accents, precise tables."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

IVORY = "#F7F5F0"
WHITE = "#FFFFFF"
INDIGO = "#6554C0"
INDIGO_DARK = "#5344A8"
INDIGO_SOFT = "#EFEBFA"
INK = "#29263D"
INK_SOFT = "#4A465F"
MUTED = "#6C6980"
BORDER = "#DCD8CE"
BORDER_SOFT = "#EAE6DC"
GREEN = "#257552"
GREEN_SOFT = "#E6F4EE"
AMBER = "#8F5F14"
AMBER_SOFT = "#FBF1DF"
RED = "#B4384A"
RED_SOFT = "#FBEAEC"
BLUE = "#3A6EA5"

COLORS = {
    "ivory": IVORY,
    "white": WHITE,
    "indigo": INDIGO,
    "ink": INK,
    "muted": MUTED,
    "border": BORDER,
    "green": GREEN,
    "amber": AMBER,
    "red": RED,
}

UI_FAMILY = "IBM Plex Sans"
MONO_FAMILY = "JetBrains Mono"

STATUS_COLORS = {
    "ok": GREEN,
    "success": GREEN,
    "error": RED,
    "failed": RED,
    "warning": AMBER,
    "info": INDIGO,
}


def ui_font(size_px: int = 13, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(UI_FAMILY)
    font.setPixelSize(size_px)
    font.setWeight(weight)
    return font


def mono_font(size_px: int = 12, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(MONO_FAMILY)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(size_px)
    font.setWeight(weight)
    return font


def load_fonts(assets_dir: Path) -> dict[str, str]:
    families: dict[str, str] = {}
    font_dir = assets_dir / "fonts"
    if not font_dir.exists():
        return families
    for path in sorted(font_dir.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id == -1:
            continue
        loaded = QFontDatabase.applicationFontFamilies(font_id)
        if loaded:
            families[path.stem] = loaded[0]
    return families


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(IVORY))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(INK))
    palette.setColor(QPalette.ColorRole.Base, QColor(WHITE))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#FBFAF7"))
    palette.setColor(QPalette.ColorRole.Text, QColor(INK))
    palette.setColor(QPalette.ColorRole.Button, QColor(WHITE))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(INK))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(INDIGO))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(WHITE))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(WHITE))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(INK))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#9A96A8"))
    app.setPalette(palette)
    app.setFont(ui_font(13))
    app.setStyleSheet(STYLESHEET + FOCUS_STYLESHEET)


STYLESHEET = f"""
QWidget {{
    color: {INK};
    background-color: {IVORY};
    font-family: "{UI_FAMILY}";
    font-size: 13px;
}}
QMainWindow, QDialog, QMenuBar {{
    background-color: {IVORY};
}}
QFrame#Panel {{
    background-color: {WHITE};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
QFrame#PanelFlat {{
    background-color: {WHITE};
    border: 1px solid {BORDER_SOFT};
    border-radius: 6px;
}}
QFrame#TopBar {{
    background-color: {WHITE};
    border-bottom: 1px solid {BORDER};
}}
QFrame#ViewBar {{
    background-color: {WHITE};
    border-bottom: 1px solid {BORDER};
}}
QFrame#Divider {{
    background-color: {BORDER_SOFT};
    max-height: 1px;
    border: none;
}}
QLabel {{
    background: transparent;
}}
QLabel#Wordmark {{
    font-size: 17px;
    font-weight: 700;
    letter-spacing: 3px;
    color: {INK};
}}
QLabel#AppSub {{
    font-size: 10px;
    color: {MUTED};
    letter-spacing: 1px;
}}
QLabel#PageTitle {{
    font-size: 19px;
    font-weight: 600;
    color: {INK};
}}
QLabel#PageHint {{
    font-size: 12px;
    color: {MUTED};
}}
QLabel#SectionTitle {{
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 1.1px;
    color: {MUTED};
}}
QLabel#Muted {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#Small {{
    color: {MUTED};
    font-size: 11px;
}}
QLabel#Mono {{
    font-family: "{MONO_FAMILY}";
    font-size: 11px;
    color: {INK_SOFT};
}}
QLabel#Metric {{
    font-family: "{MONO_FAMILY}";
    font-size: 22px;
    font-weight: 600;
    color: {INK};
}}
QPushButton {{
    background-color: {WHITE};
    color: {INK};
    border: 1px solid {BORDER};
    border-radius: 5px;
    padding: 6px 13px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    border-color: {INDIGO};
    color: {INDIGO_DARK};
}}
QPushButton:pressed {{
    background-color: {INDIGO_SOFT};
}}
QPushButton:disabled {{
    color: #A9A5B6;
    border-color: {BORDER_SOFT};
    background-color: #FBFAF8;
}}
QPushButton[primary="true"] {{
    background-color: {INDIGO};
    color: white;
    border: 1px solid {INDIGO};
}}
QPushButton[primary="true"]:hover {{
    background-color: {INDIGO_DARK};
}}
QPushButton[quiet="true"] {{
    background: transparent;
    border: 1px solid transparent;
    color: {INDIGO_DARK};
}}
QPushButton[quiet="true"]:hover {{
    background-color: {INDIGO_SOFT};
}}
QPushButton[danger="true"] {{
    color: {RED};
    border-color: #E3BCC2;
}}
QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 3px;
}}
QToolButton:hover {{
    background-color: {INDIGO_SOFT};
    border-color: {BORDER_SOFT};
}}
QToolButton:checked {{
    background-color: {INDIGO_SOFT};
}}
QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit {{
    background-color: {WHITE};
    border: 1px solid {BORDER};
    border-radius: 5px;
    padding: 6px 8px;
    color: {INK};
    selection-background-color: {INDIGO_SOFT};
    selection-color: {INK};
    font-size: 12px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {INDIGO};
}}
QPlainTextEdit#SqlEditor {{
    background-color: {WHITE};
    border: 1px solid {BORDER};
    border-radius: 4px;
    font-family: "{MONO_FAMILY}";
    font-size: 13px;
    padding: 8px;
    selection-background-color: #D9D3F3;
    selection-color: {INK};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox::down-arrow {{
    image: url({(Path(__file__).resolve().parent.parent.parent / "assets" / "icons" / "arrow-down.svg").as_posix()});
    width: 10px;
    height: 10px;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 18px;
    background-color: #F6F3EC;
    border-left: 1px solid {BORDER};
}}
QSpinBox::up-button {{
    subcontrol-position: top right;
    border-top-right-radius: 5px;
    image: url({(Path(__file__).resolve().parent.parent.parent / "assets" / "icons" / "arrow-up.svg").as_posix()});
}}
QSpinBox::down-button {{
    subcontrol-position: bottom right;
    border-bottom-right-radius: 5px;
    image: url({(Path(__file__).resolve().parent.parent.parent / "assets" / "icons" / "arrow-down.svg").as_posix()});
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {INDIGO_SOFT};
}}
QComboBox QAbstractItemView {{
    background-color: {WHITE};
    border: 1px solid {BORDER};
    selection-background-color: {INDIGO_SOFT};
    selection-color: {INK};
    outline: 0;
    padding: 3px;
}}
QTableView, QTreeView, QListView {{
    background-color: {WHITE};
    alternate-background-color: #FBFAF7;
    border: 1px solid {BORDER};
    border-radius: 4px;
    gridline-color: {BORDER_SOFT};
    selection-background-color: {INDIGO_SOFT};
    selection-color: {INK};
    font-size: 12px;
}}
QTableView::item, QTreeView::item, QListView::item {{
    padding: 3px 6px;
}}
QHeaderView::section {{
    background-color: #F1EEE7;
    color: {INK_SOFT};
    border: none;
    border-bottom: 1px solid {BORDER};
    border-right: 1px solid {BORDER_SOFT};
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QTableCornerButton::section {{
    background-color: #F1EEE7;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #CFC9BC;
    border-radius: 4px;
    min-height: 26px;
}}
QScrollBar::handle:vertical:hover {{
    background: #B9B2A3;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #CFC9BC;
    border-radius: 4px;
    min-width: 26px;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
    border: none;
    width: 0px;
    height: 0px;
}}
QSplitter::handle {{
    background-color: {BORDER};
}}
QSplitter::handle:hover {{
    background-color: {INDIGO};
}}
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 4px;
    background-color: {WHITE};
    top: -1px;
}}
QTabBar::tab {{
    background: #F1EEE7;
    color: {INK_SOFT};
    border: 1px solid {BORDER};
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 6px 14px;
    margin-right: 2px;
    font-size: 12px;
}}
QTabBar::tab:selected {{
    background: {WHITE};
    color: {INDIGO_DARK};
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {INDIGO_DARK};
}}
QTabBar::close-button {{
    subcontrol-position: right;
    image: url({(Path(__file__).resolve().parent.parent.parent / "assets" / "icons" / "close.svg").as_posix()});
    width: 12px;
    height: 12px;
}}
QTabBar::close-button:hover {{
    background-color: {RED_SOFT};
    border-radius: 2px;
}}
QCheckBox, QRadioButton {{
    spacing: 7px;
    font-size: 12px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid #B9B2A3;
    border-radius: 3px;
    background: {WHITE};
}}
QCheckBox::indicator:checked {{
    background-color: {INDIGO};
    border-color: {INDIGO};
}}
QMenu {{
    background-color: {WHITE};
    border: 1px solid {BORDER};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px 6px 14px;
    border-radius: 4px;
    font-size: 12px;
}}
QMenu::item:selected {{
    background-color: {INDIGO_SOFT};
    color: {INDIGO_DARK};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER_SOFT};
    margin: 4px 8px;
}}
QMenuBar {{
    border-bottom: 1px solid {BORDER};
}}
QMenuBar::item {{
    padding: 5px 11px;
    background: transparent;
    color: {INK_SOFT};
}}
QMenuBar::item:selected {{
    background-color: {INDIGO_SOFT};
}}
QStatusBar {{
    background-color: {WHITE};
    border-top: 1px solid {BORDER};
    color: {MUTED};
    font-size: 11px;
}}
QStatusBar::item {{
    border: none;
}}
QToolTip {{
    background-color: {INK};
    color: white;
    border: none;
    padding: 4px 7px;
    font-size: 11px;
}}
QProgressBar {{
    background-color: #EDE9E0;
    border: none;
    border-radius: 3px;
    height: 6px;
    text-align: center;
    font-size: 9px;
    color: {INK_SOFT};
}}
QProgressBar::chunk {{
    background-color: {INDIGO};
    border-radius: 3px;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QListWidget {{
    background-color: {WHITE};
    border: 1px solid {BORDER};
    border-radius: 4px;
}}
QListWidget::item {{
    padding: 7px 8px;
    border-bottom: 1px solid {BORDER_SOFT};
}}
QListWidget::item:selected {{
    background-color: {INDIGO_SOFT};
    color: {INK};
}}
QSlider::groove:horizontal {{
    height: 3px;
    background: #E4DFD4;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {INDIGO};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {INDIGO};
    width: 11px;
    height: 11px;
    margin: -4px 0;
    border-radius: 6px;
}}
"""


# ------------------------------------------------------------------ iconography
def _pen(color: str, width: float = 1.5) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def make_icon(name: str, color: str = MUTED, size: int = 20) -> QIcon:
    """Thin, geometric glyphs for the NEXUS toolbar and schema tree."""

    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(_pen(color, 1.5))

    if name == "workspace":
        painter.drawRoundedRect(QRectF(3, 3, 7.5, 7.5), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(13.5, 3, 7.5, 7.5), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(3, 13.5, 7.5, 7.5), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(13.5, 13.5, 7.5, 7.5), 1.2, 1.2)
    elif name == "query":
        painter.drawRoundedRect(QRectF(2.5, 4, 19, 16), 2, 2)
        painter.drawLine(6, 9, 9, 12)
        painter.drawLine(9, 12, 6, 15)
        painter.drawLine(12, 15, 18, 15)
    elif name == "schema":
        painter.drawRoundedRect(QRectF(3, 3, 6.5, 6.5), 1, 1)
        painter.drawRoundedRect(QRectF(14.5, 3, 6.5, 6.5), 1, 1)
        painter.drawRoundedRect(QRectF(8.75, 14.5, 6.5, 6.5), 1, 1)
        painter.drawLine(6.25, 9.5, 6.25, 12)
        painter.drawLine(6.25, 12, 12, 12)
        painter.drawLine(12, 12, 12, 14.5)
        painter.drawLine(17.75, 9.5, 17.75, 12)
    elif name == "results":
        painter.drawRect(QRectF(3, 4, 18, 16))
        painter.drawLine(3, 9, 21, 9)
        painter.drawLine(3, 14.5, 21, 14.5)
        painter.drawLine(10, 4, 10, 20)
    elif name == "analytics":
        painter.drawLine(4, 20, 20, 20)
        painter.drawLine(4, 20, 4, 4)
        painter.drawRect(QRectF(7, 13, 3, 5))
        painter.drawRect(QRectF(12, 9, 3, 9))
        painter.drawRect(QRectF(17, 5.5, 3, 12.5))
    elif name == "history":
        painter.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        painter.drawLine(12, 7.5, 12, 12)
        painter.drawLine(12, 12, 15.5, 14)
    elif name == "compare":
        painter.drawRect(QRectF(3, 4, 7, 16))
        painter.drawRect(QRectF(14, 4, 7, 16))
        painter.drawLine(11, 7, 13, 7)
        painter.drawLine(11, 12, 13, 12)
        painter.drawLine(11, 17, 13, 17)
    elif name == "settings":
        for offset in (7, 12, 17):
            painter.drawLine(3.5, offset, 20.5, offset)
            painter.drawEllipse(QRectF(offset - 5.2, offset - 2, 4, 4))
    elif name == "database":
        painter.drawEllipse(QRectF(4, 3.5, 16, 5))
        painter.drawLine(4, 6, 4, 18)
        painter.drawLine(20, 6, 20, 18)
        path = QPainterPath()
        path.moveTo(4, 18)
        path.arcTo(QRectF(4, 15.5, 16, 5), 180, 180)
        painter.drawPath(path)
        painter.drawLine(4, 12, 20, 12)
    elif name == "table":
        painter.drawRect(QRectF(3.5, 4, 17, 16))
        painter.drawLine(3.5, 9, 20.5, 9)
        painter.drawLine(9, 4, 9, 20)
    elif name == "column":
        painter.drawLine(6, 5, 6, 19)
        painter.drawLine(12, 5, 12, 19)
        painter.drawLine(18, 5, 18, 19)
    elif name == "key":
        painter.drawEllipse(QRectF(4, 8, 8, 8))
        painter.drawLine(12, 12, 20, 12)
        painter.drawLine(17, 12, 17, 16)
    elif name == "index":
        painter.drawLine(4, 6, 20, 6)
        painter.drawLine(4, 12, 16, 12)
        painter.drawLine(4, 18, 12, 18)
    elif name == "play":
        path = QPainterPath()
        path.moveTo(7, 4)
        path.lineTo(19, 12)
        path.lineTo(7, 20)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "stop":
        painter.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
    elif name == "format":
        painter.drawLine(4, 7, 20, 7)
        painter.drawLine(7, 12, 17, 12)
        painter.drawLine(4, 17, 20, 17)
    elif name == "save":
        painter.drawRoundedRect(QRectF(4, 4, 16, 16), 1.5, 1.5)
        painter.drawRect(QRectF(8, 4, 8, 6))
        painter.drawRect(QRectF(7, 13, 10, 7))
    elif name == "export":
        painter.drawLine(12, 3.5, 12, 14)
        painter.drawLine(8, 10, 12, 14)
        painter.drawLine(16, 10, 12, 14)
        painter.drawLine(4, 17, 20, 17)
        painter.drawLine(4, 17, 4, 20)
        painter.drawLine(20, 17, 20, 20)
    elif name == "refresh":
        path = QPainterPath()
        path.arcMoveTo(QRectF(4, 4, 16, 16), 45)
        path.arcTo(QRectF(4, 4, 16, 16), 45, 280)
        painter.drawPath(path)
        painter.drawLine(15.5, 2.5, 19.5, 6)
        painter.drawLine(19.5, 6, 15, 7)
    elif name == "search":
        painter.drawEllipse(QRectF(4, 4, 12, 12))
        painter.drawLine(15, 15, 20.5, 20.5)
    elif name == "plus":
        painter.drawLine(12, 5, 12, 19)
        painter.drawLine(5, 12, 19, 12)
    elif name == "trash":
        painter.drawLine(4, 7, 20, 7)
        painter.drawRoundedRect(QRectF(6.5, 7, 11, 13), 1, 1)
        painter.drawLine(9.5, 4.5, 14.5, 4.5)
    elif name == "chevron":
        painter.drawLine(9, 6, 15, 12)
        painter.drawLine(15, 12, 9, 18)
    else:
        painter.drawEllipse(QRectF(6, 6, 12, 12))
    painter.end()
    return QIcon(pixmap)


def app_logo(size: int = 34) -> QPixmap:
    """NEXUS mark: three linked nodes forming an 'N' lattice."""

    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor(INDIGO))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), size * 0.22, size * 0.22)

    painter.setBrush(QColor("white"))
    radius = size * 0.085
    nodes = [
        (size * 0.30, size * 0.28),
        (size * 0.30, size * 0.72),
        (size * 0.70, size * 0.28),
        (size * 0.70, size * 0.72),
    ]
    painter.setPen(_pen("#FFFFFF", max(1.2, size / 26)))
    points = [QPointF(x, y) for x, y in nodes]
    painter.drawLine(points[0], points[1])
    painter.drawLine(points[0], points[2])
    painter.drawLine(points[1], points[3])
    painter.drawLine(points[2], points[3])
    for x, y in nodes:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(x - radius, y - radius, radius * 2, radius * 2))
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(app_logo(size))
    return icon


#: Explicit keyboard focus ring (the global stylesheet is reused by the tests).
FOCUS_STYLESHEET = f"""
QPushButton:focus, QToolButton:focus, QCheckBox:focus, QRadioButton:focus {{
    border: 1px solid {INDIGO};
    border-radius: 5px;
}}
QTableView:focus, QTableWidget:focus, QTreeView:focus, QListView:focus, QListWidget:focus {{
    border: 1px solid {INDIGO};
}}
QTabBar:focus {{
    border-bottom: 2px solid {INDIGO};
}}
"""
