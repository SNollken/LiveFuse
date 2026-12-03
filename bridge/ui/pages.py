"""Page widgets for LiveFuse."""

from __future__ import annotations

import json
import os
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from bridge.actions import CATALOG, LiveEvent, Rule, render_action
from bridge.presets import list_presets
from bridge.ui.widgets import Card, PresetCard, StatusPill, hline


class PageBase(QWidget):
    title = "Page"
    subtitle = ""

    def __init__(self, controller: Any, parent: QWidget | None = None):
        super().__init__(parent)
        self.controller = controller
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(24, 20, 24, 20)
        self.root.setSpacing(14)
        self.header = QLabel(self.title)
        self.header.setObjectName("PageTitle")
        self.header.setProperty("h1", True)
        self.sub = QLabel(self.subtitle)
        self.sub.setProperty("muted", True)
        self.root.addWidget(self.header)
        self.root.addWidget(self.sub)

    def refresh(self) -> None:  # pragma: no cover - simple hook
        return


class ConnectionPage(PageBase):
    title = "Conexão"
    subtitle = "TikFinity WS local + RCON seguro por túnel/loopback. LiveFuse não expõe RCON."

    def __init__(self, controller: Any, parent: QWidget | None = None):
        super().__init__(controller, parent)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.ws_pill = StatusPill("WS: desconectado", False)
        self.rcon_pill = StatusPill("RCON: desconhecido", None)
        self.session_pill = StatusPill("Sessão: pausada", False)
        self.armed_pill = StatusPill("Armado: ?", None)
        top.addWidget(self.ws_pill)
        top.addWidget(self.rcon_pill)
        top.addWidget(self.session_pill)
        top.addWidget(self.armed_pill)
        top.addStretch(1)
        self.btn_refresh = QPushButton("Atualizar")
        self.btn_refresh.setProperty("variant", "ghost")
        self.btn_refresh.clicked.connect(self.refresh)
        top.addWidget(self.btn_refresh)
        self.root.addLayout(top)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)

        conn = Card("Configuração de Conexão", "Ajuste os endpoints locais. Senha RCON só por env, nunca salva.")
        form = QFormLayout()
        form.setSpacing(8)
        self.ws_url = QLineEdit()
        self.rcon_host = QLineEdit()
        self.rcon_port = QSpinBox()
        self.rcon_port.setRange(1, 65535)
        self.rcon_env = QLineEdit()
        self.rcon_env.setReadOnly(True)
        self.dry_run = QCheckBox("Simulação (dry-run) — não envia comando real")
        self.log_all = QCheckBox("Logar todos eventos WS (--log-all)")
        self.arm_on_start = QCheckBox("Armar sessão ao iniciar")
        form.addRow("WS URL", self.ws_url)
        form.addRow("RCON host", self.rcon_host)
        form.addRow("RCON porta", self.rcon_port)
        form.addRow("Env senha RCON", self.rcon_env)
        form.addRow("", self.dry_run)
        form.addRow("", self.log_all)
        form.addRow("", self.arm_on_start)
        conn.v.addLayout(form)
        btns = QHBoxLayout()
        self.btn_save = QPushButton("Salvar conexão")
        self.btn_save.clicked.connect(self._save)
        self.btn_test_ws = QPushButton("Testar WS")
        self.btn_test_ws.setProperty("variant", "ghost")
        self.btn_test_ws.clicked.connect(self._test_ws)
        self.btn_test_rcon = QPushButton("Testar RCON")
        self.btn_test_rcon.setProperty("variant", "ghost")
        self.btn_test_rcon.clicked.connect(self._test_rcon)
        btns.addWidget(self.btn_save)
        btns.addWidget(self.btn_test_ws)
        btns.addWidget(self.btn_test_rcon)
        btns.addStretch(1)
        conn.v.addLayout(btns)
        grid.addWidget(conn, 0, 0)

        onboarding = Card("Onboarding / Checklist", "Confirme ambiente antes de live.")
        self.check_labels: dict[str, QLabel] = {}
        for key, text in [
            ("ws", "TikFinity WS local (porta 21213)"),
            ("rcon_tunnel", "RCON em túnel/loopback (127.0.0.1/::1/localhost)"),
            ("rcon_env", "RCON_PASSWORD presente no ambiente"),
            ("dry_run", "Dry-run ativo para teste seguro"),
        ]:
            lbl = QLabel(f"[ ] {text}")
            lbl.setWordWrap(True)
            self.check_labels[key] = lbl
            onboarding.v.addWidget(lbl)
        onboarding.v.addWidget(hline())
        self.onboarding_hint = QLabel("")
        self.onboarding_hint.setProperty("muted", True)
        self.onboarding_hint.setWordWrap(True)
        onboarding.v.addWidget(self.onboarding_hint)
        grid.addWidget(onboarding, 1, 0)

        session = Card("Sessão ao vivo", "Ativar, pausar, armar e simular evento sem abrir socket RCON.")
        self.session_state = QLabel("Estado: -")
        self.session_state.setWordWrap(True)
        self.session_metrics = QLabel("Métricas: -")
        self.session_metrics.setProperty("muted", True)
        self.session_metrics.setWordWrap(True)
        session.v.addWidget(self.session_state)
        session.v.addWidget(self.session_metrics)
        session.v.addWidget(hline())
        sbtns = QHBoxLayout()
        self.btn_activate = QPushButton("Ativar")
        self.btn_activate.clicked.connect(lambda: self._set_active(True))
        self.btn_pause = QPushButton("Pausar")
        self.btn_pause.setProperty("variant", "ghost")
        self.btn_pause.clicked.connect(lambda: self._set_active(False))
        self.btn_arm = QPushButton("Armar")
        self.btn_arm.setProperty("variant", "ghost")
        self.btn_arm.clicked.connect(lambda: self._arm(True))
        self.btn_disarm = QPushButton("Desarmar")
        self.btn_disarm.setProperty("variant", "ghost")
        self.btn_disarm.clicked.connect(lambda: self._arm(False))
        sbtns.addWidget(self.btn_activate)
        sbtns.addWidget(self.btn_pause)
        sbtns.addWidget(self.btn_arm)
        sbtns.addWidget(self.btn_disarm)
        sbtns.addStretch(1)
        session.v.addLayout(sbtns)
        session.v.addWidget(hline())
        sim = QFormLayout()
        self.sim_event = QComboBox()
        self.sim_event.addItems(["follow", "share", "like", "gift", "chat", "subscribe", "roomUser"])
        self.sim_user = QLineEdit("LiveUser")
        self.sim_gift = QLineEdit("Rose")
        self.sim_count = QSpinBox()
        self.sim_count.setRange(0, 99999)
        self.sim_count.setValue(1)
        self.sim_comment = QLineEdit("!boa")
        sim.addRow("Evento", self.sim_event)
        sim.addRow("Usuário", self.sim_user)
        sim.addRow("Gift", self.sim_gift)
        sim.addRow("Count/likes", self.sim_count)
        sim.addRow("Comentário", self.sim_comment)
        session.v.addLayout(sim)
        self.btn_sim = QPushButton("Simular evento")
        self.btn_sim.clicked.connect(self._simulate)
        session.v.addWidget(self.btn_sim, alignment=Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(session, 0, 1, 2, 1)

        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        self.root.addLayout(grid, 1)
        self.refresh()

    def refresh(self) -> None:
        cfg = self.controller.get_config()
        st = self.controller.get_status()
        self.ws_url.setText(str(cfg.get("ws_url", "")))
        self.rcon_host.setText(str(cfg.get("rcon_host", "")))
        self.rcon_port.setValue(int(cfg.get("rcon_port", 25575)))
        self.rcon_env.setText(str(cfg.get("rcon_password_env", "RCON_PASSWORD")))
        self.dry_run.setChecked(bool(cfg.get("dry_run", True)))
        self.log_all.setChecked(bool(cfg.get("log_all", False)))
        self.arm_on_start.setChecked(bool(cfg.get("arm_on_start", False)))

        ws = bool(st.get("ws_connected"))
        rcon = st.get("rcon_connected")
        active = bool(st.get("active"))
        armed = bool(st.get("armed", True))
        dry_run = bool(cfg.get("dry_run", True))

        self.ws_pill.set_state("WS: conectado" if ws else "WS: desconectado", ws)
        if rcon is True:
            self.rcon_pill.set_state("RCON: ok", True)
        elif rcon is False:
            self.rcon_pill.set_state("RCON: indisponível", False)
        else:
            self.rcon_pill.set_state("RCON: simulado/nd" if dry_run else "RCON: desconhecido", None)
        self.session_pill.set_state("Sessão: ativa" if active else "Sessão: pausada", active)
        self.armed_pill.set_state("Armado" if armed else "Desarmado", armed)

        self.session_state.setText(
            f"Estado: {'ativa' if active else 'pausada'} | {'armado' if armed else 'desarmado'} | dry_run={dry_run} | WS={'ok' if ws else 'off'} | RCON={'ok' if rcon is True else ('simulado/nd' if rcon is None else 'off')}"
        )
        metrics = st.get("metrics") or {}
        keys = ["processed", "fired", "sent", "simulated", "failed", "uncertain", "dropped", "ignored", "queue_size"]
        self.session_metrics.setText("Métricas: " + ", ".join(f"{k}={metrics.get(k, 0)}" for k in keys))
        self._refresh_onboarding(cfg, st)

    def _refresh_onboarding(self, cfg: dict[str, Any], st: dict[str, Any]) -> None:
        ws_url = str(cfg.get("ws_url", ""))
        host = str(cfg.get("rcon_host", ""))
        env_name = str(cfg.get("rcon_password_env", "RCON_PASSWORD"))
        env_present = bool(os.environ.get(env_name))
        dry_run = bool(cfg.get("dry_run", True))
        ws_ok = "21213" in ws_url and ("127.0.0.1" in ws_url or "localhost" in ws_url or "::1" in ws_url)
        rcon_ok = host in {"127.0.0.1", "localhost", "::1"}
        checks = {
            "ws": (ws_ok, "TikFinity WS local (porta 21213)"),
            "rcon_tunnel": (rcon_ok, "RCON em túnel/loopback (127.0.0.1/::1/localhost)"),
            "rcon_env": (env_present, f"{env_name} presente no ambiente"),
            "dry_run": (dry_run, "Dry-run ativo para teste seguro"),
        }
        missing = []
        for key, (ok, text) in checks.items():
            mark = "[x]" if ok else "[ ]"
            color = "#43b581" if ok else "#f0b232"
            lbl = self.check_labels[key]
            lbl.setText(f"{mark} {text}")
            lbl.setStyleSheet(f"color: {color};")
            if not ok:
                missing.append(text)
        if missing:
            self.onboarding_hint.setText("Pendente: " + "; ".join(missing))
        else:
            self.onboarding_hint.setText("Pronto para simular. Para envio real, mantenha túnel/loopback e desative dry-run com cuidado.")

    def _save(self) -> None:
        patch = {
            "ws_url": self.ws_url.text().strip(),
            "rcon_host": self.rcon_host.text().strip(),
            "rcon_port": int(self.rcon_port.value()),
            "dry_run": self.dry_run.isChecked(),
            "log_all": self.log_all.isChecked(),
            "arm_on_start": self.arm_on_start.isChecked(),
        }
        try:
            self.controller.update_connection(patch)
        except Exception as e:
            QMessageBox.warning(self, "Conexão", str(e))
        self.refresh()

    def _test_ws(self) -> None:
        fn = getattr(self.controller, "test_ws", None)
        if not fn:
            QMessageBox.information(self, "WS", "Teste WS indisponível neste controller.")
            return
        ok, msg = fn()
        QMessageBox.information(self, "Teste WS", msg)

    def _test_rcon(self) -> None:
        fn = getattr(self.controller, "test_rcon", None)
        if not fn:
            QMessageBox.information(self, "RCON", "Teste RCON indisponível neste controller.")
            return
        ok, msg = fn()
        QMessageBox.information(self, "Teste RCON", msg)

    def _set_active(self, active: bool) -> None:
        self.controller.set_active(active)
        self.refresh()

    def _arm(self, armed: bool) -> None:
        fn = getattr(self.controller, "set_armed", None)
        if fn:
            fn(armed)
        self.refresh()

    def _simulate(self) -> None:
        ev = self.sim_event.currentText()
        data = {
            "uniqueId": self.sim_user.text().strip() or "anonimo",
            "nickname": self.sim_user.text().strip() or "anonimo",
            "giftName": self.sim_gift.text().strip() or "Rose",
            "repeatCount": int(self.sim_count.value()),
            "giftId": 5655,
            "likeCount": int(self.sim_count.value()),
            "comment": self.sim_comment.text().strip(),
        }
        payload = {"event": ev, "data": data, "raw": {"simulated": True}}
        self.controller.simulate_event(payload)
        self.refresh()


class RulesPage(PageBase):
    title = "Ações & Eventos"
    subtitle = "Presets seguros, regras por evento e simulação. Sem comando livre."

    def __init__(self, controller: Any, parent: QWidget | None = None):
        super().__init__(controller, parent)

        self.tabs = QTabWidget()
        self.root.addWidget(self.tabs, 1)

        rules_tab = QWidget()
        rl = QVBoxLayout(rules_tab)
        rl.setContentsMargins(0, 8, 0, 0)
        rl.setSpacing(10)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar regra por id, evento, ação...")
        self.search.textChanged.connect(self._render_rules)
        self.filter_event = QComboBox()
        self.filter_event.addItems(["Todos", "follow", "share", "like", "gift", "chat", "subscribe", "roomUser"])
        self.filter_event.currentTextChanged.connect(self._render_rules)
        self.btn_new = QPushButton("+ Nova Regra")
        self.btn_new.clicked.connect(self._new_rule)
        self.btn_del = QPushButton("Desativar")
        self.btn_del.setProperty("variant", "ghost")
        self.btn_del.clicked.connect(self._disable_selected)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.filter_event)
        toolbar.addWidget(self.btn_new)
        toolbar.addWidget(self.btn_del)
        rl.addLayout(toolbar)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["ID", "Evento", "Ação", "Filtro/Cooldown", "Habilitada", "Resumo"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._load_selected)
        rl.addWidget(self.table, 1)

        editor = Card("Editor de regra", "Somente catálogo fechado de ações. Placeholders permitidos: {user},{gift},{count}.")
        form = QFormLayout()
        self.rule_id = QLineEdit()
        self.rule_enabled = QCheckBox("Regra habilitada")
        self.rule_enabled.setChecked(True)
        self.event = QComboBox()
        self.event.addItems(["gift", "follow", "share", "like", "chat", "subscribe", "roomUser"])
        self.action_ref = QComboBox()
        self.action_ref.addItems(sorted(CATALOG.keys()))
        self.min_count = QSpinBox(); self.min_count.setRange(0, 999999)
        self.like_threshold = QSpinBox(); self.like_threshold.setRange(0, 999999); self.like_threshold.setValue(20)
        self.chat_exact = QLineEdit(); self.chat_exact.setPlaceholderText("ex.: !boa")
        self.cooldown = QSpinBox(); self.cooldown.setRange(0, 86400)
        self.user_id = QLineEdit(); self.user_id.setPlaceholderText("opcional")
        form.addRow("ID", self.rule_id)
        form.addRow("", self.rule_enabled)
        form.addRow("Evento", self.event)
        form.addRow("Ação segura", self.action_ref)
        form.addRow("Min count (gift)", self.min_count)
        form.addRow("Like threshold", self.like_threshold)
        form.addRow("Chat exact", self.chat_exact)
        form.addRow("Cooldown (s)", self.cooldown)
        form.addRow("User ID", self.user_id)
        editor.v.addLayout(form)
        self.preview_label = QLabel("Preview: -")
        self.preview_label.setProperty("muted", True)
        self.preview_label.setWordWrap(True)
        editor.v.addWidget(self.preview_label)
        ebtns = QHBoxLayout()
        self.btn_save = QPushButton("Salvar regra")
        self.btn_save.clicked.connect(self._save_rule)
        self.btn_sim = QPushButton("Simular regra")
        self.btn_sim.setProperty("variant", "ghost")
        self.btn_sim.clicked.connect(self._simulate_selected)
        ebtns.addWidget(self.btn_save)
        ebtns.addWidget(self.btn_sim)
        ebtns.addStretch(1)
        editor.v.addLayout(ebtns)
        rl.addWidget(editor)

        self.tabs.addTab(rules_tab, "Eventos & Regras")

        presets_tab = QWidget()
        pl = QVBoxLayout(presets_tab)
        pl.setContentsMargins(0, 8, 0, 0)
        pl.setSpacing(10)
        info = QLabel("Presets seguros. Clique para adicionar como regra editável; nada é enviado ao RCON.")
        info.setProperty("muted", True)
        info.setWordWrap(True)
        pl.addWidget(info)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        self.presets_grid = QGridLayout(content)
        self.presets_grid.setSpacing(12)
        self._render_presets()
        scroll.setWidget(content)
        pl.addWidget(scroll, 1)
        self.tabs.addTab(presets_tab, "Presets")

        cat_tab = QWidget()
        cl = QVBoxLayout(cat_tab)
        cl.setContentsMargins(0, 8, 0, 0)
        cl.setSpacing(10)
        self.cat_table = QTableWidget(0, 3)
        self.cat_table.setHorizontalHeaderLabels(["Ref", "Template", "Segurança"])
        self.cat_table.horizontalHeader().setStretchLastSection(True)
        self.cat_table.verticalHeader().setVisible(False)
        self.cat_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._render_catalog()
        cl.addWidget(self.cat_table, 1)
        self.tabs.addTab(cat_tab, "Catálogo de ações")

        self.event.currentTextChanged.connect(self._update_preview)
        self.action_ref.currentTextChanged.connect(self._update_preview)
        self.min_count.valueChanged.connect(self._update_preview)
        self.like_threshold.valueChanged.connect(self._update_preview)
        self.chat_exact.textChanged.connect(self._update_preview)
        self._update_preview()
        self.refresh()

    def _render_catalog(self) -> None:
        rows = sorted(CATALOG.items())
        self.cat_table.setRowCount(len(rows))
        for i, (ref, action) in enumerate(rows):
            self.cat_table.setItem(i, 0, QTableWidgetItem(ref))
            self.cat_table.setItem(i, 1, QTableWidgetItem(str(getattr(action, "template", ""))))
            self.cat_table.setItem(i, 2, QTableWidgetItem("allowlist say/function; sem comando livre"))

    def _render_presets(self) -> None:
        while self.presets_grid.count():
            item = self.presets_grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        presets = list_presets()
        cols = 3
        for i, p in enumerate(presets):
            card = PresetCard(p, self._add_preset)
            self.presets_grid.addWidget(card, i // cols, i % cols)
        self.presets_grid.setRowStretch((len(presets) // cols) + 1, 1)
        for c in range(cols):
            self.presets_grid.setColumnStretch(c, 1)

    def refresh(self) -> None:
        self._render_rules()
        self._update_preview()

    def _filtered_rules(self) -> list[dict[str, Any]]:
        rules = self.controller.list_rules()
        q = self.search.text().strip().lower()
        ev = self.filter_event.currentText()
        out = []
        for r in rules:
            if ev != "Todos" and r.get("event") != ev:
                continue
            blob = " ".join([str(r.get("id", "")), str(r.get("event", "")), str(r.get("action_ref", "")), json.dumps(r.get("filter", {}), ensure_ascii=False)]).lower()
            if q and q not in blob:
                continue
            out.append(r)
        return out

    def _render_rules(self) -> None:
        rules = self._filtered_rules()
        self.table.setRowCount(len(rules))
        selected_id = self.rule_id.text().strip()
        selected_row = -1
        for i, r in enumerate(rules):
            filt = r.get("filter") or {}
            filt_txt = ", ".join(f"{k}={v}" for k, v in filt.items() if v not in (None, "", 0, False)) or "-"
            cooldown = r.get("cooldown_s", 0)
            if cooldown:
                filt_txt += f", cooldown={cooldown}s"
            vals = [
                str(r.get("id", "")),
                str(r.get("event", "")),
                str(r.get("action_ref", "")),
                filt_txt,
                "sim" if r.get("enabled", True) else "não",
                self._rule_summary(r),
            ]
            for j, v in enumerate(vals):
                self.table.setItem(i, j, QTableWidgetItem(v))
            if vals[0] == selected_id:
                selected_row = i
        if selected_row >= 0:
            self.table.selectRow(selected_row)

    def _rule_summary(self, r: dict[str, Any]) -> str:
        ev = r.get("event", "?")
        action = r.get("action_ref", "?")
        filt = r.get("filter") or {}
        bits = [f"{ev} -> {action}"]
        if filt.get("min_count"):
            bits.append(f"min_count={filt['min_count']}")
        if filt.get("like_threshold"):
            bits.append(f"like>={filt['like_threshold']}")
        if filt.get("chat_exact"):
            bits.append(f"chat='{filt['chat_exact']}'")
        return ", ".join(bits)

    def _load_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        rid = self.table.item(row, 0).text() if self.table.item(row, 0) else ""
        for r in self.controller.list_rules():
            if str(r.get("id")) == rid:
                self.rule_id.setText(str(r.get("id", "")))
                self.rule_enabled.setChecked(bool(r.get("enabled", True)))
                self.event.setCurrentText(str(r.get("event", "gift")))
                action = str(r.get("action_ref", "say"))
                idx = self.action_ref.findText(action)
                if idx >= 0:
                    self.action_ref.setCurrentIndex(idx)
                filt = r.get("filter") or {}
                self.min_count.setValue(int(filt.get("min_count", 0) or 0))
                self.like_threshold.setValue(int(filt.get("like_threshold", 0) or 0))
                self.chat_exact.setText(str(filt.get("chat_exact", "") or ""))
                self.cooldown.setValue(int(r.get("cooldown_s", 0) or 0))
                self.user_id.setText(str(filt.get("user_id", "") or ""))
                self._update_preview()
                return

    def _new_rule(self) -> None:
        self.rule_id.setText("")
        self.rule_enabled.setChecked(True)
        self.event.setCurrentText("gift")
        self.action_ref.setCurrentText("say")
        self.min_count.setValue(1)
        self.like_threshold.setValue(0)
        self.chat_exact.setText("")
        self.cooldown.setValue(0)
        self.user_id.setText("")
        self.table.clearSelection()
        self._update_preview()

    def _update_preview(self) -> None:
        ref = self.action_ref.currentText().strip() or "say"
        ev_name = self.event.currentText().strip() or "gift"
        user = "LiveUser"
        gift = "Rose"
        count = self.min_count.value() if ev_name == "gift" else (self.like_threshold.value() or 1)
        if ev_name == "chat":
            comment = self.chat_exact.text().strip() or "!boa"
            count = 1
        else:
            comment = self.chat_exact.text().strip() or "!boa"
        try:
            rendered = render_action(LiveEvent(user=user, gift=gift, count=max(1, int(count))), Rule(action_ref=ref))
            self.preview_label.setText(f"Preview seguro: {rendered.command}")
        except Exception as e:
            self.preview_label.setText(f"Preview inválido: {e}")

    def _save_rule(self) -> None:
        rid = self.rule_id.text().strip()
        if not rid:
            QMessageBox.warning(self, "Regra", "ID da regra é obrigatório.")
            return
        filt: dict[str, Any] = {}
        if self.min_count.value() > 0:
            filt["min_count"] = int(self.min_count.value())
        if self.like_threshold.value() > 0:
            filt["like_threshold"] = int(self.like_threshold.value())
        if self.chat_exact.text().strip():
            filt["chat_exact"] = self.chat_exact.text().strip()
        if self.user_id.text().strip():
            filt["user_id"] = self.user_id.text().strip()
        rule = {
            "id": rid,
            "enabled": self.rule_enabled.isChecked(),
            "event": self.event.currentText(),
            "action_ref": self.action_ref.currentText(),
            "filter": filt,
            "cooldown_s": int(self.cooldown.value()),
        }
        try:
            self.controller.upsert_rule(rule)
        except Exception as e:
            QMessageBox.warning(self, "Regra", str(e))
            return
        self.refresh()

    def _disable_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        rid = self.table.item(row, 0).text() if self.table.item(row, 0) else ""
        if rid:
            self.controller.disable_rule(rid)
            self.refresh()

    def _add_preset(self, preset: dict) -> None:
        base_rule = dict(preset.get("rule") or {})
        existing = {str(r.get("id")) for r in self.controller.list_rules()}
        rid = str(preset.get("id") or "preset")
        cand = rid
        n = 2
        while cand in existing:
            cand = f"{rid}_{n}"
            n += 1
        rule = {
            "id": cand,
            "enabled": True,
            "event": base_rule.get("event", "gift"),
            "action_ref": base_rule.get("action_ref", "say"),
            "filter": dict(base_rule.get("filter") or {}),
            "cooldown_s": int(base_rule.get("cooldown_s", 0) or 0),
        }
        self.controller.upsert_rule(rule)
        self.rule_id.setText(cand)
        self.refresh()
        self.tabs.setCurrentIndex(0)
        self._load_selected_by_id(cand)

    def _load_selected_by_id(self, rid: str) -> None:
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item and item.text() == rid:
                self.table.selectRow(i)
                self._load_selected()
                return

    def _simulate_selected(self) -> None:
        ev = self.event.currentText()
        payload = {
            "event": ev,
            "data": {
                "uniqueId": "LiveUser",
                "nickname": "LiveUser",
                "giftName": "Rose",
                "repeatCount": max(1, self.min_count.value()),
                "likeCount": max(1, self.like_threshold.value() or self.min_count.value() or 1),
                "comment": self.chat_exact.text().strip() or "!boa",
            },
            "raw": {"simulated": True, "source": "rule_editor"},
        }
        self.controller.simulate_event(payload)
        QMessageBox.information(self, "Simulação", f"Evento {ev} simulado. Veja a aba Log.")


class LogsPage(PageBase):
    title = "Log"
    subtitle = "Eventos, decisões, ações simuladas/enviadas, falhas e timeout incerto."

    def __init__(self, controller: Any, parent: QWidget | None = None):
        super().__init__(controller, parent)
        bar = QHBoxLayout()
        self.level = QComboBox()
        self.level.addItems(["Todos", "event", "decision", "action", "error", "ws", "rcon", "info"])
        self.level.currentTextChanged.connect(self.refresh)
        self.btn_refresh = QPushButton("Atualizar")
        self.btn_refresh.setProperty("variant", "ghost")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_clear = QPushButton("Limpar")
        self.btn_clear.setProperty("variant", "ghost")
        self.btn_clear.clicked.connect(self._clear)
        self.btn_export = QPushButton("Exportar logs")
        self.btn_export.setProperty("variant", "ghost")
        self.btn_export.clicked.connect(self._export)
        bar.addWidget(QLabel("Filtro"))
        bar.addWidget(self.level)
        bar.addStretch(1)
        bar.addWidget(self.btn_export)
        bar.addWidget(self.btn_refresh)
        bar.addWidget(self.btn_clear)
        self.root.addLayout(bar)

        self.summary = QLabel("Resumo: -")
        self.summary.setProperty("muted", True)
        self.summary.setWordWrap(True)
        self.root.addWidget(self.summary)

        self.list = QListWidget()
        self.root.addWidget(self.list, 1)
        self.refresh()

    def refresh(self) -> None:
        want = self.level.currentText()
        self.list.clear()
        logs = self.controller.get_logs() if hasattr(self.controller, "get_logs") else []
        for row in logs[-500:]:
            level = str(row.get("level", "info"))
            if want != "Todos" and want != level and not (want == "action" and str(level).startswith("action")) and not (want == "error" and level in ("error", "action_uncertain_timeout", "action_failed")):
                continue
            text = f"[{row.get('ts','')}] {level}: {row.get('message','')}"
            item = QListWidgetItem(text)
            if str(level) in ("error", "action_uncertain_timeout", "action_failed"):
                item.setForeground(Qt.GlobalColor.red)
            self.list.addItem(item)
        self.list.scrollToBottom()
        st = self.controller.get_status() if hasattr(self.controller, "get_status") else {}
        metrics = st.get("metrics") or {}
        self.summary.setText(
            "Resumo: " + ", ".join(
                f"{k}={metrics.get(k, 0)}" for k in ["processed", "fired", "sent", "simulated", "failed", "uncertain", "dropped", "ignored"]
            )
        )

    def _clear(self) -> None:
        fn = getattr(self.controller, "clear_logs", None)
        if fn:
            fn()
        self.refresh()

    def _export(self) -> None:
        fn = getattr(self.controller, "export_logs", None)
        if not callable(fn):
            QMessageBox.information(self, "Logs", "Exportação indisponível neste controller.")
            return
        try:
            path = fn()
            QMessageBox.information(self, "Logs", f"Logs exportados: {path}")
        except Exception as e:
            QMessageBox.warning(self, "Logs", f"Falha ao exportar: {e}")


class ConfigPage(PageBase):
    title = "Configurações"
    subtitle = "Config local segura, presets e status do ambiente."

    def __init__(self, controller: Any, parent: QWidget | None = None):
        super().__init__(controller, parent)
        cfg_card = Card("Configuração atual", "Arquivo local em %LOCALAPPDATA%/LiveFuse/config.json. Sem segredos.")
        self.cfg_view = QTextEdit()
        self.cfg_view.setReadOnly(True)
        cfg_card.v.addWidget(self.cfg_view, 1)
        self.root.addWidget(cfg_card, 1)

        sec = Card("Segurança", "Limites do LiveFuse")
        sec.v.addWidget(QLabel("• RCON só loopback/túnel local (127.0.0.1/::1/localhost)"))
        sec.v.addWidget(QLabel("• Senha RCON só por env RCON_PASSWORD"))
        sec.v.addWidget(QLabel("• Ações permitidas: say / function livefuse:*"))
        sec.v.addWidget(QLabel("• Sem comando livre vindo de chat/evento"))
        sec.v.addWidget(QLabel("• Timeout pós-envio RCON = incerto; sem retry automático"))
        sec.v.addWidget(QLabel("• Simulação não abre socket RCON; pausa/desarme limpa pendências"))
        self.root.addWidget(sec)
        self.refresh()

    def refresh(self) -> None:
        cfg = self.controller.get_config()
        safe = dict(cfg)
        for k in list(safe.keys()):
            if "password" in k.lower() or "secret" in k.lower() or "token" in k.lower():
                safe[k] = "[REDACTED]"
        self.cfg_view.setPlainText(json.dumps(safe, indent=2, ensure_ascii=False))
