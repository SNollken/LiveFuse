"""LiveFuse dark theme tokens and QSS."""

TOKENS = {
    "bg": "#1d1c1c",
    "surface": "#212121",
    "raised": "#2a2a2a",
    "border": "#474747",
    "border_subtle": "#303030",
    "primary": "#d43555",
    "primary_dark": "#ab2943",
    "primary_light": "#ed5d74",
    "text": "#ffffff",
    "text_muted": "#e4e4e4",
    "text_dim": "#919191",
    "success": "#43b581",
    "warn": "#f0b232",
    "danger": "#ed5d74",
    "info": "#5aa9e6",
    "muted": "#919191",
    "radius": "10px",
    "radius_lg": "18px",
    "radius_sm": "6px",
}

STATE_COLORS = {
    "ok": TOKENS["success"],
    "success": TOKENS["success"],
    "active": TOKENS["success"],
    "on": TOKENS["success"],
    "warn": TOKENS["warn"],
    "warning": TOKENS["warn"],
    "simulated": TOKENS["warn"],
    "pending": TOKENS["warn"],
    "error": TOKENS["danger"],
    "danger": TOKENS["danger"],
    "off": TOKENS["danger"],
    "failed": TOKENS["danger"],
    "uncertain": "#ff8c42",
    "info": TOKENS["info"],
    "neutral": TOKENS["muted"],
    "muted": TOKENS["muted"],
    "unknown": TOKENS["muted"],
}

APP_NAME = "LiveFuse"


def build_qss(t: dict[str, str] | None = None) -> str:
    t = {**TOKENS, **(t or {})}
    return f"""
    QWidget {{
        background: {t["bg"]};
        color: {t["text"]};
        font-family: 'Exo 2', 'Outfit', 'Segoe UI', sans-serif;
        font-size: 13px;
    }}
    QMainWindow, #AppShell {{
        background: {t["bg"]};
    }}
    #Rail {{
        background: {t["surface"]};
        border-right: 1px solid {t["border_subtle"]};
    }}
    #Submenu {{
        background: {t["surface"]};
        border-right: 1px solid {t["border_subtle"]};
    }}
    #Content {{
        background: {t["bg"]};
    }}
    #TopBar {{
        background: {t["surface"]};
        border-bottom: 1px solid {t["border_subtle"]};
    }}
    #Brand {{
        font-size: 20px;
        font-weight: 700;
        color: {t["text"]};
    }}
    #BrandAccent {{
        color: {t["primary"]};
        font-size: 20px;
        font-weight: 700;
    }}
    QLabel[muted="true"] {{
        color: {t["text_dim"]};
    }}
    QLabel[h1="true"] {{
        font-size: 24px;
        font-weight: 700;
    }}
    QLabel[h2="true"] {{
        font-size: 16px;
        font-weight: 600;
        color: {t["text_muted"]};
    }}
    QFrame#Card, QFrame[card="true"] {{
        background: {t["raised"]};
        border: 1px solid {t["border_subtle"]};
        border-radius: {t["radius_lg"]};
    }}
    QPushButton {{
        background: {t["raised"]};
        border: 1px solid {t["border"]};
        border-radius: 14px;
        padding: 8px 14px;
        color: {t["text"]};
        font-weight: 600;
    }}
    QPushButton:hover {{
        border-color: {t["primary_light"]};
    }}
    QPushButton[variant="primary"] {{
        background: {t["primary"]};
        border-color: {t["primary"]};
        color: {t["text"]};
    }}
    QPushButton[variant="primary"]:hover {{
        background: {t["primary_light"]};
        border-color: {t["primary_light"]};
    }}
    QPushButton[variant="ghost"] {{
        background: transparent;
        border-color: transparent;
        color: {t["text_muted"]};
    }}
    QPushButton[variant="ghost"]:hover {{
        background: {t["raised"]};
        color: {t["text"]};
    }}
    QPushButton[nav="true"] {{
        text-align: left;
        padding: 10px 12px;
        border-radius: 12px;
        background: transparent;
        border: 1px solid transparent;
        color: {t["text_muted"]};
    }}
    QPushButton[nav="true"]:checked, QPushButton[nav="true"]:hover {{
        background: {t["raised"]};
        border-color: {t["border_subtle"]};
        color: {t["text"]};
    }}
    QPushButton[nav="true"]:checked {{
        border-left: 3px solid {t["primary"]};
    }}
    QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit {{
        background: {t["surface"]};
        border: 1px solid {t["border_subtle"]};
        border-radius: {t["radius_sm"]};
        padding: 7px 10px;
        selection-background-color: {t["primary"]};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border-color: {t["primary_light"]};
    }}
    QTableWidget {{
        background: {t["raised"]};
        border: 1px solid {t["border_subtle"]};
        border-radius: {t["radius"]};
        gridline-color: {t["border_subtle"]};
        alternate-background-color: {t["surface"]};
    }}
    QHeaderView::section {{
        background: {t["surface"]};
        color: {t["text_dim"]};
        border: none;
        border-bottom: 1px solid {t["border_subtle"]};
        padding: 8px;
        font-weight: 600;
    }}
    QTableWidget::item {{
        padding: 6px;
    }}
    QTableWidget::item:selected {{
        background: {t["primary_dark"]};
    }}
    QScrollBar:vertical {{
        background: {t["bg"]};
        width: 10px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {t["border"]};
        border-radius: 5px;
        min-height: 20px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    #StatusPill {{
        border-radius: 10px;
        padding: 4px 10px;
        font-weight: 700;
        font-size: 11px;
        letter-spacing: 0.2px;
        background: {t["surface"]};
        border: 1px solid {t["border_subtle"]};
    }}
    QLabel[kind="metric-label"] {{
        color: {t["text_dim"]};
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel[kind="metric-value"] {{
        color: {t["text"]};
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel[kind="metric-value"][state="ok"] {{ color: {t["success"]}; }}
    QLabel[kind="metric-value"][state="warn"] {{ color: {t["warn"]}; }}
    QLabel[kind="metric-value"][state="error"] {{ color: {t["danger"]}; }}
    QLabel[kind="metric-value"][state="info"] {{ color: {t["info"]}; }}
    QLabel[kind="metric-value"][state="muted"] {{ color: {t["text_dim"]}; }}
    QFrame#MetricTile {{
        background: {t["surface"]};
        border: 1px solid {t["border_subtle"]};
        border-radius: {t["radius"]};
    }}
    QListWidget, QListWidget#LogList {{
        background: {t["raised"]};
        border: 1px solid {t["border_subtle"]};
        border-radius: {t["radius"]};
        padding: 4px;
        outline: 0;
    }}
    QListWidget::item, QListWidget#LogList::item {{
        padding: 6px 8px;
        border-radius: 6px;
        margin: 1px 0;
        color: {t["text_muted"]};
    }}
    QListWidget::item:selected, QListWidget#LogList::item:selected {{
        background: {t["primary_dark"]};
        color: {t["text"]};
    }}
    """
