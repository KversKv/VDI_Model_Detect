import json
import logging
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import load_config
from version import __version__
from vdi_model_detect.core.credentials import protect_secret, unprotect_secret
from vdi_model_detect.core.probe import (
    CAPABILITY_LABELS,
    CAPABILITY_ORDER,
    ApiError,
    ModelInfo,
    ModelProbeResult,
    OpenAIProbeClient,
    SupportState,
    UnexpectedResponse,
)
from vdi_model_detect.core.report import export_results


logger = logging.getLogger(__name__)

_STATE_LABELS = {
    SupportState.SUPPORTED: "支持",
    SupportState.UNSUPPORTED: "不支持",
    SupportState.UNKNOWN: "未确认",
    SupportState.ERROR: "错误",
    SupportState.SKIPPED: "跳过",
    SupportState.NOT_TESTED: "未测",
}
_STATE_COLORS = {
    SupportState.SUPPORTED: "#137333",
    SupportState.UNSUPPORTED: "#5f6368",
    SupportState.UNKNOWN: "#b06000",
    SupportState.ERROR: "#c5221f",
    SupportState.SKIPPED: "#5f6368",
    SupportState.NOT_TESTED: "#80868b",
}


class TaskWorker(QThread):
    models_ready = Signal(list)
    result_ready = Signal(object)
    progress_updated = Signal(int, int, str)
    task_failed = Signal(str)
    task_succeeded = Signal(str)

    def __init__(
        self,
        operation: str,
        base_url: str,
        api_key: str = "",
        timeout: float = 30.0,
        verify_tls: bool = True,
        models: list[ModelInfo] | None = None,
        capabilities: tuple[str, ...] = CAPABILITY_ORDER,
        export_path: str = "",
        export_data: list[ModelProbeResult] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.operation = operation
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.verify_tls = verify_tls
        self.models = models or []
        self.capabilities = capabilities
        self.export_path = export_path
        self.export_data = export_data or []
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            if self.operation == "export":
                export_results(self.export_path, self.base_url, self.export_data)
                self.task_succeeded.emit(f"结果已导出：{self.export_path}")
                return

            client = OpenAIProbeClient(
                self.base_url,
                self.api_key,
                self.timeout,
                self.verify_tls,
            )
            if self.operation == "models":
                models = client.list_models()
                if not self.cancel_event.is_set():
                    self.models_ready.emit(models)
                    self.task_succeeded.emit(f"获取到 {len(models)} 个模型")
                return

            total = len(self.models)
            completed = 0
            for model in self.models:
                if self.cancel_event.is_set():
                    break
                self.progress_updated.emit(completed, total, f"正在探测：{model.id}")
                result = client.probe_model(
                    model, self.capabilities, self.cancel_event
                )
                self.result_ready.emit(result)
                completed += 1
                self.progress_updated.emit(completed, total, f"已完成：{model.id}")
            if self.cancel_event.is_set():
                self.task_succeeded.emit(f"已取消，完成 {completed}/{total} 个模型")
            else:
                self.task_succeeded.emit(f"探测完成，共 {completed} 个模型")
        except (ApiError, UnexpectedResponse, ValueError, OSError) as exc:
            logger.error("后台任务失败", exc_info=True)
            self.task_failed.emit(str(exc))
        except Exception as exc:
            logger.error("后台任务出现未预期错误", exc_info=True)
            self.task_failed.emit(f"未预期错误：{exc}")


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("VDI", "ModelDetect")
        self.models: list[ModelInfo] = []
        self.results: dict[str, ModelProbeResult] = {}
        self.worker: TaskWorker | None = None
        self.active_operation = ""
        self.close_after_cancel = False
        self.report_base_url = ""
        self._models_by_id: dict[str, ModelInfo] = {}
        self._checkbox_items: dict[str, QTableWidgetItem] = {}
        self._id_items: dict[str, QTableWidgetItem] = {}

        self.setWindowTitle(f"VDI 模型能力探测 v{__version__}")
        self.resize(1280, 800)
        self.setMinimumSize(1000, 680)
        self._build_ui()
        self._load_settings()
        self._apply_style()
        self._update_buttons()

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("VDI 模型能力探测")
        title.setObjectName("title")
        subtitle = QLabel(
            "兼容 OpenAI API；默认记住连接配置，API Key 由 Windows 当前用户加密保存，报告不含密钥。"
        )
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        connection_group = QGroupBox("连接配置")
        connection = QGridLayout(connection_group)
        connection.setColumnStretch(1, 1)
        connection.setColumnStretch(4, 1)
        connection.addWidget(QLabel("API 地址"), 0, 0)
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("例如：http://服务器地址:端口/v1")
        connection.addWidget(self.url_edit, 0, 1, 1, 5)
        connection.addWidget(QLabel("API Key"), 1, 0)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("默认加密记忆；VDI_API_KEY 优先；清空后保存可删除")
        connection.addWidget(self.key_edit, 1, 1, 1, 2)
        self.show_key_check = QCheckBox("显示")
        self.show_key_check.toggled.connect(self._toggle_key_visibility)
        connection.addWidget(self.show_key_check, 1, 3)
        connection.addWidget(QLabel("超时（秒）"), 1, 4)
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(1, 300)
        self.timeout_spin.setValue(30)
        self.timeout_spin.setFixedWidth(80)
        connection.addWidget(self.timeout_spin, 1, 5, alignment=Qt.AlignmentFlag.AlignLeft)
        self.verify_tls_check = QCheckBox("验证 HTTPS 证书")
        self.verify_tls_check.setChecked(True)
        connection.addWidget(self.verify_tls_check, 0, 6)
        root.addWidget(connection_group)

        action_group = QGroupBox("探测范围")
        action_layout = QVBoxLayout(action_group)
        capabilities_row = QHBoxLayout()
        self.capability_checks: dict[str, QCheckBox] = {}
        for name in CAPABILITY_ORDER:
            check = QCheckBox(CAPABILITY_LABELS[name])
            check.setChecked(True)
            self.capability_checks[name] = check
            capabilities_row.addWidget(check)
        capabilities_row.addStretch(1)
        action_layout.addLayout(capabilities_row)

        buttons_row = QHBoxLayout()
        self.fetch_button = QPushButton("获取模型列表")
        self.fetch_button.setObjectName("primaryButton")
        self.fetch_button.clicked.connect(self.fetch_models)
        buttons_row.addWidget(self.fetch_button)
        self.probe_selected_button = QPushButton("探测勾选模型")
        self.probe_selected_button.clicked.connect(self.probe_selected)
        buttons_row.addWidget(self.probe_selected_button)
        self.probe_all_button = QPushButton("探测全部模型")
        self.probe_all_button.clicked.connect(self.probe_all)
        buttons_row.addWidget(self.probe_all_button)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.clicked.connect(self.cancel_task)
        buttons_row.addWidget(self.cancel_button)
        buttons_row.addStretch(1)
        self.select_all_button = QPushButton("全选")
        self.select_all_button.clicked.connect(lambda: self._set_all_checked(True))
        buttons_row.addWidget(self.select_all_button)
        self.select_none_button = QPushButton("清除勾选")
        self.select_none_button.clicked.connect(lambda: self._set_all_checked(False))
        buttons_row.addWidget(self.select_none_button)
        self.export_button = QPushButton("导出结果")
        self.export_button.clicked.connect(self.export_report)
        buttons_row.addWidget(self.export_button)
        action_layout.addLayout(buttons_row)
        root.addWidget(action_group)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(
            ["选择", "模型 ID", "提供方", "对话", "流式", "工具", "JSON", "视觉", "向量", "状态"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        for column in range(3, 10):
            self.table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self.show_selected_details)
        splitter.addWidget(self.table)

        details_group = QGroupBox("选中模型详情（状态、耗时、错误与原始元数据）")
        details_layout = QVBoxLayout(details_group)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("获取模型后，点击表格行查看详情。")
        details_layout.addWidget(self.details)
        splitter.addWidget(details_group)
        splitter.setSizes([520, 170])
        root.addWidget(splitter, 1)

        status_row = QHBoxLayout()
        self.status_label = QLabel("就绪")
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status_row.addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(280)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        status_row.addWidget(self.progress)
        root.addLayout(status_row)
        self.setCentralWidget(central)

    def _load_settings(self) -> None:
        config = load_config()
        self.url_edit.setText(
            str(config["base_url"] or self.settings.value("base_url", ""))
        )
        saved_key = unprotect_secret(str(self.settings.value("api_key_protected", "")))
        self.key_edit.setText(str(config["api_key"] or saved_key))
        self.timeout_spin.setValue(
            int(self.settings.value("timeout", config["timeout"]))
        )
        saved_verify = self.settings.value("verify_tls", config["verify_tls"])
        self.verify_tls_check.setChecked(
            str(saved_verify).lower() not in {"0", "false", "no"}
        )

    def _save_settings(self) -> None:
        self.settings.setValue("base_url", self.url_edit.text().strip())
        self.settings.setValue("timeout", self.timeout_spin.value())
        self.settings.setValue("verify_tls", self.verify_tls_check.isChecked())
        secret = self.key_edit.text().strip()
        if not secret:
            self.settings.remove("api_key_protected")
            return
        try:
            protected = protect_secret(secret)
        except OSError:
            self.settings.remove("api_key_protected")
            logger.error("API Key 加密保存失败", exc_info=True)
            self.status_label.setText("API Key 加密保存失败；本次输入仍可用于探测")
        else:
            self.settings.setValue("api_key_protected", protected)

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget { background: #f5f7fb; color: #202124; font-size: 13px; }
            QLabel#title { font-size: 25px; font-weight: 700; color: #172b4d; }
            QLabel#subtitle { color: #5f6368; }
            QGroupBox { background: white; border: 1px solid #dfe3eb; border-radius: 7px;
                        margin-top: 10px; padding-top: 10px; font-weight: 600; }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
            QLineEdit, QSpinBox, QPlainTextEdit { background: white; border: 1px solid #c9cfda;
                        border-radius: 4px; padding: 6px; selection-background-color: #2563eb; }
            QLineEdit:focus, QSpinBox:focus { border: 1px solid #2563eb; }
            QPushButton { background: white; border: 1px solid #c9cfda; border-radius: 5px;
                          padding: 7px 13px; }
            QPushButton:hover { background: #edf3ff; border-color: #7aa2f7; }
            QPushButton:disabled { color: #9aa0a6; background: #f1f3f4; }
            QPushButton#primaryButton { background: #2563eb; color: white; border: none; }
            QPushButton#primaryButton:hover { background: #1d4ed8; }
            QTableWidget { background: white; alternate-background-color: #f8faff;
                           border: 1px solid #dfe3eb; border-radius: 6px; gridline-color: #edf0f4; }
            QHeaderView::section { background: #eef2f7; border: none; padding: 8px; font-weight: 600; }
            QProgressBar { border: 1px solid #c9cfda; border-radius: 4px; text-align: center; }
            QProgressBar::chunk { background: #2563eb; }
            """
        )

    def _connection_values(self) -> tuple[str, str, float, bool] | None:
        base_url = self.url_edit.text().strip()
        if not base_url:
            QMessageBox.warning(self, "缺少地址", "请输入 API 基础地址。")
            return None
        return (
            base_url,
            self.key_edit.text(),
            float(self.timeout_spin.value()),
            self.verify_tls_check.isChecked(),
        )

    def _launch_worker(self, worker: TaskWorker, operation: str) -> None:
        self.worker = worker
        self.active_operation = operation
        worker.models_ready.connect(self.populate_models)
        worker.result_ready.connect(self.apply_result)
        worker.progress_updated.connect(self.update_progress)
        worker.task_failed.connect(self.on_task_failed)
        worker.task_succeeded.connect(self.on_task_succeeded)
        worker.finished.connect(self.on_thread_finished)
        self.progress.setRange(0, 0)
        self.status_label.setText("正在导出…" if operation == "export" else "正在连接服务…")
        self._save_settings()
        worker.start()
        self._update_buttons()

    def fetch_models(self) -> None:
        values = self._connection_values()
        if values is None:
            return
        worker = TaskWorker("models", *values, parent=self)
        self._launch_worker(worker, "models")

    def probe_selected(self) -> None:
        selected = [
            self._models_by_id[model_id]
            for model_id, item in self._checkbox_items.items()
            if item.checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.information(self, "未选择模型", "请至少勾选一个模型。")
            return
        self._start_probe(selected)

    def probe_all(self) -> None:
        if self.models:
            self._start_probe(self.models)

    def _start_probe(self, models: list[ModelInfo]) -> None:
        values = self._connection_values()
        if values is None:
            return
        capabilities = tuple(
            name for name, check in self.capability_checks.items() if check.isChecked()
        )
        if not capabilities:
            QMessageBox.information(self, "未选择能力", "请至少选择一项探测能力。")
            return
        self.report_base_url = values[0]
        worker = TaskWorker(
            "probe",
            *values,
            models=list(models),
            capabilities=capabilities,
            parent=self,
        )
        self._launch_worker(worker, "probe")
        self.status_label.setText(f"准备探测 {len(models)} 个模型…")

    def populate_models(self, models: list[ModelInfo]) -> None:
        self.models = models
        self.results.clear()
        self._models_by_id = {model.id: model for model in models}
        self._checkbox_items.clear()
        self._id_items.clear()
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self.table.setRowCount(len(models))
        for row, model in enumerate(models):
            check_item = QTableWidgetItem()
            check_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            check_item.setCheckState(Qt.CheckState.Checked)
            check_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, check_item)
            self._checkbox_items[model.id] = check_item

            id_item = QTableWidgetItem(model.id)
            id_item.setData(Qt.ItemDataRole.UserRole, model.id)
            self.table.setItem(row, 1, id_item)
            self._id_items[model.id] = id_item
            self.table.setItem(row, 2, QTableWidgetItem(model.owned_by or "—"))
            for offset, name in enumerate(CAPABILITY_ORDER, start=3):
                item = QTableWidgetItem(_STATE_LABELS[SupportState.NOT_TESTED])
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setForeground(QBrush(QColor(_STATE_COLORS[SupportState.NOT_TESTED])))
                item.setData(Qt.ItemDataRole.UserRole, name)
                self.table.setItem(row, offset, item)
            self.table.setItem(row, 9, QTableWidgetItem("待探测"))
        self.table.blockSignals(False)
        self.table.setSortingEnabled(True)
        self.table.sortItems(1, Qt.SortOrder.AscendingOrder)
        self.details.setPlainText("点击模型行查看元数据；探测后可查看每项能力的详细结果。")
        if not models:
            self.status_label.setText("接口连接成功，但模型列表为空")
        self._update_buttons()

    def apply_result(self, result: ModelProbeResult) -> None:
        self.results[result.model.id] = result
        id_item = self._id_items.get(result.model.id)
        if id_item is None:
            return
        row = id_item.row()
        for offset, name in enumerate(CAPABILITY_ORDER, start=3):
            capability = result.capabilities[name]
            item = self.table.item(row, offset)
            item.setText(_STATE_LABELS[capability.state])
            item.setForeground(QBrush(QColor(_STATE_COLORS[capability.state])))
            item.setToolTip(
                f"{CAPABILITY_LABELS[name]}：{_STATE_LABELS[capability.state]}\n"
                f"耗时：{capability.latency_ms} ms\n{capability.detail}"
            )
        has_error = any(
            capability.state == SupportState.ERROR
            for capability in result.capabilities.values()
        )
        status_item = self.table.item(row, 9)
        status_item.setText("完成（有错误）" if has_error else "完成")
        status_item.setForeground(QBrush(QColor("#c5221f" if has_error else "#137333")))
        if self._selected_model_id() == result.model.id:
            self.show_selected_details()
        self._update_buttons()

    def update_progress(self, current: int, total: int, message: str) -> None:
        if self.progress.maximum() == 0:
            self.progress.setRange(0, total)
        self.progress.setMaximum(total)
        self.progress.setValue(current)
        self.progress.setFormat(f"%v / %m")
        self.status_label.setText(message)

    def on_task_succeeded(self, message: str) -> None:
        self.status_label.setText(message)

    def on_task_failed(self, message: str) -> None:
        self.status_label.setText(f"任务失败：{message}")
        QMessageBox.warning(self, "任务失败", message)

    def on_thread_finished(self) -> None:
        if self.progress.maximum() == 0:
            self.progress.setRange(0, 1)
        if self.active_operation in {"models", "export"}:
            self.progress.setValue(1)
        worker = self.worker
        self.worker = None
        self.active_operation = ""
        if worker is not None:
            worker.deleteLater()
        self._update_buttons()
        if self.close_after_cancel:
            QTimer.singleShot(0, self.close)

    def cancel_task(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.cancel_button.setEnabled(False)
            self.status_label.setText("正在取消；当前网络请求会在响应或超时后停止…")

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self._update_buttons()

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.table.blockSignals(True)
        for item in self._checkbox_items.values():
            item.setCheckState(state)
        self.table.blockSignals(False)
        self._update_buttons()

    def _update_buttons(self) -> None:
        busy = self.worker is not None and self.worker.isRunning()
        has_models = bool(self.models)
        has_selected = any(
            item.checkState() == Qt.CheckState.Checked
            for item in self._checkbox_items.values()
        )
        self.fetch_button.setEnabled(not busy)
        self.probe_selected_button.setEnabled(not busy and has_selected)
        self.probe_all_button.setEnabled(not busy and has_models)
        self.cancel_button.setEnabled(busy)
        self.select_all_button.setEnabled(not busy and has_models)
        self.select_none_button.setEnabled(not busy and has_models)
        self.export_button.setEnabled(not busy and bool(self.results))
        self.url_edit.setEnabled(not busy)
        self.key_edit.setEnabled(not busy)
        self.timeout_spin.setEnabled(not busy)
        self.verify_tls_check.setEnabled(not busy)
        for check in self.capability_checks.values():
            check.setEnabled(not busy)

    def _selected_model_id(self) -> str:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            return ""
        item = self.table.item(selected[0].row(), 1)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else ""

    def show_selected_details(self) -> None:
        model_id = self._selected_model_id()
        if not model_id:
            self.details.clear()
            return
        result = self.results.get(model_id)
        if result:
            payload = result.to_dict()
        else:
            payload = {
                "model": self._models_by_id[model_id].to_dict(),
                "message": "尚未探测该模型",
            }
        self.details.setPlainText(json.dumps(payload, ensure_ascii=False, indent=2))

    def export_report(self) -> None:
        if not self.results:
            return
        default_name = f"model_probe_{datetime.now():%Y%m%d_%H%M%S}.json"
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "导出探测结果",
            str(Path.home() / default_name),
            "JSON 报告 (*.json);;CSV 表格 (*.csv)",
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".csv" if selected_filter.startswith("CSV") else ".json"
        values = self._connection_values()
        if values is None:
            return
        data = [self.results[key] for key in sorted(self.results)]
        worker = TaskWorker(
            "export",
            self.report_base_url or values[0],
            export_path=path,
            export_data=data,
            parent=self,
        )
        self._launch_worker(worker, "export")

    def _toggle_key_visibility(self, visible: bool) -> None:
        self.key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None and self.worker.isRunning():
            if not self.close_after_cancel:
                dialog = QMessageBox(self)
                dialog.setWindowTitle("任务正在运行")
                dialog.setText("取消当前任务，并在任务退出后关闭程序吗？")
                quit_button = dialog.addButton("取消并退出", QMessageBox.ButtonRole.AcceptRole)
                wait_button = dialog.addButton("继续等待", QMessageBox.ButtonRole.RejectRole)
                quit_button.setDefault(False)
                quit_button.setAutoDefault(False)
                wait_button.setDefault(True)
                wait_button.setAutoDefault(True)
                dialog.setEscapeButton(wait_button)
                dialog.exec()
                if dialog.clickedButton() == quit_button:
                    self.close_after_cancel = True
                    self.worker.cancel()
                    self.status_label.setText("正在取消，任务退出后程序将自动关闭…")
                    self.cancel_button.setEnabled(False)
            event.ignore()
            return
        self._save_settings()
        event.accept()
