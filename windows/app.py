"""Javad & Amir for Windows — Native PySide6 / Qt6 Tokyo Night shell.

Reuses the shared cross-platform pure-Python `jcc/` core modules (ZERO `gi` imports)
so Linux and Windows share identical data models, collaboration logic, Git/GitHub
integration, Knowledge Base, API Studio, Snippets, Backups, and System Monitoring.

Note: Requires PySide6 on Windows 10/11 x64 (see requirements-windows.txt and
.github/workflows/build-windows.yml for automated Windows installer builds).
"""

from __future__ import annotations

import platform
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jcc import APP_NAME, APP_WINDOWS_NAME, VERSION, WORKSPACE_NAME  # noqa: E402
from jcc.api_studio import ApiStudioStore, execute_request  # noqa: E402
from jcc.antigravity import AntigravityManager, probe_antigravity  # noqa: E402
from jcc.backups import BackupManager  # noqa: E402
from jcc.collab import TASK_WORKFLOW, CollabStore  # noqa: E402
from jcc.extensions import ExtensionRegistry  # noqa: E402
from jcc.github_client import GitHubClient  # noqa: E402
from jcc.knowledge import KnowledgeBase  # noqa: E402
from jcc.platform import os_ops, secrets as os_secrets  # noqa: E402
from jcc.platform.paths import get_data_dir  # noqa: E402
from jcc.productivity import ProductivityStore  # noqa: E402
from jcc.projects import scan_project_fs, sync_dev_folders_to_projects  # noqa: E402
from jcc.snippets import SnippetStore  # noqa: E402
from jcc.storage import Store  # noqa: E402
from jcc.supabase_client import SupabaseClient, validate_supabase_url  # noqa: E402
from jcc.system_monitor import SystemMonitor, format_bytes_rate, format_uptime  # noqa: E402

TOKYO_QSS = """
QMainWindow, QWidget {
    background-color: #11131f;
    color: #c0caf5;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}
QListWidget#Sidebar {
    background-color: #0d0f18;
    border-right: 1px solid #24283b;
    padding: 8px 6px;
    outline: 0;
}
QListWidget#Sidebar::item {
    padding: 10px 12px;
    border-radius: 8px;
    margin: 2px 0;
    color: #a9b1d6;
}
QListWidget#Sidebar::item:selected {
    background-color: #1f2335;
    color: #7dcfff;
    font-weight: 600;
}
QListWidget#Sidebar::item:hover {
    background-color: #191c2b;
}
QFrame#Card {
    background-color: #161826;
    border: 1px solid #262b42;
    border-radius: 12px;
    padding: 12px;
}
QPushButton {
    background-color: #1f2335;
    color: #c0caf5;
    border: 1px solid #323957;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #292e42;
    border-color: #7dcfff;
}
QPushButton#Primary {
    background-color: #7aa2f7;
    color: #0f111a;
    border: none;
}
QPushButton#Primary:hover {
    background-color: #7dcfff;
}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {
    background-color: #0f111a;
    color: #c0caf5;
    border: 1px solid #2b3048;
    border-radius: 8px;
    padding: 6px 8px;
}
QTabWidget::pane {
    border: 1px solid #262b42;
    border-radius: 10px;
    background-color: #161826;
}
QTabBar::tab {
    background-color: #161826;
    color: #a9b1d6;
    padding: 8px 16px;
    border-radius: 8px;
    margin-right: 4px;
}
QTabBar::tab:selected {
    background-color: #7aa2f7;
    color: #0f111a;
    font-weight: 600;
}
QTableWidget {
    background-color: #0f111a;
    gridline-color: #24283b;
    border: 1px solid #262b42;
    border-radius: 8px;
}
QHeaderView::section {
    background-color: #1a1d2e;
    color: #7dcfff;
    padding: 6px;
    border: none;
    font-weight: 600;
}
"""


