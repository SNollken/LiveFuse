"""Main PyQt6 window/shell for LiveFuse."""

from __future__ import annotations

from typing import Any

import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .pages import ConfigPage, ConnectionPage, LogsPage, RulesPage
from .theme import APP_NAME, build_qss
from .widgets import make_nav_button


class MainWindow(QMainWindow):
    def __init__(self, controller: Any = None, app_name: str = APP_NAME):
        super().__init__()
        self.controller = controller
        self.app_name = app_name
        self.setObjectName("MainWindow")
        self.setWindowTitle(app_name)
        candidates = [
            Path(__file__).resolve().parents[2] / "assets" / "livefuse.ico",
            Path(getattr(sys, "_MEIPASS", "")) / "assets" / "livefuse.ico",
            Path(sys.executable).resolve().parent / "assets" / "livefuse.ico",
        ]
        for icon_path in candidates:
            if icon_path.exists():
                self.setWindowIcon(QIcon(str(icon_path)))
                break
        self.resize(1320, 780)
        self.setMinimumSize(1040, 640)
        self.setStyleSheet(build_qss())

        shell = QWidget()
        shell.setObjectName("AppShell")
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        self.setCentralWidget(shell)

        self.rail = QFrame()
        self.rail.setObjectName("Rail")
        self.rail.setFixedWidth(84)
        rail_l = QVBoxLayout(self.rail)
        rail_l.setContentsMargins(12, 16, 12, 16)
        rail_l.setSpacing(10)
        logo = QLabel("SC")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            "font-size:20px;font-weight:800;color:#fff;background:#d43555;border-radius:16px;min-width:44px;min-height:44px;"
        )
        rail_l.addWidget(logo)
        rail_l.addSpacing(8)
        for txt in ("LIVE", "RULES", "LOG", "CFG"):
            b = QPushButton(txt)
            b.setProperty("variant", "ghost")
            b.setEnabled(False)
            b.setStyleSheet("padding:8px 4px;font-size:10px;color:#919191;")
            rail_l.addWidget(b)
        rail_l.addStretch(1)
        shell_layout.addWidget(self.rail)

        self.submenu = QFrame()
        self.submenu.setObjectName("Submenu")
        self.submenu.setFixedWidth(230)
        sub_l = QVBoxLayout(self.submenu)
        sub_l.setContentsMargins(14, 18, 14, 18)
        sub_l.setSpacing(8)
        brand_row = QHBoxLayout()
        brand = QLabel(self.app_name[:5])
        brand.setObjectName("Brand")
        brand2 = QLabel(self.app_name[5:] or "Craft")
        brand2.setObjectName("BrandAccent")
        brand_row.addWidget(brand)
        brand_row.addWidget(brand2)
        brand_row.addStretch(1)
        sub_l.addLayout(brand_row)
        hint = QLabel("TikTok Live -> Minecraft bridge")
        hint.setProperty("muted", True)
        sub_l.addWidget(hint)
        sub_l.addSpacing(12)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        nav_items = [
            ("connection", "Conexão & Sessão"),
            ("actions", "Ações & Eventos"),
            ("log", "Log ao vivo"),
            ("config", "Configurações"),
        ]
        for key, label in nav_items:
            btn = make_nav_button(label, key)
            self.nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            sub_l.addWidget(btn)
        sub_l.addStretch(1)
        version = QLabel("MVP desktop • LiveFuse")
        version.setProperty("muted", True)
        sub_l.addWidget(version)
        shell_layout.addWidget(self.submenu)

        content = QFrame()
        content.setObjectName("Content")
        content_l = QVBoxLayout(content)
        content_l.setContentsMargins(0, 0, 0, 0)
        content_l.setSpacing(0)

        self.topbar = QFrame()
        self.topbar.setObjectName("TopBar")
        top_l = QHBoxLayout(self.topbar)
        top_l.setContentsMargins(24, 18, 24, 18)
        title_box = QVBoxLayout()
        self.page_title = QLabel("")
        self.page_title.setProperty("h1", True)
        self.page_subtitle = QLabel("")
        self.page_subtitle.setProperty("muted", True)
        title_box.addWidget(self.page_title)
        title_box.addWidget(self.page_subtitle)
        top_l.addLayout(title_box)
        top_l.addStretch(1)
        self.status_label = QLabel("pronto")
        self.status_label.setProperty("muted", True)
        top_l.addWidget(self.status_label)
        content_l.addWidget(self.topbar)

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self._add_page("connection", ConnectionPage(controller))
        self._add_page("actions", RulesPage(controller))
        self._add_page("log", LogsPage(controller))
        self._add_page("config", ConfigPage(controller))
        content_l.addWidget(self.stack, 1)
        shell_layout.addWidget(content, 1)

        for key, btn in self.nav_buttons.items():
            btn.clicked.connect(lambda checked, k=key: checked and self.navigate(k))
        self.nav_buttons["connection"].setChecked(True)
        self.navigate("connection")

    def _add_page(self, key: str, page: QWidget) -> None:
        self.stack.addWidget(page)
        self.pages[key] = page

    def navigate(self, key: str) -> None:
        if key not in self.pages:
            return
        page = self.pages[key]
        idx = list(self.pages.keys()).index(key)
        self.stack.setCurrentIndex(idx)
        self.page_title.setText(getattr(page, "title", key))
        self.page_subtitle.setText(getattr(page, "subtitle", ""))
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()
        self.status_label.setText(f"página: {key}")

    def current_page_key(self) -> str:
        idx = self.stack.currentIndex()
        keys = list(self.pages.keys())
        return keys[idx] if 0 <= idx < len(keys) else ""
