"""桌面管理面板主程序（PySide6 原生客户端，苹果风极简设计）。

- 无边框圆角窗口，自绘红黄绿交通灯标题栏（可拖动、双击最大化、边缘拖拽缩放）
- 浅灰背景 #f5f5f7、白色圆角卡片、大留白、系统字体，参考 macOS 设计语言
- 数据全部来自本地服务端 JSON API（127.0.0.1:8899），每 8 秒自动刷新
"""
from __future__ import annotations

import sys
import time
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import (
    Q_ARG,
    QEvent,
    QMetaObject,
    QObject,
    QPoint,
    QRect,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .api import PanelApi

# ---------- 苹果风设计变量 ----------
BG = "#f5f5f7"          # 窗口背景（macOS 浅灰）
SIDEBAR = "#efeff1"     # 侧边栏
CARD = "#ffffff"
BORDER = "#e3e3e8"
TEXT = "#1d1d1f"
TEXT_2 = "#86868b"      # 次要文字（Apple 灰）
ACCENT = "#0071e3"      # 苹果蓝
GREEN = "#34c759"
ORANGE = "#ff9500"
RED = "#ff3b30"

TRAFFIC = {"close": "#ff5f57", "min": "#febc2e", "max": "#28c840"}

APP_QSS = f"""
* {{ font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QFrame#root {{ background: {BG}; border-radius: 14px; border: 1px solid {BORDER}; }}
QFrame#rootMax {{ background: {BG}; border-radius: 0px; border: none; }}
QWidget#sidebar {{ background: {SIDEBAR}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#tile {{ background: #f5f5f7; border-radius: 10px; }}
QFrame#captcha {{ background: #fff7e8; border: 1px solid #ffd9a0; border-radius: 12px; }}
QFrame#error {{ background: #fdf0ef; border: 1px solid #ffc7c2; border-radius: 12px; }}
QLabel#pageTitle {{ font-size: 21px; font-weight: 600; }}
QLabel#pageSub {{ font-size: 13px; color: {TEXT_2}; }}
QLabel#brand {{ font-size: 16px; font-weight: 600; }}
QLabel#brandSub {{ font-size: 12px; color: {TEXT_2}; }}
QLabel#footer {{ font-size: 11px; color: {TEXT_2}; }}
QLabel#capText {{ color: #8a5a00; font-size: 13px; }}
QLabel#errText {{ color: #8a1a11; font-size: 13px; }}
QPushButton {{ background: #e8e8ed; color: {TEXT}; border: none; border-radius: 8px; padding: 6px 16px; font-size: 13px; }}
QPushButton:hover {{ background: #dcdce1; }}
QPushButton:pressed {{ background: #d0d0d6; }}
QPushButton:disabled {{ color: #b0b0b5; background: #f0f0f2; }}
QPushButton#primary {{ background: {ACCENT}; color: #ffffff; }}
QPushButton#primary:hover {{ background: #0077ed; }}
QPushButton#primary:pressed {{ background: #0060c0; }}
QPushButton#warn {{ background: {ORANGE}; color: #ffffff; }}
QPushButton#warn:hover {{ background: #ffa62e; }}
QPushButton[nav="true"] {{ background: transparent; border: none; border-radius: 9px; padding: 8px 14px; text-align: left; font-size: 13px; color: #3a3a3c; }}
QPushButton[nav="true"]:hover {{ background: rgba(0, 0, 0, 13); }}
QPushButton[nav="true"]:checked {{ background: rgba(0, 0, 0, 20); color: {TEXT}; font-weight: 600; }}
QPushButton#iconbtn {{ background: transparent; border-radius: 6px; padding: 0; }}
QPushButton#iconbtn:hover {{ background: rgba(0, 0, 0, 18); }}
QTableWidget {{ background: transparent; border: none; alternate-background-color: #fafafa; }}
QTableWidget::item {{ padding: 4px 12px; border-bottom: 1px solid #f2f2f4; }}
QTableWidget::item:selected {{ background: #e3efff; color: {TEXT}; }}
QHeaderView::section {{ background: transparent; border: none; color: {TEXT_2}; font-size: 12px; font-weight: 600; padding: 6px 12px; }}
QComboBox {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 10px; }}
QPlainTextEdit {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(0, 0, 0, 46); border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(0, 0, 0, 71); }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""


# ---------- 工具函数 ----------
def _fmt_uptime(sec: Any) -> str:
    try:
        total = max(int(sec), 0)
    except (TypeError, ValueError):
        return "—"
    minutes, seconds = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} 小时 {minutes} 分"
    return f"{minutes} 分钟"


def _fmt_money(value: Any) -> str:
    if value is None or value == "":
        return "—"
    try:
        return f"¥{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


def _trunc(text: Any, limit: int) -> str:
    s = str(text or "")
    return s if len(s) <= limit else s[:limit] + "…"


def _fmt_conv(row: Dict[str, Any]) -> List[str]:
    return [
        row.get("cid") or "",
        row.get("peer_name") or row.get("peer_id") or "—",
        row.get("last_message_at") or "—",
    ]


def _fmt_order(row: Dict[str, Any]) -> List[str]:
    return [
        row.get("order_id") or "",
        row.get("order_status_text") or str(row.get("order_status") or ""),
        _fmt_money(row.get("total_amount")),
        _trunc(row.get("item_title"), 30),
        row.get("buyer_name") or "—",
    ]


def _fmt_project(row: Dict[str, Any]) -> List[str]:
    return [
        row.get("name") or "",
        row.get("kind") or "—",
        row.get("complexity") or "—",
        _fmt_money(row.get("price")),
        row.get("status") or "—",
        _trunc(row.get("root_dir"), 40),
    ]


def _fmt_audit(row: Dict[str, Any]) -> List[str]:
    return [
        row.get("created_at") or "",
        row.get("action") or "",
        _trunc(row.get("detail"), 80),
    ]


# ---------- 交通灯按钮 ----------
class TrafficLightButton(QAbstractButton):
    """macOS 风格交通灯：圆形底色，hover 时显示 × / − / +。"""

    def __init__(self, kind: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._hover = False
        self.setFixedSize(26, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(TRAFFIC[self._kind])
        if self.isDown():
            color = color.darker(115)
        cx, cy, radius = 13, 10, 6
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(cx - radius, cy - radius, radius * 2, radius * 2)
        if self._hover:
            painter.setPen(QColor(0, 0, 0, 90))
            if self._kind == "close":
                painter.drawLine(cx - 3, cy - 3, cx + 3, cy + 3)
                painter.drawLine(cx - 3, cy + 3, cx + 3, cy - 3)
            elif self._kind == "min":
                painter.drawLine(cx - 3, cy, cx + 3, cy)
            else:
                painter.drawLine(cx - 3, cy, cx + 3, cy)
                painter.drawLine(cx, cy - 3, cx, cy + 3)
        painter.end()


# ---------- 标题栏 ----------
class TitleBar(QWidget):
    """自绘标题栏：左侧交通灯、居中标题，支持拖动与双击最大化。"""

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._press_pos: Optional[QPoint] = None
        self.setFixedHeight(46)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 16, 0)
        layout.setSpacing(6)
        self.close_btn = TrafficLightButton("close")
        self.min_btn = TrafficLightButton("min")
        self.max_btn = TrafficLightButton("max")
        layout.addWidget(self.close_btn)
        layout.addWidget(self.min_btn)
        layout.addWidget(self.max_btn)
        layout.addStretch(1)
        title_label = QLabel(title)
        title_label.setStyleSheet(f"color: {TEXT_2}; font-size: 12px;")
        layout.addWidget(title_label)
        layout.addStretch(1)
        placeholder = QLabel("")
        placeholder.setFixedWidth(118)  # 与左侧交通灯区域等宽，保证标题居中
        layout.addWidget(placeholder)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._press_pos is not None
            and event.buttons() & Qt.MouseButton.LeftButton
            and not self.window().isMaximized()
        ):
            delta = event.globalPosition().toPoint() - self._press_pos
            self._press_pos = event.globalPosition().toPoint()
            self.window().move(self.window().pos() + delta)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._press_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        win = self.window()
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()
        super().mouseDoubleClickEvent(event)


# ---------- 后台 API 工作线程 ----------
class ApiWorker(QObject):
    """在后台线程执行 HTTP 请求，避免阻塞界面。"""

    data_loaded = Signal(object)
    fetch_failed = Signal(str)
    reply_done = Signal(bool, str)

    def __init__(self, api: PanelApi, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._api = api

    @Slot()
    def fetch_all(self) -> None:
        try:
            self.data_loaded.emit(self._api.fetch_all())
        except Exception as exc:
            self.fetch_failed.emit(str(exc))

    @Slot(str, str)
    def send_reply(self, cid: str, text: str) -> None:
        try:
            self._api.send_reply(cid, text)
        except Exception as exc:
            self.reply_done.emit(False, str(exc))
        else:
            self.reply_done.emit(True, "")

# ---------- 状态页 ----------
class StatPage(QWidget):
    def __init__(self, retry_cb: Callable[[], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.captcha_url = ""
        self._tiles: Dict[str, QLabel] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("运行状态")
        title.setObjectName("pageTitle")
        subtitle = QLabel("本地服务实时监控")
        subtitle.setObjectName("pageSub")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col)
        header.addStretch(1)
        self.toolbar = QHBoxLayout()
        self.toolbar.setSpacing(8)
        header.addLayout(self.toolbar)
        layout.addLayout(header)

        # 风控提示卡片
        self.captcha_card = QFrame()
        self.captcha_card.setObjectName("captcha")
        self.captcha_card.setVisible(False)
        captcha_row = QHBoxLayout(self.captcha_card)
        captcha_row.setContentsMargins(16, 12, 16, 12)
        captcha_row.setSpacing(10)
        warn_icon = QLabel("⚠")
        warn_icon.setStyleSheet("font-size: 15px;")
        self.captcha_text = QLabel("消息通道被风控，需人工过滑块。可点击右侧按钮打开滑块页，或运行「过滑块.bat」。")
        self.captcha_text.setObjectName("capText")
        self.captcha_text.setWordWrap(True)
        self.captcha_btn = QPushButton("打开滑块页")
        self.captcha_btn.setObjectName("warn")
        self.captcha_btn.clicked.connect(self._open_captcha)
        captcha_row.addWidget(warn_icon)
        captcha_row.addWidget(self.captcha_text, 1)
        captcha_row.addWidget(self.captcha_btn)
        layout.addWidget(self.captcha_card)

        # 连接失败卡片
        self.error_card = QFrame()
        self.error_card.setObjectName("error")
        self.error_card.setVisible(False)
        error_row = QHBoxLayout(self.error_card)
        error_row.setContentsMargins(16, 12, 16, 12)
        error_row.setSpacing(10)
        err_icon = QLabel("!")
        err_icon.setStyleSheet("font-size: 15px; color: #8a1a11;")
        self.error_text = QLabel("")
        self.error_text.setObjectName("errText")
        self.error_text.setWordWrap(True)
        retry_btn = QPushButton("重试")
        retry_btn.clicked.connect(retry_cb)
        error_row.addWidget(err_icon)
        error_row.addWidget(self.error_text, 1)
        error_row.addWidget(retry_btn)
        layout.addWidget(self.error_card)

        # 状态卡片
        card = QFrame()
        card.setObjectName("card")
        grid = QGridLayout(card)
        grid.setContentsMargins(20, 20, 20, 20)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        keys = ["通道阶段", "重连次数", "订单同步", "运行时长", "LLM 模型", "Cookie", "账号 UID", "风控"]
        for index, key in enumerate(keys):
            tile = QFrame()
            tile.setObjectName("tile")
            value = QLabel("—")
            value.setStyleSheet(f"font-size: 17px; font-weight: 600; color: {TEXT};")
            label = QLabel(key)
            label.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(16, 14, 16, 14)
            tile_layout.setSpacing(4)
            tile_layout.addWidget(value)
            tile_layout.addWidget(label)
            grid.addWidget(tile, index // 4, index % 4)
            self._tiles[key] = value
        grid.setRowStretch(2, 1)  # 弹性空行吸收多余空间，磁贴保持自然高度
        layout.addWidget(card, 1)

    def add_toolbar_widget(self, widget: QWidget) -> None:
        self.toolbar.addWidget(widget)

    def _open_captcha(self) -> None:
        if self.captcha_url:
            QDesktopServices.openUrl(QUrl(self.captcha_url))

    def _set_tile(self, key: str, text: str, color: Optional[str] = None) -> None:
        label = self._tiles.get(key)
        if label is None:
            return
        label.setText(text)
        label.setStyleSheet(f"font-size: 17px; font-weight: 600; color: {color or TEXT};")

    def render(self, status: Dict[str, Any]) -> None:
        phase = str(status.get("ws_phase") or "")
        phase_map = {
            "registered": ("已注册", GREEN),
            "connected": ("已连接", GREEN),
            "connecting": ("连接中", ORANGE),
            "unregistered": ("未注册", ORANGE),
            "disconnected": ("已断开", RED),
        }
        phase_text, phase_color = phase_map.get(phase, (phase or "未知", ORANGE))
        self._set_tile("通道阶段", phase_text, phase_color)
        self._set_tile("重连次数", str(status.get("reconnect_count", 0)))
        self._set_tile("订单同步", f"{status.get('total_synced', 0)} 单")
        self._set_tile("运行时长", _fmt_uptime(status.get("uptime_sec", 0)))
        llm = bool(status.get("llm_available"))
        self._set_tile("LLM 模型", "可用" if llm else "未配置", GREEN if llm else TEXT_2)
        cookie = bool(status.get("cookie_ready"))
        self._set_tile("Cookie", "已配置" if cookie else "未配置", GREEN if cookie else ORANGE)
        self._set_tile("账号 UID", str(status.get("unb") or "—"))
        captcha_url = str(status.get("captcha_url") or "")
        self.captcha_url = captcha_url
        self._set_tile("风控", "需处理" if captcha_url else "正常", ORANGE if captcha_url else GREEN)
        self.captcha_card.setVisible(bool(captcha_url))
        self.error_card.setVisible(False)

    def show_error(self, message: str) -> None:
        self.captcha_card.setVisible(False)
        self.error_text.setText(f"无法连接本地服务（JSON API 不可达）：{message}")
        self.error_card.setVisible(True)


# ---------- 表格页（会话 / 订单 / 项目 / 审计） ----------
class TablePage(QWidget):
    refresh_requested = Signal()

    def __init__(
        self,
        title: str,
        subtitle: str,
        columns: List[str],
        fmt: Callable[[Dict[str, Any]], List[str]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._fmt = fmt

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("pageSub")
        title_col.addWidget(title_label)
        title_col.addWidget(subtitle_label)
        header.addLayout(title_col)
        header.addStretch(1)
        self.toolbar = QHBoxLayout()
        self.toolbar.setSpacing(8)
        header.addLayout(self.toolbar)
        layout.addLayout(header)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 8, 0, 8)
        card_layout.setSpacing(0)
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header_view = self.table.horizontalHeader()
        header_view.setHighlightSections(False)
        for index in range(len(columns)):
            mode = (
                QHeaderView.ResizeMode.Stretch
                if index == len(columns) - 1
                else QHeaderView.ResizeMode.ResizeToContents
            )
            header_view.setSectionResizeMode(index, mode)
        card_layout.addWidget(self.table)
        layout.addWidget(card, 1)

    def add_toolbar_widget(self, widget: QWidget) -> None:
        self.toolbar.addWidget(widget)

    def set_rows(self, rows: List[Dict[str, Any]]) -> None:
        table = self.table
        table.setUpdatesEnabled(False)
        table.setRowCount(0)
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for col_index, text in enumerate(self._fmt(row)):
                table.setItem(row_index, col_index, QTableWidgetItem(str(text) if text else "—"))
        table.setUpdatesEnabled(True)

    def selected_cid(self) -> str:
        row = self.table.currentRow()
        if row < 0:
            return ""
        item = self.table.item(row, 0)
        return item.text() if item else ""


# ---------- 手动回复弹窗 ----------
class ReplyDialog(QDialog):
    def __init__(
        self,
        conversations: List[Dict[str, Any]],
        default_cid: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("手动回复")
        self.setModal(True)
        self.setFixedSize(540, 380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        title = QLabel("手动回复")
        title.setStyleSheet("font-size: 17px; font-weight: 600;")
        layout.addWidget(title)

        layout.addWidget(QLabel("选择会话"))
        self.combo = QComboBox()
        for conv in conversations:
            peer = conv.get("peer_name") or conv.get("peer_id") or "未知"
            self.combo.addItem(f"{peer}（{conv.get('cid') or ''}）", conv.get("cid") or "")
        if default_cid:
            index = self.combo.findData(default_cid)
            if index >= 0:
                self.combo.setCurrentIndex(index)
        layout.addWidget(self.combo)

        layout.addWidget(QLabel("回复内容"))
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("输入回复内容…（Ctrl+Enter 发送）")
        layout.addWidget(self.edit, 1)

        hint = QLabel("提示：仅能在消息通道已连接时发送。")
        hint.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("primary")
        self.send_btn.setEnabled(False)
        self.send_btn.clicked.connect(self._try_accept)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(self.send_btn)
        layout.addLayout(buttons)

        self.edit.textChanged.connect(
            lambda: self.send_btn.setEnabled(bool(self.edit.toPlainText().strip()))
        )
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._try_accept)

    def _try_accept(self) -> None:
        if self.selected():
            self.accept()

    def selected(self) -> Optional[tuple]:
        cid = self.combo.currentData()
        text = self.edit.toPlainText().strip()
        if not cid or not text:
            return None
        return cid, text

# ---------- 主窗口 ----------
class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("智能客服 · 本地管理面板")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(1120, 720)
        self.setMinimumSize(920, 600)

        self._data: Dict[str, Any] = {}
        self._connected = False
        self._last_error = ""
        self._resize_edge = ""
        self._start_geom = QRect()
        self._start_global = QPoint()

        # 后台 API 线程
        self._api = PanelApi()
        self._thread = QThread(self)
        self._worker = ApiWorker(self._api)
        self._worker.moveToThread(self._thread)
        self._thread.start()
        self._worker.data_loaded.connect(self._on_data)
        self._worker.fetch_failed.connect(self._on_fetch_failed)
        self._worker.reply_done.connect(self._on_reply_done)

        self._build_ui()

        self._timer = QTimer(self)
        self._timer.setInterval(8000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._reset_footer)

        QShortcut(QKeySequence("F5"), self, activated=self.refresh)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.refresh)

        QApplication.instance().installEventFilter(self)
        self.refresh()

    # ---------- UI 构建 ----------
    def _build_ui(self) -> None:
        self._root = QFrame(self)
        self._root.setObjectName("root")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._root)

        root_layout = QVBoxLayout(self._root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        title_bar = TitleBar("智能客服 · 本地管理面板")
        title_bar.close_btn.clicked.connect(self.close)
        title_bar.min_btn.clicked.connect(self.showMinimized)
        title_bar.max_btn.clicked.connect(self._toggle_max)
        root_layout.addWidget(title_bar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root_layout.addLayout(body, 1)

        body.addWidget(self._build_sidebar())
        separator = QFrame()
        separator.setFixedWidth(1)
        separator.setStyleSheet(f"background: {BORDER};")
        body.addWidget(separator)

        right = QVBoxLayout()
        right.setContentsMargins(28, 10, 28, 14)
        right.setSpacing(10)
        self.stack = QStackedWidget()

        self.stat_page = StatPage(retry_cb=self.refresh)
        self.conv_page = TablePage("会话", "最近 50 条会话", ["会话 ID", "对方", "最后消息时间"], _fmt_conv)
        self.orders_page = TablePage("订单", "最近 50 条订单", ["订单号", "状态", "金额", "商品", "买家"], _fmt_order)
        self.projects_page = TablePage("项目", "最近 50 个项目", ["项目名", "类型", "难度", "报价", "状态", "目录"], _fmt_project)
        self.audit_page = TablePage("审计日志", "最近 100 条审计记录", ["时间", "动作", "详情"], _fmt_audit)

        for page in (self.stat_page, self.conv_page, self.orders_page, self.projects_page, self.audit_page):
            self.stack.addWidget(page)
            refresh_btn = QPushButton("刷新")
            page.add_toolbar_widget(refresh_btn)
            refresh_btn.clicked.connect(self.refresh)

        reply_btn = QPushButton("手动回复")
        reply_btn.setObjectName("primary")
        reply_btn.clicked.connect(self._open_reply)
        self.conv_page.add_toolbar_widget(reply_btn)

        right.addWidget(self.stack, 1)
        self.footer_label = QLabel("")
        self.footer_label.setObjectName("footer")
        right.addWidget(self.footer_label)
        body.addLayout(right, 1)

        self._update_root_style()

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(212)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(10, 14, 10, 12)
        layout.setSpacing(4)

        brand = QLabel("智能客服")
        brand.setObjectName("brand")
        brand_sub = QLabel("咸鱼毕设 · 本地面板")
        brand_sub.setObjectName("brandSub")
        layout.addWidget(brand)
        layout.addWidget(brand_sub)
        layout.addSpacing(10)

        self.nav_buttons: List[QPushButton] = []
        self._nav_keys = ["status", "conv", "orders", "projects", "audit"]
        for key, glyph, label in (
            ("status", "◉", "状态"),
            ("conv", "✉", "会话"),
            ("orders", "◎", "订单"),
            ("projects", "◆", "项目"),
            ("audit", "≡", "审计"),
        ):
            btn = QPushButton(f"{glyph}  {label}")
            btn.setProperty("nav", True)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._switch(k))
            layout.addWidget(btn)
            self.nav_buttons.append(btn)
        self.nav_buttons[0].setChecked(True)
        layout.addStretch(1)

        conn_row = QWidget()
        conn_layout = QHBoxLayout(conn_row)
        conn_layout.setContentsMargins(8, 6, 8, 6)
        conn_layout.setSpacing(8)
        self.conn_dot = QFrame()
        self.conn_dot.setFixedSize(8, 8)
        self.conn_dot.setStyleSheet("background: #c7c7cc; border-radius: 4px;")
        self.conn_label = QLabel("未连接")
        self.conn_label.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
        conn_layout.addWidget(self.conn_dot)
        conn_layout.addWidget(self.conn_label)
        conn_layout.addStretch(1)
        sidebar_refresh = QPushButton("↻")
        sidebar_refresh.setObjectName("iconbtn")
        sidebar_refresh.setFixedSize(28, 28)
        sidebar_refresh.setToolTip("刷新（F5）")
        sidebar_refresh.clicked.connect(self.refresh)
        conn_layout.addWidget(sidebar_refresh)
        layout.addWidget(conn_row)
        return sidebar

    # ---------- 数据刷新 ----------
    def refresh(self) -> None:
        QMetaObject.invokeMethod(self._worker, "fetch_all", Qt.ConnectionType.QueuedConnection)

    def _on_data(self, data: Dict[str, Any]) -> None:
        self._data = data
        self._connected = True
        self._last_error = ""
        self._set_connected(True)
        self.stat_page.render(data.get("status") or {})
        self.conv_page.set_rows(data.get("conversations") or [])
        self.orders_page.set_rows(data.get("orders") or [])
        self.projects_page.set_rows(data.get("projects") or [])
        self.audit_page.set_rows(data.get("audit") or [])
        self.footer_label.setText(self._footer_text())

    def _on_fetch_failed(self, message: str) -> None:
        was_connected = self._connected
        self._connected = False
        self._set_connected(False)
        self.stat_page.show_error(message)
        if was_connected or message != self._last_error:
            self._last_error = message
            self._toast("无法连接本地服务", error=True)
        self.footer_label.setText(self._footer_text())

    # ---------- 手动回复 ----------
    def _open_reply(self) -> None:
        conversations = self._data.get("conversations") or []
        if not conversations:
            self._toast("暂无会话可回复")
            return
        dialog = ReplyDialog(conversations, default_cid=self.conv_page.selected_cid(), parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        result = dialog.selected()
        if not result:
            return
        cid, text = result
        self._toast("正在发送…")
        QMetaObject.invokeMethod(
            self._worker,
            "send_reply",
            Qt.ConnectionType.QueuedConnection,
            Q_ARG(str, cid),
            Q_ARG(str, text),
        )

    def _on_reply_done(self, ok: bool, message: str) -> None:
        if ok:
            self._toast("回复已发送 ✓")
            self.refresh()
        else:
            self._toast(f"发送失败：{message}", error=True)

    # ---------- 状态展示 ----------
    def _set_connected(self, ok: bool) -> None:
        self.conn_dot.setStyleSheet(
            f"background: {GREEN if ok else '#c7c7cc'}; border-radius: 4px;"
        )
        self.conn_label.setText("已连接" if ok else "未连接")

    def _footer_text(self) -> str:
        state = "已连接" if self._connected else "未连接"
        return f"最近刷新 {time.strftime('%H:%M:%S')} · {self._api.base_url} · {state}"

    def _toast(self, message: str, error: bool = False) -> None:
        color = RED if error else TEXT_2
        self.footer_label.setStyleSheet(f"font-size: 11px; color: {color};")
        self.footer_label.setText(message)
        self._toast_timer.start(4000)

    def _reset_footer(self) -> None:
        self.footer_label.setStyleSheet("")
        self.footer_label.setText(self._footer_text())

    # ---------- 窗口行为 ----------
    def _switch(self, key: str) -> None:
        index = self._nav_keys.index(key)
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)

    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _update_root_style(self) -> None:
        self._root.setObjectName("rootMax" if self.isMaximized() else "root")
        self._root.style().unpolish(self._root)
        self._root.style().polish(self._root)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._update_root_style()
        super().changeEvent(event)

    # ---------- 边缘拖拽缩放 ----------
    def eventFilter(self, obj, event: QEvent) -> bool:
        widget = obj if isinstance(obj, QWidget) else None
        if widget is None or widget.window() is not self or self.isMaximized():
            return super().eventFilter(obj, event)
        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonPress:
            edge = self._hit_edge(self._map_to_window(widget, event.position().toPoint()))
            if event.button() == Qt.MouseButton.LeftButton and edge:
                self._resize_edge = edge
                self._start_geom = self.geometry()
                self._start_global = event.globalPosition().toPoint()
                return True
        elif event_type == QEvent.Type.MouseMove:
            if self._resize_edge and event.buttons() & Qt.MouseButton.LeftButton:
                self._apply_resize(event.globalPosition().toPoint())
                return True
            if not self._resize_edge:
                edge = self._hit_edge(self._map_to_window(widget, event.position().toPoint()))
                self.setCursor(self._edge_cursor(edge))
        elif event_type == QEvent.Type.MouseButtonRelease:
            if self._resize_edge:
                self._resize_edge = ""
                self.setCursor(Qt.CursorShape.ArrowCursor)
        return super().eventFilter(obj, event)

    @staticmethod
    def _map_to_window(widget: QWidget, pos: QPoint) -> QPoint:
        return widget.mapTo(widget.window(), pos)

    def _hit_edge(self, pos: QPoint) -> str:
        rect = self.rect()
        edge = 6
        result = ""
        if pos.x() <= edge:
            result += "l"
        if pos.x() >= rect.width() - edge:
            result += "r"
        if pos.y() <= edge:
            result += "t"
        if pos.y() >= rect.height() - edge:
            result += "b"
        return result

    def _edge_cursor(self, edge: str) -> Qt.CursorShape:
        if "l" in edge and "r" in edge:
            return Qt.CursorShape.SizeHorCursor
        if "t" in edge and "b" in edge:
            return Qt.CursorShape.SizeVerCursor
        if ("l" in edge and "t" in edge) or ("r" in edge and "b" in edge):
            return Qt.CursorShape.SizeFDiagCursor
        if ("r" in edge and "t" in edge) or ("l" in edge and "b" in edge):
            return Qt.CursorShape.SizeBDiagCursor
        if "l" in edge or "r" in edge:
            return Qt.CursorShape.SizeHorCursor
        if "t" in edge or "b" in edge:
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def _apply_resize(self, global_pos: QPoint) -> None:
        geom = self._start_geom
        delta = global_pos - self._start_global
        x, y, width, height = geom.x(), geom.y(), geom.width(), geom.height()
        min_width, min_height = self.minimumWidth(), self.minimumHeight()
        if "l" in self._resize_edge:
            new_x = min(geom.x() + delta.x(), geom.right() - min_width)
            width = geom.width() - (new_x - geom.x())
            x = new_x
        if "r" in self._resize_edge:
            width = max(geom.width() + delta.x(), min_width)
        if "t" in self._resize_edge:
            new_y = min(geom.y() + delta.y(), geom.bottom() - min_height)
            height = geom.height() - (new_y - geom.y())
            y = new_y
        if "b" in self._resize_edge:
            height = max(geom.height() + delta.y(), min_height)
        self.setGeometry(x, y, width, height)

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self._thread.quit()
        self._thread.wait(2000)
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("智能客服本地面板")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(APP_QSS)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())