def run_windows_app() -> int:
    try:
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import (
            QApplication,
            QComboBox,
            QFrame,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QListWidget,
            QMainWindow,
            QMessageBox,
            QPlainTextEdit,
            QPushButton,
            QStackedWidget,
            QSystemTrayIcon,
            QTableWidget,
            QTableWidgetItem,
            QTabWidget,
            QVBoxLayout,
            QWidget,
        )
    except ImportError as exc:
        print(
            f"{APP_WINDOWS_NAME}: PySide6 is required to launch the Windows GUI ({exc}).\n"
            "Install dependencies with: pip install -r requirements-windows.txt",
            file=sys.stderr,
        )
        return 1

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setStyleSheet(TOKYO_QSS)

    ico_path = ROOT / "assets" / "javad-and-amir.ico"
    app_icon = QIcon(str(ico_path)) if ico_path.exists() else QIcon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    def make_card() -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("Card")
        lay = QVBoxLayout(frame)
        lay.setSpacing(8)
        return frame, lay

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle(f"{APP_WINDOWS_NAME} — {WORKSPACE_NAME}")
            self.resize(1220, 780)
            self.setMinimumSize(940, 620)

            self.store = Store()
            self.collab = CollabStore()
            self.kb = KnowledgeBase(self.store.conn)
            self.snippets = SnippetStore(self.store.conn)
            self.api_store = ApiStudioStore(self.store.conn)
            self.prod = ProductivityStore(self.store.conn)
            self.backups = BackupManager(self.store.db_path)
            self.extensions = ExtensionRegistry()
            self.gh_client = GitHubClient()
            self.monitor = SystemMonitor(history_len=60)
            self.agy_mgr = AntigravityManager()

            self.tray = None
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray = QSystemTrayIcon(app_icon, self)
                self.tray.setToolTip(APP_WINDOWS_NAME)
                self.tray.show()

            central = QWidget()
            root = QHBoxLayout(central)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(0)

            # Sidebar (exact V2 10-section navigation)
            left = QWidget()
            left.setFixedWidth(226)
            ll = QVBoxLayout(left)
            ll.setContentsMargins(10, 14, 10, 12)
            brand = QLabel("JAVAD & AMIR")
            brand.setStyleSheet("font-size:17px;font-weight:700;color:#7dcfff;letter-spacing:1px;")
            sub = QLabel(f"{WORKSPACE_NAME.upper()} v{VERSION}")
            sub.setStyleSheet("font-size:11px;color:#bb9af7;margin-bottom:8px;")
            ll.addWidget(brand)
            ll.addWidget(sub)

            self.sidebar = QListWidget()
            self.sidebar.setObjectName("Sidebar")
            for label in (
                "Home",
                WORKSPACE_NAME,
                "My Projects",
                "AI Workspace",
                "GitHub",
                "Developer Tools",
                "Knowledge Base",
                "Productivity",
                "System Monitor",
                "Settings",
            ):
                self.sidebar.addItem(label)
            ll.addWidget(self.sidebar, 1)

            self.footer_lbl = QLabel(f"{APP_WINDOWS_NAME}\nUp —")
            self.footer_lbl.setStyleSheet("color:#7982a9;font-size:11px;")
            ll.addWidget(self.footer_lbl)

            self.stack = QStackedWidget()
            self.stack.addWidget(self._build_home())
            self.stack.addWidget(self._build_collab())
            self.stack.addWidget(self._build_projects())
            self.stack.addWidget(self._build_ai_workspace())
            self.stack.addWidget(self._build_github())
            self.stack.addWidget(self._build_dev_tools())
            self.stack.addWidget(self._build_knowledge())
            self.stack.addWidget(self._build_productivity())
            self.stack.addWidget(self._build_system())
            self.stack.addWidget(self._build_settings())

            self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
            self.sidebar.setCurrentRow(0)

            root.addWidget(left)
            root.addWidget(self.stack, 1)
            self.setCentralWidget(central)

            self.timer = QTimer(self)
            self.timer.timeout.connect(self._tick)
            self.timer.start(2000)
            self._tick()

        def notify(self, title: str, msg: str) -> None:
            if self.tray:
                self.tray.showMessage(f"{APP_NAME} — {title}", msg, QSystemTrayIcon.Information, 3000)

        def _sb_client(self) -> SupabaseClient:
            return SupabaseClient(
                str(self.store.get_setting("supabase_url", "")),
                str(self.store.get_setting("supabase_anon_key", "")),
            )

        def _build_home(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            hero, hl = make_card()
            self.home_greet = QLabel(f"Welcome to {APP_NAME}")
            self.home_greet.setStyleSheet("font-size:22px;font-weight:700;color:#c0caf5;")
            self.home_clock = QLabel("")
            self.home_clock.setStyleSheet("font-size:15px;color:#7dcfff;")
            hl.addWidget(self.home_greet)
            hl.addWidget(self.home_clock)
            lay.addWidget(hero)

            stats_card, sl = make_card()
            self.home_metrics = QLabel("CPU: —  |  RAM: —  |  Disk: —  |  Net: —")
            self.home_metrics.setStyleSheet("font-family:Consolas,monospace;font-size:14px;")
            sl.addWidget(QLabel("Live System Telemetry"))
            sl.addWidget(self.home_metrics)
            lay.addWidget(stats_card)

            qrow = QHBoxLayout()
            for lbl, idx in (
                (WORKSPACE_NAME, 1),
                ("My Projects", 2),
                ("AI Workspace", 3),
                ("GitHub", 4),
            ):
                b = QPushButton(lbl)
                b.setObjectName("Primary" if idx == 1 else "")
                b.clicked.connect(lambda _=False, i=idx: self.sidebar.setCurrentRow(i))
                qrow.addWidget(b)
            lay.addLayout(qrow)
            lay.addStretch(1)
            return w

        def _build_collab(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            hdr = QLabel(f"{WORKSPACE_NAME} — Shared Tasks & Collaboration")
            hdr.setStyleSheet("font-size:20px;font-weight:700;")
            lay.addWidget(hdr)

            self.collab_status = QLabel("Local-first mode (configure Supabase in Settings for cloud sync)")
            self.collab_status.setStyleSheet("color:#bb9af7;")
            lay.addWidget(self.collab_status)

            add_bar = QHBoxLayout()
            self.ct_title = QLineEdit()
            self.ct_title.setPlaceholderText("New shared task title…")
            self.ct_stage = QComboBox()
            self.ct_stage.addItems(list(TASK_WORKFLOW))
            btn_add = QPushButton("Add Task")
            btn_add.setObjectName("Primary")
            btn_add.clicked.connect(self._add_collab_task)
            add_bar.addWidget(self.ct_title, 1)
            add_bar.addWidget(self.ct_stage)
            add_bar.addWidget(btn_add)
            lay.addLayout(add_bar)

            self.collab_table = QTableWidget(0, 4)
            self.collab_table.setHorizontalHeaderLabels(["Title", "Status", "Assignee", "Priority"])
            self.collab_table.horizontalHeader().setStretchLastSection(True)
            lay.addWidget(self.collab_table, 1)
            self._refresh_collab()
            return w

        def _active_collab_project_id(self) -> int:
            projs = self.collab.list_projects()
            if projs:
                return int(projs[0]["id"])
            return self.collab.add_project("shared-workspace", description="Default J&A Workspace project")

        def _add_collab_task(self) -> None:
            t = self.ct_title.text().strip()
            if not t:
                return
            pid = self._active_collab_project_id()
            self.collab.add_task(pid, t, assignee="amir", actor="amir", status=self.ct_stage.currentText())
            self.ct_title.clear()
            self._refresh_collab()
            self.notify(WORKSPACE_NAME, f"Task added: {t}")

        def _refresh_collab(self) -> None:
            pid = self._active_collab_project_id()
            tasks = self.collab.list_tasks(pid)
            self.collab_table.setRowCount(len(tasks))
            for r, t in enumerate(tasks):
                self.collab_table.setItem(r, 0, QTableWidgetItem(str(t.get("title", ""))))
                self.collab_table.setItem(r, 1, QTableWidgetItem(str(t.get("status", ""))))
                self.collab_table.setItem(r, 2, QTableWidgetItem(str(t.get("assignee", ""))))
                self.collab_table.setItem(r, 3, QTableWidgetItem(str(t.get("priority", ""))))
            cli = self._sb_client()
            if cli.is_configured():
                sess = cli.get_session()
                self.collab_status.setText(
                    f"Supabase connected: {sess.email}" if sess.connected else "Supabase configured — sign in from Settings"
                )

        def _build_projects(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            hdr = QLabel("My Projects (Project Intelligence)")
            hdr.setStyleSheet("font-size:20px;font-weight:700;")
            lay.addWidget(hdr)

            bar = QHBoxLayout()
            self.proj_path = QLineEdit()
            self.proj_path.setPlaceholderText("Track folder (e.g. C:\\dev\\my-app)")
            b_add = QPushButton("Track")
            b_add.setObjectName("Primary")
            b_add.clicked.connect(self._track_project)
            bar.addWidget(self.proj_path, 1)
            bar.addWidget(b_add)
            lay.addLayout(bar)

            self.proj_list = QListWidget()
            lay.addWidget(self.proj_list, 1)
            self._refresh_projects()
            return w

        def _track_project(self) -> None:
            raw = self.proj_path.text().strip()
            if not raw:
                return
            try:
                self.store.add_dev_folder("", raw)
                self.proj_path.clear()
                self._refresh_projects()
            except Exception as exc:
                QMessageBox.warning(self, APP_NAME, str(exc))

        def _refresh_projects(self) -> None:
            self.proj_list.clear()
            for lbl, p in sync_dev_folders_to_projects(self.store):
                scan = scan_project_fs(lbl, p)
                langs = ", ".join(scan.get("languages", [])) or "unknown"
                self.proj_list.addItem(f"{lbl}  [{langs}]  —  {p}")

        def _build_ai_workspace(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            card, cl = make_card()
            probe = probe_antigravity()
            title = QLabel("AI Workspace (Google Antigravity)")
            title.setStyleSheet("font-size:20px;font-weight:700;")
            cl.addWidget(title)
            info = QLabel(
                f"Detected CLI: {probe.version or 'Not found'}\n"
                f"Hub support (--hub): {'Yes' if probe.supports_hub else 'No'}\n\n"
                "Each user runs their own local Antigravity installation, account, and sessions. "
                "Never commit or push AI-generated changes without reviewing Git status first."
            )
            info.setWordWrap(True)
            cl.addWidget(info)
            btn_open = QPushButton("Open Local Terminal")
            btn_open.clicked.connect(lambda: os_ops.open_terminal_in(str(Path.home())))
            cl.addWidget(btn_open)
            lay.addWidget(card)
            lay.addStretch(1)
            return w

        def _build_github(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            hdr = QLabel("GitHub Repositories")
            hdr.setStyleSheet("font-size:20px;font-weight:700;")
            lay.addWidget(hdr)
            self.gh_status = QLabel("Click Refresh to check GitHub CLI (`gh`) OAuth status.")
            lay.addWidget(self.gh_status)
            btn_ref = QPushButton("Refresh GitHub")
            btn_ref.setObjectName("Primary")
            btn_ref.clicked.connect(self._refresh_github)
            lay.addWidget(btn_ref)
            self.gh_list = QListWidget()
            lay.addWidget(self.gh_list, 1)
            return w

        def _refresh_github(self) -> None:
            st = self.gh_client.auth_status()
            self.gh_status.setText(f"Account: {st.login} ({st.method})" if st.authenticated else st.message)
            self.gh_list.clear()
            if st.authenticated:
                ok, repos, msg = self.gh_client.list_repos()
                if ok:
                    for r in repos:
                        vis = "private" if r.get("private") else "public"
                        self.gh_list.addItem(f"{r.get('full_name', '')}  ({vis})  —  {r.get('description') or ''}")
                else:
                    self.gh_list.addItem(f"Error: {msg}")

        def _build_dev_tools(self) -> QWidget:
            tabs = QTabWidget()
            # API Studio tab
            api_w = QWidget()
            al = QVBoxLayout(api_w)
            row = QHBoxLayout()
            self.api_method = QComboBox()
            self.api_method.addItems(["GET", "POST", "PUT", "PATCH", "DELETE"])
            self.api_url = QLineEdit()
            self.api_url.setPlaceholderText("https://httpbin.org/get")
            b_send = QPushButton("Send")
            b_send.setObjectName("Primary")
            b_send.clicked.connect(self._send_api)
            row.addWidget(self.api_method)
            row.addWidget(self.api_url, 1)
            row.addWidget(b_send)
            al.addLayout(row)
            self.api_resp = QPlainTextEdit()
            self.api_resp.setReadOnly(True)
            al.addWidget(self.api_resp, 1)
            tabs.addTab(api_w, "API Studio")

            # Snippets tab
            sn_w = QWidget()
            sl = QVBoxLayout(sn_w)
            sn_list = QListWidget()
            for s in self.snippets.list_snippets():
                sn_list.addItem(f"[{s.get('language')}] {s.get('title')}")
            sl.addWidget(sn_list, 1)
            tabs.addTab(sn_w, "Code Snippets")

            # Extensions tab
            ex_w = QWidget()
            el = QVBoxLayout(ex_w)
            ex_list = QListWidget()
            for ex in self.extensions.load_all(run_probes=True):
                ex_list.addItem(f"{ex.name}  ({ex.status_text}) — {ex.description}")
            el.addWidget(ex_list, 1)
            tabs.addTab(ex_w, "Extensions")
            return tabs

        def _send_api(self) -> None:
            res = execute_request(self.api_method.currentText(), self.api_url.text().strip())
            if res.error:
                self.api_resp.setPlainText(f"ERROR: {res.error}")
            else:
                self.api_resp.setPlainText(f"HTTP {res.status_code} ({res.elapsed_ms:.0f} ms)\n\n{res.body[:8000]}")

        def _build_knowledge(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            lay.addWidget(QLabel("Knowledge Base"))
            kb_list = QListWidget()
            for n in self.kb.list_notes():
                kb_list.addItem(f"[{n.get('scope', 'personal').upper()} v{n.get('version', 1)}] {n['title']}")
            lay.addWidget(kb_list, 1)
            return w

        def _build_productivity(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            lay.addWidget(QLabel("Productivity & Personal Tasks"))
            lst = QListWidget()
            for t in self.store.list_tasks():
                mark = "✓" if t["done"] else "○"
                lst.addItem(f"{mark}  {t['title']}  [{t['priority']}]")
            lay.addWidget(lst, 1)
            return w

        def _build_system(self) -> QWidget:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(22, 18, 22, 18)
            self.sys_detail = QPlainTextEdit()
            self.sys_detail.setReadOnly(True)
            lay.addWidget(self.sys_detail, 1)
            return w

        def _build_settings(self) -> QWidget:
            tabs = QTabWidget()
            gen_w = QWidget()
            gl = QVBoxLayout(gen_w)
            gl.addWidget(QLabel("Supabase Project URL:"))
            self.sb_url = QLineEdit(str(self.store.get_setting("supabase_url", "")))
            gl.addWidget(self.sb_url)
            gl.addWidget(QLabel("Supabase Anon Key (never service_role!):"))
            self.sb_key = QLineEdit(str(self.store.get_setting("supabase_anon_key", "")))
            self.sb_key.setEchoMode(QLineEdit.Password)
            gl.addWidget(self.sb_key)
            b_save = QPushButton("Save Backend Settings")
            b_save.setObjectName("Primary")
            b_save.clicked.connect(self._save_sb)
            gl.addWidget(b_save)
            gl.addStretch(1)
            tabs.addTab(gen_w, "General & Sync")

            bk_w = QWidget()
            bl = QVBoxLayout(bk_w)
            b_now = QPushButton("Create Backup Now")
            b_now.setObjectName("Primary")
            b_now.clicked.connect(self._create_backup)
            bl.addWidget(b_now)
            bl.addStretch(1)
            tabs.addTab(bk_w, "Backups")

            ab_w = QWidget()
            al = QVBoxLayout(ab_w)
            al.addWidget(
                QLabel(
                    f"{APP_NAME} — {APP_WINDOWS_NAME} v{VERSION}\n"
                    f"Shared Workspace: {WORKSPACE_NAME}\n"
                    f"Platform: {platform.system()} {platform.release()} ({platform.machine()})\n"
                    f"Keyring available: {'Yes' if os_secrets.has_keyring_support() else 'No (install keyring)'}\n"
                    f"Data dir: {get_data_dir()}"
                )
            )
            al.addStretch(1)
            tabs.addTab(ab_w, f"About {APP_NAME}")
            return tabs

        def _create_backup(self) -> None:
            try:
                info = self.backups.create_backup("manual")
                self.notify("Backup", f"Created {info.filename}")
            except Exception as exc:
                QMessageBox.warning(self, APP_NAME, str(exc))

        def _save_sb(self) -> None:
            url = self.sb_url.text().strip()
            if url:
                ok, msg = validate_supabase_url(url)
                if not ok:
                    QMessageBox.warning(self, APP_NAME, msg)
                    return
            self.store.set_setting("supabase_url", url)
            self.store.set_setting("supabase_anon_key", self.sb_key.text().strip())
            self._refresh_collab()
            self.notify("Settings", "Saved Supabase backend settings.")

        def _tick(self) -> None:
            snap = self.monitor.sample(include_processes=False)
            now = datetime.now()
            name = str(self.store.get_setting("user_name", "Amir"))
            self.home_greet.setText(f"Welcome back, {name}")
            self.home_clock.setText(now.strftime("%A, %B %d, %Y  ·  %H:%M:%S"))
            self.home_metrics.setText(
                f"CPU: {snap.cpu_percent:.0f}%  |  "
                f"RAM: {snap.ram_used_gb:.1f}/{snap.ram_total_gb:.1f} GiB ({snap.ram_percent:.0f}%)  |  "
                f"Disk: {snap.disk_percent:.0f}%  |  "
                f"↓ {format_bytes_rate(snap.net_rx_bps)} ↑ {format_bytes_rate(snap.net_tx_bps)}"
            )
            self.footer_lbl.setText(f"{APP_WINDOWS_NAME}\nUp {format_uptime(snap.uptime_s)}")
            self.sys_detail.setPlainText(
                f"CPU: {snap.cpu_percent:.1f}% (load {snap.load_avg[0]:.2f})\n"
                f"RAM: {snap.ram_used_gb:.2f} / {snap.ram_total_gb:.2f} GiB ({snap.ram_percent:.1f}%)\n"
                f"Disk: {snap.disk_used_gb:.1f} / {snap.disk_total_gb:.1f} GiB ({snap.disk_percent:.1f}%)\n"
                f"Network: RX {format_bytes_rate(snap.net_rx_bps)}  TX {format_bytes_rate(snap.net_tx_bps)}\n"
                f"Uptime: {format_uptime(snap.uptime_s)}\n"
                f"Battery: {f'{snap.battery_percent:.0f}% ({snap.battery_status})' if snap.battery_percent is not None else 'AC Power'}"
            )

        def closeEvent(self, event) -> None:
            self.timer.stop()
            self.store.close()
            self.collab.close()
            event.accept()

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run_windows_app())
