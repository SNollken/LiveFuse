import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from bridge.desktop import StubController
from bridge.ui.app import MainWindow
from bridge.ui.theme import APP_NAME, TOKENS, build_qss


class UISmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test_ui_smoke"])

    def setUp(self):
        self.controller = StubController()
        self.win = MainWindow(controller=self.controller, app_name=APP_NAME)

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def test_theme_tokens_and_qss(self):
        self.assertEqual(TOKENS["bg"], "#1d1c1c")
        self.assertEqual(TOKENS["primary"], "#d43555")
        qss = build_qss()
        self.assertIn("#1d1c1c", qss)
        self.assertIn("#d43555", qss)
        self.assertIn("QPushButton", qss)

    def test_main_window_shell_and_pages(self):
        self.assertEqual(self.win.windowTitle(), APP_NAME)
        self.assertEqual(set(self.win.pages.keys()), {"connection", "actions", "log", "config"})
        for key in ("connection", "actions", "log", "config"):
            self.assertIn(key, self.win.nav_buttons)

    def test_navigation_refreshes_pages(self):
        self.win.navigate("actions")
        self.app.processEvents()
        self.assertEqual(self.win.current_page_key(), "actions")
        self.assertIn("Ações", self.win.page_title.text())

        self.win.navigate("log")
        self.app.processEvents()
        self.assertEqual(self.win.current_page_key(), "log")
        self.assertIn("Log", self.win.page_title.text())

        self.win.navigate("config")
        self.app.processEvents()
        self.assertEqual(self.win.current_page_key(), "config")

    def test_connection_controls_use_controller(self):
        self.win.navigate("connection")
        self.app.processEvents()
        page = self.win.pages["connection"]
        page._simulate()
        page._set_active(True)
        self.app.processEvents()
        status = self.controller.get_status()
        self.assertTrue(status["active"])
        logs = self.controller.get_logs()
        self.assertTrue(any("simulate" in str(l.get("message", "")).lower() or "simula" in str(l.get("message", "")).lower() for l in logs))

    def test_actions_upsert_and_disable(self):
        self.win.navigate("actions")
        self.app.processEvents()
        page = self.win.pages["actions"]
        page.rule_id.setText("smoke_rule")
        page.action_ref.setCurrentText("say")
        page.min_count.setValue(2)
        page._save_rule()
        self.app.processEvents()
        rules = self.controller.list_rules()
        self.assertTrue(any(r["id"] == "smoke_rule" for r in rules))
        page._load_selected_by_id("smoke_rule")
        page._disable_selected()
        self.app.processEvents()
        rules = {r["id"]: r for r in self.controller.list_rules()}
        self.assertFalse(rules["smoke_rule"]["enabled"])


if __name__ == "__main__":
    unittest.main()
