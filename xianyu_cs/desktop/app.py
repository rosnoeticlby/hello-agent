"""桌面管理面板主程序（PySide6 原生客户端，macOS Big Sur 风格）。

- 无边框圆角窗口 + 窗口投影，自绘红黄绿交通灯标题栏（可拖动、双击最大化、边缘拖拽缩放）
- 侧边栏：选中项为苹果蓝药丸（Big Sur 风格），自绘彩色图标徽章
- 内容区：浅灰背景 #f5f5f7、白色圆角卡片 + 柔和阴影、Hero 状态区、图标指标磁贴
- 数据全部来自本地服务端 JSON API（127.0.0.1:8899），每 8 秒自动刷新
"""
from __future__ import annotations

import sys
import time
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import (
    Q_ARG,
    QEasingCurve,
    QEvent,
    QMetaObject,
    Property,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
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
    QImage,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .api import PanelApi

# ---------- 苹果风设计变量 ----------
BG = "#f5f5f7"          # 窗口背景（macOS 浅灰）
SIDEBAR = "#e9e9ec"     # 侧边栏
CARD = "#ffffff"
BORDER = "#e2e2e7"
TEXT = "#1d1d1f"
TEXT_2 = "#6e6e73"      # 次要文字（Apple 灰）
ACCENT = "#0071e3"      # 苹果蓝
GREEN = "#34c759"
ORANGE = "#ff9500"
RED = "#ff3b30"
INDIGO = "#5856d6"
PURPLE = "#af52de"
TEAL = "#30b0c7"

TRAFFIC = {"close": "#ff5f57", "min": "#febc2e", "max": "#28c840"}

APP_QSS = f"""
* {{ font-family: "SF Pro Display", "SF Pro Text", "Segoe UI Variable Text", "Segoe UI", "PingFang SC", "Microsoft YaHei UI", sans-serif; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QFrame#root {{ background: {BG}; border-radius: 18px; border: 1px solid #d8d8dd; }}
QFrame#rootMax {{ background: {BG}; border: none; }}
QWidget#sidebar {{ background: #ececf0; }}
QFrame#card {{ background: {CARD}; border: 1px solid #e8e8ec; border-radius: 16px; }}
QFrame#hero {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffffff, stop:0.55 #ffffff, stop:1 #edf3ff); border: 1px solid #dfe7f5; border-radius: 18px; }}
QFrame#tile {{ background: {CARD}; border: 1px solid #ececf0; border-radius: 16px; }}
QFrame#tile:hover {{ border-color: #c9d7f0; }}
QFrame#dialogRoot {{ background: {CARD}; border: 1px solid #e4e4e9; border-radius: 18px; }}
QFrame#captcha {{ background: #fff6e5; border: 1px solid #ffd9a0; border-radius: 14px; }}
QFrame#error {{ background: #fdf0ef; border: 1px solid #ffc7c2; border-radius: 14px; }}
QFrame#hairline {{ background: #e9e9ee; }}
QLabel#pageTitle {{ font-size: 26px; font-weight: 700; }}
QLabel#pageSub {{ font-size: 13px; color: {TEXT_2}; }}
QLabel#brand {{ font-size: 15px; font-weight: 700; }}
QLabel#brandSub {{ font-size: 11px; color: {TEXT_2}; }}
QLabel#sectionLabel {{ font-size: 11px; color: #8e8e93; font-weight: 600; }}
QLabel#footer {{ font-size: 11px; color: {TEXT_2}; }}
QLabel#capText {{ color: #8a5a00; font-size: 13px; }}
QLabel#errText {{ color: #8a1a11; font-size: 13px; }}
QPushButton {{ background: #ececf1; color: {TEXT}; border: none; border-radius: 10px; padding: 8px 18px; font-size: 13px; font-weight: 500; }}
QPushButton:hover {{ background: #e2e2e8; }}
QPushButton:pressed {{ background: #d6d6dc; }}
QPushButton:disabled {{ color: #b0b0b5; background: #f2f2f4; }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0a84ff, stop:1 #0060df); color: #ffffff; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1a8cff, stop:1 #0069e8); }}
QPushButton#primary:pressed {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0060df, stop:1 #0050c0); }}
QPushButton#warn {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffb340, stop:1 #ff9500); color: #ffffff; }}
QPushButton#warn:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffbd55, stop:1 #ff9f1a); }}
QPushButton#toolbtn {{ background: {CARD}; border: 1px solid #dcdce1; border-radius: 10px; padding: 8px 16px; }}
QPushButton#toolbtn:hover {{ background: #f5f5f7; border-color: #c7c7cc; }}
QPushButton#toolbtn:pressed {{ background: #ececef; }}
QPushButton#iconbtn {{ background: transparent; border-radius: 8px; padding: 0; }}
QPushButton#iconbtn:hover {{ background: rgba(0, 0, 0, 20); }}
QComboBox {{ background: {CARD}; border: 1px solid #dcdce1; border-radius: 10px; padding: 8px 12px; }}
QComboBox:hover {{ border-color: #b8b8be; }}
QComboBox:focus {{ border: 2px solid {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; selection-background-color: #d8e9ff; selection-color: {TEXT}; outline: none; padding: 6px; }}
QPlainTextEdit, QLineEdit {{ background: #f5f5f7; border: 1px solid #e2e2e7; border-radius: 10px; padding: 8px 10px; selection-background-color: #b8d8ff; }}
QPlainTextEdit:focus, QLineEdit:focus {{ border: 2px solid #4da3ff; background: {CARD}; }}
QTableWidget {{ background: transparent; border: none; alternate-background-color: #fafafc; }}
QTableWidget::item {{ padding: 6px 14px; border-bottom: 1px solid #f2f2f5; }}
QTableWidget::item:selected {{ background: #d8e9ff; color: {TEXT}; }}
QTableWidget::item:hover {{ background: #f0f4fb; }}
QHeaderView::section {{ background: transparent; border: none; color: #8e8e93; font-size: 11px; font-weight: 600; padding: 8px 14px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(0, 0, 0, 40); border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(0, 0, 0, 70); }}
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


# ---------- 自绘图标字形（24x24 坐标系，白色） ----------
def _paint_glyph(painter: QPainter, glyph: str, size: int, color: Optional[QColor] = None) -> None:
    """在 size x size 的画布中央绘制白色图标字形。"""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / 24.0, size / 24.0)
    white = color if color is not None else QColor("#ffffff")
    pen = QPen(white, 2.1)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(white)
    if glyph == "bolt":
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(13, 2), QPointF(6, 14), QPointF(11, 14),
                    QPointF(9, 22), QPointF(18, 9), QPointF(13, 9),
                ]
            )
        )
    elif glyph == "bubble":
        painter.drawRoundedRect(QRectF(3, 4, 18, 13.5), 5, 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawPolygon(QPolygonF([QPointF(6.5, 15.5), QPointF(5, 20.5), QPointF(11, 15.8)]))
    elif glyph == "bag":
        painter.drawRoundedRect(QRectF(5, 8, 14, 11), 3, 3)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(8, 3.5, 8, 6.5), 180 * 16, 180 * 16)
        painter.drawLine(QPointF(8, 6.7), QPointF(8, 8.6))
        painter.drawLine(QPointF(16, 6.7), QPointF(16, 8.6))
    elif glyph == "folder":
        path = QPainterPath()
        path.moveTo(3, 6.5)
        path.lineTo(9.5, 6.5)
        path.lineTo(11.5, 8.5)
        path.lineTo(21, 8.5)
        path.lineTo(21, 17.5)
        path.lineTo(3, 17.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif glyph == "list":
        painter.drawRoundedRect(QRectF(5, 5, 14, 3), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(5, 11, 14, 3), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(5, 17, 9.5, 3), 1.5, 1.5)
    elif glyph == "clock":
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(4.5, 4.5, 15, 15))
        painter.drawLine(QPointF(12, 12), QPointF(12, 7.5))
        painter.drawLine(QPointF(12, 12), QPointF(15.2, 13.2))
    elif glyph == "chip":
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(5, 5, 14, 14), 3, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawRoundedRect(QRectF(9.2, 9.2, 5.6, 5.6), 1.2, 1.2)
        pin_pen = QPen(white, 1.6)
        pin_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pin_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for x1, y1, x2, y2 in (
            (9.2, 5, 9.2, 3), (14.8, 5, 14.8, 3),
            (9.2, 19, 9.2, 21), (14.8, 19, 14.8, 21),
            (5, 9.2, 3, 9.2), (5, 14.8, 3, 14.8),
            (19, 9.2, 21, 9.2), (19, 14.8, 21, 14.8),
        ):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif glyph == "key":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawEllipse(QPointF(7.5, 12.3), 3.4, 3.4)
        painter.drawRoundedRect(QRectF(10.2, 11, 10.8, 2.6), 1, 1)
        painter.drawRoundedRect(QRectF(16.8, 13.6, 2.2, 3.2), 0.8, 0.8)
        painter.drawRoundedRect(QRectF(13, 13.6, 2.2, 3.2), 0.8, 0.8)
    elif glyph == "user":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawEllipse(QPointF(12, 8.6), 3.5, 3.5)
        painter.drawEllipse(QRectF(5.5, 13.2, 13, 8.2))
    elif glyph == "shield":
        path = QPainterPath()
        path.moveTo(12, 3)
        path.lineTo(19, 6)
        path.lineTo(19, 12.2)
        path.cubicTo(19, 16.8, 15.8, 19.6, 12, 21.2)
        path.cubicTo(8.2, 19.6, 5, 16.8, 5, 12.2)
        path.lineTo(5, 6)
        path.closeSubpath()
        painter.drawPath(path)
    elif glyph == "server":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawRoundedRect(QRectF(4, 5, 16, 3.8), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(4, 10.1, 16, 3.8), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(4, 15.2, 16, 3.8), 1.5, 1.5)
    elif glyph == "refresh":
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(5, 5, 14, 14), 30 * 16, 300 * 16)
        end_x, end_y = 12 + 7 * 0.866, 12 - 7 * 0.5
        painter.drawLine(QPointF(end_x, end_y), QPointF(end_x - 2.3, end_y + 0.4))
        painter.drawLine(QPointF(end_x, end_y), QPointF(end_x - 0.5, end_y - 2.1))
    elif glyph == "send":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(4, 12.5), QPointF(20, 4),
                    QPointF(16, 20), QPointF(12, 13.5),
                ]
            )
        )
    elif glyph == "check":
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(
            QPolygonF([QPointF(5, 12.5), QPointF(10.5, 17.5), QPointF(19, 6.5)])
        )
    elif glyph == "wave":
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(3.5, 6.5, 17, 17), 210 * 16, 120 * 16)
        painter.drawArc(QRectF(6.5, 9.5, 11, 11), 210 * 16, 120 * 16)
        painter.drawArc(QRectF(9.5, 12.5, 5, 5), 210 * 16, 120 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.drawEllipse(QPointF(12, 17.5), 1.8, 1.8)
    else:
        font = QFont()
        font.setPixelSize(18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, 24, 24), Qt.AlignmentFlag.AlignCenter, glyph)
    painter.restore()

_glyph_bbox_cache: Dict[str, QRectF] = {}


def _glyph_bbox(glyph: str) -> QRectF:
    """测量字形实际墨迹范围（24x24 坐标系，含描边），用于光学居中。"""
    cached = _glyph_bbox_cache.get(glyph)
    if cached is not None:
        return cached
    size = 96
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / 24.0, size / 24.0)
    _paint_glyph(painter, glyph, 24)
    painter.end()
    min_x, min_y, max_x, max_y = size, size, -1, -1
    for y in range(size):
        for x in range(size):
            if QColor(image.pixel(x, y)).alpha() > 10:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    if max_x < 0:
        bbox = QRectF(0, 0, 24, 24)
    else:
        bbox = QRectF(
            min_x / 4.0, min_y / 4.0,
            (max_x - min_x + 1) / 4.0, (max_y - min_y + 1) / 4.0,
        )
    _glyph_bbox_cache[glyph] = bbox
    return bbox


def _draw_centered_glyph(painter: QPainter, glyph: str, size: int, color: Optional[QColor] = None) -> None:
    """按字形实际墨迹居中绘制（修正视觉偏移，logo 居中）。"""
    bbox = _glyph_bbox(glyph)
    scale = size / 24.0
    dx = size / 2.0 - (bbox.x() + bbox.width() / 2.0) * scale
    dy = size / 2.0 - (bbox.y() + bbox.height() / 2.0) * scale
    painter.save()
    painter.translate(dx, dy)
    _paint_glyph(painter, glyph, size, color)
    painter.restore()


# ---------- 彩色图标徽章 ----------
class IconBadge(QWidget):
    """圆角色块 + 白色字形，用于侧边栏与指标磁贴。"""

    def __init__(self, glyph: str, color: str, size: int = 30, radius: int = 8) -> None:
        super().__init__()
        self._glyph = glyph
        self._color = QColor(color)
        self._radius = radius
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0, self._color.lighter(120))
        grad.setColorAt(1, self._color.darker(112))
        painter.setBrush(grad)
        painter.drawRoundedRect(self.rect(), self._radius, self._radius)
        painter.save()
        painter.translate((self.width() - 22) / 2, (self.height() - 22) / 2)
        _draw_centered_glyph(painter, self._glyph, 22)
        painter.restore()
        painter.end()


class AppIcon(QWidget):
    """品牌应用图标：蓝色渐变圆角块 + 气泡字形。"""

    def __init__(self, size: int = 36) -> None:
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0, QColor("#5ac8fa"))
        gradient.setColorAt(1, QColor("#0071e3"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(self.rect(), 10, 10)
        painter.save()
        painter.translate((self.width() - 24) / 2, (self.height() - 24) / 2)
        _draw_centered_glyph(painter, "bubble", 24)
        painter.restore()
        painter.end()


# ---------- 侧边栏导航按钮（自绘） ----------
class NavButton(QPushButton):
    def __init__(self, glyph: str, color: str, text: str) -> None:
        super().__init__()
        self._glyph = glyph
        self._chip_color = QColor(color)
        self._text = text
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        checked = self.isChecked()
        hover = self.underMouse()
        if checked:
            painter.setPen(Qt.PenStyle.NoPen)
            grad = QLinearGradient(0, 0, 0, self.height())
            if self.isDown():
                grad.setColorAt(0, QColor("#0060df"))
                grad.setColorAt(1, QColor("#0048b0"))
            else:
                grad.setColorAt(0, QColor("#0a84ff"))
                grad.setColorAt(1, QColor("#0060df"))
            painter.setBrush(grad)
            painter.drawRoundedRect(self.rect(), 10, 10)
        elif hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 18))
            painter.drawRoundedRect(self.rect(), 10, 10)

        chip_size = 22
        chip_rect = QRectF(9, (self.height() - chip_size) / 2, chip_size, chip_size)
        chip_color = QColor("#ffffff") if checked else self._chip_color
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(chip_color)
        painter.drawRoundedRect(chip_rect, 6, 6)
        painter.save()
        painter.translate(chip_rect.topLeft())
        _draw_centered_glyph(painter, self._glyph, chip_size, color=self._chip_color if checked else None)
        painter.restore()

        font = QFont(self.font())
        font.setPointSizeF(13)
        font.setWeight(QFont.Weight.DemiBold if checked else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff") if checked else QColor("#3a3a3c"))
        painter.drawText(
            QRectF(40, 0, self.width() - 46, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._text,
        )
        painter.end()


# ---------- iOS 开关 ----------
class Switch(QAbstractButton):
    """iOS 风格开关：灰色轨道 + 白色滑块，选中时绿色轨道，带滑动动画。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(48, 29)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos = 2.5
        self._anim = QPropertyAnimation(self, b"_pos", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, value: float) -> None:
        self._pos = value
        self.update()

    pos = Property(float, _get_pos, _set_pos)

    def setChecked(self, checked: bool) -> None:
        super().setChecked(checked)
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        knob = self.height() - 5
        self._anim.setEndValue(self.width() - knob - 2.5 if checked else 2.5)
        self._anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        w, h = self.width(), self.height()
        if self.isChecked():
            grad = QLinearGradient(0, 0, 0, h)
            grad.setColorAt(0, QColor("#3ed968"))
            grad.setColorAt(1, QColor("#28b64f"))
            painter.setBrush(grad)
        else:
            painter.setBrush(QColor("#e9e9eb"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        knob = h - 5
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(self._pos, 2.5, knob, knob))
        painter.setPen(QPen(QColor(0, 0, 0, 26), 0.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(self._pos, 2.5, knob, knob))
        painter.end()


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
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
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

    @Slot(str)
    def fetch_all(self, account_id: str = "") -> None:
        try:
            self.data_loaded.emit(self._api.fetch_all(account_id=account_id or None))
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


# ---------- 通用：卡片阴影 ----------
def _rgba(hex_color: str, alpha: int) -> str:
    """#RRGGBB 转 rgba 字符串（QSS 透明背景用）。"""
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def _card_shadow(widget: QWidget, blur: int = 26, dy: int = 3, alpha: int = 34) -> QGraphicsDropShadowEffect:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(15, 15, 30, alpha))
    widget.setGraphicsEffect(effect)
    return effect

# ---------- 状态页 ----------
class StatPage(QWidget):
    TILE_SPECS = [
        ("通道阶段", "bolt", ACCENT),
        ("重连次数", "refresh", ORANGE),
        ("订单同步", "bag", GREEN),
        ("运行时长", "clock", INDIGO),
        ("LLM 模型", "chip", PURPLE),
        ("Cookie", "key", "#ff9f0a"),
        ("账号 UID", "user", TEAL),
        ("风控", "shield", RED),
    ]

    def __init__(self, retry_cb: Callable[[], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.captcha_url = ""
        self._tiles: Dict[str, QLabel] = {}
        self._hero_values: Dict[str, QLabel] = {}
        self._pills: Dict[str, QWidget] = {}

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
        captcha_row.setSpacing(12)
        warn_badge = QLabel("⚠")
        warn_badge.setFixedSize(28, 28)
        warn_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        warn_badge.setStyleSheet(
            "background: #ffd60a; color: #ffffff; border-radius: 14px; font-size: 15px;"
        )
        self.captcha_text = QLabel("消息通道被风控，需人工过滑块。可点击右侧按钮打开滑块页，或运行「过滑块.bat」。")
        self.captcha_text.setObjectName("capText")
        self.captcha_text.setWordWrap(True)
        self.captcha_btn = QPushButton("打开滑块页")
        self.captcha_btn.setObjectName("warn")
        self.captcha_btn.clicked.connect(self._open_captcha)
        captcha_row.addWidget(warn_badge)
        captcha_row.addWidget(self.captcha_text, 1)
        captcha_row.addWidget(self.captcha_btn)
        layout.addWidget(self.captcha_card)

        # 连接失败卡片
        self.error_card = QFrame()
        self.error_card.setObjectName("error")
        self.error_card.setVisible(False)
        error_row = QHBoxLayout(self.error_card)
        error_row.setContentsMargins(16, 12, 16, 12)
        error_row.setSpacing(12)
        err_badge = QLabel("!")
        err_badge.setFixedSize(28, 28)
        err_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        err_badge.setStyleSheet(
            "background: #ff453a; color: #ffffff; border-radius: 14px; font-size: 15px; font-weight: 600;"
        )
        self.error_text = QLabel("")
        self.error_text.setObjectName("errText")
        self.error_text.setWordWrap(True)
        retry_btn = QPushButton("重试")
        retry_btn.clicked.connect(retry_cb)
        error_row.addWidget(err_badge)
        error_row.addWidget(self.error_text, 1)
        error_row.addWidget(retry_btn)
        layout.addWidget(self.error_card)

        # Hero 卡片：通道状态 + 核心指标
        hero = QFrame()
        hero.setObjectName("hero")
        _card_shadow(hero)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 20, 22, 20)
        hero_layout.setSpacing(20)

        left = QHBoxLayout()
        left.setSpacing(14)
        self.phase_badge = IconBadge("bolt", ACCENT, 46, 13)
        left.addWidget(self.phase_badge)
        phase_col = QVBoxLayout()
        phase_col.setSpacing(2)
        phase_label = QLabel("消息通道")
        phase_label.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {TEXT};")
        self.phase_value = QLabel("—")
        self.phase_value.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_2};")
        phase_col.addWidget(phase_label)
        phase_col.addWidget(self.phase_value)
        self.hero_account = QLabel("当前账号：—")
        self.hero_account.setStyleSheet(
            f"background: #e8f1ff; color: {ACCENT}; border-radius: 9px;"
            "padding: 4px 12px; font-size: 12px; font-weight: 600;"
        )
        phase_col.addWidget(self.hero_account)
        left.addLayout(phase_col)
        hero_layout.addLayout(left)

        # LLM / Cookie 状态胶囊
        pill_row = QHBoxLayout()
        pill_row.setSpacing(8)
        for key, text in (("llm", "LLM 模型"), ("cookie", "Cookie")):
            pill = self._make_pill(text)
            self._pills[key] = pill
            pill_row.addWidget(pill)
        pill_row.addStretch(1)
        hero_layout.addLayout(pill_row)

        hero_layout.addStretch(1)

        for index, (label, key) in enumerate(
            (("运行时长", "uptime"), ("订单同步", "synced"), ("重连次数", "reconnect"))
        ):
            if index:
                hairline = QFrame()
                hairline.setObjectName("hairline")
                hairline.setFixedWidth(1)
                hairline.setFixedHeight(44)
                hero_layout.addWidget(hairline)
            col = QVBoxLayout()
            col.setSpacing(3)
            cap = QLabel(label)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {TEXT};")
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
            col.addWidget(cap)
            col.addWidget(value)
            hero_layout.addLayout(col)
            self._hero_values[key] = value

        layout.addWidget(hero)

        # 指标磁贴网格
        card = QFrame()
        card.setObjectName("card")
        grid = QGridLayout(card)
        grid.setContentsMargins(14, 14, 14, 14)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        for index, (key, glyph, color) in enumerate(self.TILE_SPECS):
            tile = QFrame()
            tile.setObjectName("tile")
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(12, 14, 12, 14)
            tile_layout.setSpacing(3)
            badge_row = QHBoxLayout()
            badge_row.addStretch(1)
            badge_row.addWidget(IconBadge(glyph, color, 30, 9))
            badge_row.addStretch(1)
            title = QLabel(key)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {TEXT};")
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {TEXT_2};")
            tile_layout.addLayout(badge_row)
            tile_layout.addWidget(title)
            tile_layout.addWidget(value)
            grid.addWidget(tile, index // 4, index % 4)
            self._tiles[key] = value
        card.setMinimumHeight(230)
        layout.addWidget(card, 1)

    def _make_pill(self, text: str) -> QWidget:
        pill = QWidget()
        row = QHBoxLayout(pill)
        row.setContentsMargins(10, 4, 12, 4)
        row.setSpacing(6)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {TEXT_2}; font-size: 9px;")
        label = QLabel(text)
        label.setStyleSheet(f"color: #3a3a3c; font-size: 12px;")
        row.addWidget(dot)
        row.addWidget(label)
        pill.setStyleSheet("background: #f0f0f3; border-radius: 8px;")
        pill._dot = dot  # type: ignore[attr-defined]
        return pill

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
        label.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {color or TEXT_2};")

    def _set_pill(self, key: str, text: str, ok: bool) -> None:
        pill = self._pills.get(key)
        if pill is None:
            return
        dot = getattr(pill, "_dot", None)
        if dot is not None:
            dot.setStyleSheet(f"color: {GREEN if ok else TEXT_2}; font-size: 9px;")
        for child in pill.findChildren(QLabel):
            if child is not dot:
                child.setText(text)
    def set_current_account(self, name: str) -> None:
        self.hero_account.setText("当前账号：" + (name or "—"))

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
        self.phase_value.setText(phase_text)
        self.phase_value.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {phase_color};")
        self.phase_badge.set_color(phase_color)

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

        self._set_pill("llm", "LLM 可用" if llm else "LLM 未配置", llm)
        self._set_pill("cookie", "Cookie 已配置" if cookie else "Cookie 未配置", cookie)

        for key, label in (
            ("uptime", self._hero_values.get("uptime")),
            ("synced", self._hero_values.get("synced")),
            ("reconnect", self._hero_values.get("reconnect")),
        ):
            if label is None:
                continue
            if key == "uptime":
                label.setText(_fmt_uptime(status.get("uptime_sec", 0)))
            elif key == "synced":
                label.setText(f"{status.get('total_synced', 0)} 单")
            else:
                label.setText(str(status.get("reconnect_count", 0)))

        self.captcha_card.setVisible(bool(captcha_url))
        self.error_card.setVisible(False)

    def show_error(self, message: str) -> None:
        self.captcha_card.setVisible(False)
        self.error_text.setText(f"无法连接本地服务（JSON API 不可达）：{message}")
        self.error_card.setVisible(True)


# ---------- 表格页（会话 / 订单 / 项目 / 审计） ----------
# ---------- 账号管理 ----------
_ACCOUNT_COLORS = [ACCENT, GREEN, ORANGE, INDIGO, PURPLE, TEAL]


class AccountsPage(QWidget):
    """账号管理页：卡片网格 + 添加/编辑/删除/上传知识库。"""

    changed = Signal()

    def __init__(self, api: PanelApi, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._api = api
        self._accounts: List[dict] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(14)
        head_col = QVBoxLayout()
        head_col.setSpacing(3)
        title = QLabel("账号管理")
        title.setObjectName("pageTitle")
        sub = QLabel("配置 Cookie 与知识库，多账号自由切换")
        sub.setObjectName("pageSub")
        head_col.addWidget(title)
        head_col.addWidget(sub)
        head.addLayout(head_col)
        head.addStretch(1)
        add_btn = QPushButton("＋ 添加账号")
        add_btn.setObjectName("primary")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setFixedHeight(36)
        add_btn.clicked.connect(self._open_edit_dialog)
        head.addWidget(add_btn)
        layout.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(2, 2, 2, 6)
        self._grid.setSpacing(16)
        self._scroll.setWidget(self._grid_host)
        layout.addWidget(self._scroll, 1)

    def refresh(self) -> None:
        try:
            self._accounts = self._api.list_accounts() or []
        except Exception:
            self._accounts = []
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if not self._accounts:
            self._grid.addWidget(self._build_empty(), 0, 0, 1, 2)
            for col in range(2):
                self._grid.setColumnStretch(col, 1)
            self._grid.setRowStretch(1, 1)
            return
        for i, acc in enumerate(self._accounts):
            self._grid.addWidget(self._build_card(acc), i // 2, i % 2)
        for col in range(2):
            self._grid.setColumnStretch(col, 1)
        self._grid.setRowStretch((len(self._accounts) + 1) // 2, 1)

    def _build_empty(self) -> QFrame:
        box = QFrame()
        box.setMinimumHeight(280)
        box.setStyleSheet(
            "QFrame{background:transparent;border:1px dashed #d3d3da;border-radius:18px;}"
        )
        lay = QVBoxLayout(box)
        lay.setContentsMargins(24, 40, 24, 40)
        lay.setSpacing(12)
        lay.addStretch(1)
        icon_row = QHBoxLayout()
        icon_row.addStretch(1)
        icon_row.addWidget(IconBadge("user", "#b9b9c0", 56, 16))
        icon_row.addStretch(1)
        lay.addLayout(icon_row)
        t1 = QLabel("还没有账号")
        t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t1.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {TEXT}; background: transparent;")
        lay.addWidget(t1)
        t2 = QLabel("添加第一个账号，即可开始监听订单与自动回复")
        t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t2.setStyleSheet(f"font-size: 12px; color: {TEXT_2}; background: transparent;")
        lay.addWidget(t2)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn = QPushButton("＋ 添加第一个账号")
        btn.setObjectName("primary")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(34)
        btn.clicked.connect(self._open_edit_dialog)
        btn_row.addWidget(btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        lay.addStretch(1)
        return box

    def _build_card(self, acc: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(20, 40, 90, 26))
        card.setGraphicsEffect(shadow)
        card.setStyleSheet(
            "QFrame#card{background:#ffffff;border:1px solid #e8e8ec;border-radius:16px;}"
            "QFrame#card:hover{border:1px solid #b9d4ff;}"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(12)
        aid = acc.get("account_id", "")
        badge = IconBadge((acc.get("name") or "?")[:1],
                          _ACCOUNT_COLORS[sum(ord(ch) for ch in aid) % len(_ACCOUNT_COLORS)], 42, 12)
        top.addWidget(badge)
        info = QVBoxLayout()
        info.setSpacing(2)
        nm = QLabel(acc.get("name", aid))
        nm.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {TEXT};")
        uid = QLabel("UID " + (acc.get("unb") or aid))
        uid.setStyleSheet(f"font-size: 11px; color: {TEXT_2};")
        info.addWidget(nm)
        info.addWidget(uid)
        top.addLayout(info)
        top.addStretch(1)
        phase = acc.get("ws_phase", "stopped")
        phase_map = {
            "registered": ("在线", GREEN),
            "connecting": ("连接中", ORANGE),
            "reconnecting": ("重连中", ORANGE),
            "unregistered": ("未注册", ORANGE),
            "disconnected": ("已断开", RED),
            "stopped": ("已停止", TEXT_2),
        }
        phase_text, phase_color = phase_map.get(phase, (phase, TEXT_2))
        pill = QFrame()
        pill.setStyleSheet(
            f"QFrame{{background:{_rgba(phase_color, 26)};border:none;border-radius:10px;}}"
        )
        pill_lay = QHBoxLayout(pill)
        pill_lay.setContentsMargins(10, 3, 10, 3)
        pill_lay.setSpacing(5)
        pdot = QFrame()
        pdot.setFixedSize(6, 6)
        pdot.setStyleSheet(f"QFrame{{background:{phase_color};border:none;border-radius:3px;}}")
        pill_lay.addWidget(pdot)
        pl = QLabel(phase_text)
        pl.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {phase_color}; background: transparent;")
        pill_lay.addWidget(pl)
        top.addWidget(pill)
        lay.addLayout(top)

        line = QFrame()
        line.setObjectName("hairline")
        line.setFixedHeight(1)
        lay.addSpacing(12)
        lay.addWidget(line)
        lay.addSpacing(10)

        ck_ok = bool(acc.get("cookie_ready"))
        ck_text = "已配置" if ck_ok else "未配置 · 点编辑粘贴 Cookie"
        lay.addLayout(self._info_row("Cookie", ck_text, GREEN if ck_ok else RED, GREEN if ck_ok else RED))
        lay.addSpacing(6)
        kb_text = acc.get("kb_name") or "未上传知识库"
        kb_ok = bool(acc.get("kb_ready"))
        lay.addLayout(self._info_row("知识库", kb_text, TEXT if kb_ok else TEXT_2, GREEN if kb_ok else "#c7c7cc"))
        lay.addSpacing(12)

        row3 = QHBoxLayout()
        row3.setSpacing(8)
        on_lbl = QLabel("在线")
        on_lbl.setStyleSheet(f"font-size: 12px; color: {TEXT_2}; background: transparent;")
        on_ck = Switch()
        on_ck.setChecked(bool(acc.get("enabled")))
        on_ck.toggled.connect(lambda checked, a=acc: self._toggle_enabled(a, checked))
        rep_lbl = QLabel("自动回复")
        rep_lbl.setStyleSheet(f"font-size: 12px; color: {TEXT_2}; background: transparent;")
        rep_ck = Switch()
        rep_ck.setChecked(bool(acc.get("auto_reply")))
        rep_ck.setEnabled(kb_ok)
        rep_ck.toggled.connect(lambda checked, a=acc: self._toggle_auto_reply(a, checked))
        row3.addWidget(on_lbl)
        row3.addWidget(on_ck)
        row3.addSpacing(16)
        row3.addWidget(rep_lbl)
        row3.addWidget(rep_ck)
        row3.addStretch(1)
        edit_btn = QPushButton("编辑")
        edit_btn.setObjectName("toolbtn")
        edit_btn.setFixedHeight(30)
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.setStyleSheet(
            edit_btn.styleSheet() + "QPushButton{padding:3px 14px;font-size:12px;font-weight:600;}"
        )
        edit_btn.clicked.connect(lambda: self._open_edit_dialog(acc))
        del_btn = QPushButton("删除")
        del_btn.setObjectName("toolbtn")
        del_btn.setFixedHeight(30)
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.setStyleSheet(
            del_btn.styleSheet() +
            f"QPushButton{{padding:3px 14px;font-size:12px;font-weight:600;color:{RED};}}"
            f"QPushButton:hover{{background:#fff0ef;border-color:#ffc7c2;}}"
        )
        del_btn.clicked.connect(lambda: self._delete(acc))
        row3.addWidget(edit_btn)
        row3.addWidget(del_btn)
        lay.addLayout(row3)
        return card

    def _info_row(self, label: str, value: str, color: str, dot_color: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        d = QFrame()
        d.setFixedSize(5, 5)
        d.setStyleSheet(f"QFrame{{background:{dot_color};border:none;border-radius:2.5px;}}")
        row.addWidget(d)
        key = QLabel(label)
        key.setFixedWidth(52)
        key.setStyleSheet(f"font-size: 12px; color: {TEXT_2}; background: transparent;")
        val = QLabel(value)
        val.setStyleSheet(f"font-size: 12px; color: {color}; background: transparent;")
        val.setWordWrap(True)
        row.addWidget(key)
        row.addWidget(val, 1)
        return row

    def _toggle_enabled(self, acc: dict, state: int) -> None:
        try:
            self._api.update_account(acc["account_id"], enabled=bool(state))
        except Exception:
            pass
        self.refresh()
        self.changed.emit()

    def _toggle_auto_reply(self, acc: dict, state: int) -> None:
        try:
            self._api.update_account(acc["account_id"], auto_reply=bool(state))
        except Exception:
            pass
        self.refresh()
        self.changed.emit()

    def _delete(self, acc: dict) -> None:
        name = acc.get("name", "")
        msg = "确定删除“" + name + "”？历史会话与订单数据保留，但不再展示。"
        dlg = ConfirmDialog("删除账号", msg, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                self._api.delete_account(acc["account_id"])
            except Exception:
                pass
            self.refresh()
            self.changed.emit()

    def _open_edit_dialog(self, acc: Optional[dict] = None) -> None:
        dlg = AccountDialog(self._api, self, acc)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.changed.emit()


class ConfirmDialog(QDialog):
    """苹果风确认/提示对话框：白底圆角 + 主负按钮。"""

    def __init__(
        self,
        title: str,
        text: str,
        confirm_text: str = "删除",
        danger: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("dialogRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QDialog{background:#ffffff;}")
        self.setWindowTitle(title)
        self.setFixedWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        t = QLabel(title)
        t.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {TEXT};")
        m = QLabel(text)
        m.setStyleSheet(f"font-size: 13px; color: {TEXT_2};")
        m.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(m)
        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("toolbtn")
        cancel.setFixedHeight(32)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(confirm_text)
        ok.setFixedHeight(32)
        if danger:
            ok.setStyleSheet(
                "QPushButton{background:#ff3b30;color:#ffffff;border:none;border-radius:10px;"
                "padding:6px 20px;font-size:13px;font-weight:600;}"
                "QPushButton:hover{background:#ff5145;}"
                "QPushButton:pressed{background:#e6352b;}"
            )
        else:
            ok.setStyleSheet(
                "QPushButton{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #0a84ff,stop:1 #0060df);"
                "color:#ffffff;border:none;border-radius:10px;padding:6px 20px;font-size:13px;font-weight:600;}"
                "QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1a8cff,stop:1 #0069e8);}"
            )
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)


class AccountDialog(QDialog):
    """新增/编辑账号：名称、cookie、上传文档。"""

    def __init__(self, api: PanelApi, parent=None, account: Optional[dict] = None):
        super().__init__(parent)
        self._api = api
        self._account = account or {}
        self._pending_kb = None
        editing = bool(account)
        self.setObjectName("dialogRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QDialog{background:#ffffff;}")
        self.setWindowTitle("添加账号" if not editing else "编辑账号")
        self.setFixedWidth(500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(IconBadge("user", ACCENT, 42, 12))
        head_col = QVBoxLayout()
        head_col.setSpacing(2)
        ht = QLabel("添加账号" if not editing else "编辑账号")
        ht.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {TEXT};")
        hs = QLabel("配置 Cookie 与知识库，完成后即可监听订单与自动回复")
        hs.setStyleSheet(f"font-size: 11px; color: {TEXT_2};")
        head_col.addWidget(ht)
        head_col.addWidget(hs)
        head.addLayout(head_col)
        head.addStretch(1)
        lay.addLayout(head)
        lay.addSpacing(14)

        lay.addWidget(self._field_label("昵称"))
        self._name = QLineEdit(account.get("name", "") if account else "")
        self._name.setPlaceholderText("账号昵称（如：主号 / 小号）")
        self._name.setFixedHeight(38)
        lay.addWidget(self._name)
        lay.addSpacing(10)

        lay.addWidget(self._field_label("Cookie"))
        self._cookie = QPlainTextEdit("")
        if editing:
            self._cookie.setPlaceholderText("留空保持原 Cookie 不变；更换则粘贴新 Cookie")
        else:
            self._cookie.setPlaceholderText("粘贴完整 Cookie（含 unb= 与 _m_h5_tk=）")
        self._cookie.setFixedHeight(112)
        self._cookie.setStyleSheet(
            self._cookie.styleSheet() +
            "QPlainTextEdit{font-family:'Cascadia Mono','Consolas',monospace;font-size:12px;}"
        )
        lay.addWidget(self._cookie)
        if editing and account.get("masked_cookie"):
            tip = QFrame()
            tip.setStyleSheet(f"QFrame{{background:{_rgba(ACCENT, 10)};border:none;border-radius:10px;}}")
            tip_lay = QHBoxLayout(tip)
            tip_lay.setContentsMargins(12, 8, 12, 8)
            tip_lay.setSpacing(8)
            tdot = QFrame()
            tdot.setFixedSize(6, 6)
            tdot.setStyleSheet(f"QFrame{{background:{GREEN};border:none;border-radius:3px;}}")
            tip_lay.addWidget(tdot)
            tip_text = QLabel("当前已配置：" + account["masked_cookie"])
            tip_text.setStyleSheet(f"font-size: 11px; color: {TEXT_2}; background: transparent;")
            tip_text.setWordWrap(True)
            tip_lay.addWidget(tip_text, 1)
            lay.addWidget(tip)
        lay.addSpacing(10)

        kb_group = QFrame()
        kb_group.setStyleSheet(
            f"QFrame{{background:{BG};border:1px solid #ececf0;border-radius:12px;}}"
        )
        kb_lay = QVBoxLayout(kb_group)
        kb_lay.setContentsMargins(14, 12, 14, 12)
        kb_lay.setSpacing(8)
        kb_title = QLabel("知识库")
        kb_title.setStyleSheet(f"font-size: 11px; color: #8e8e93; font-weight: 600; background: transparent;")
        kb_lay.addWidget(kb_title)
        kb_mid = QHBoxLayout()
        kb_mid.setSpacing(10)
        kb_btn = QPushButton("选择文档")
        kb_btn.setObjectName("toolbtn")
        kb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        kb_btn.clicked.connect(self._pick_kb)
        kb_mid.addWidget(kb_btn)
        kb_hint = QLabel("支持 txt / docx / pdf")
        kb_hint.setStyleSheet(f"font-size: 11px; color: {TEXT_2}; background: transparent;")
        kb_mid.addWidget(kb_hint)
        kb_mid.addStretch(1)
        kb_lay.addLayout(kb_mid)
        kb_text = self._account.get("kb_name") or "未上传"
        self._kb_label = QLabel(kb_text)
        self._kb_label.setStyleSheet(
            f"font-size: 12px; color: {TEXT if self._account.get('kb_name') else TEXT_2}; background: transparent;"
        )
        self._kb_label.setWordWrap(True)
        kb_lay.addWidget(self._kb_label)
        lay.addWidget(kb_group)
        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("toolbtn")
        cancel.setFixedHeight(34)
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存")
        save.setObjectName("primary")
        save.setFixedHeight(34)
        save.setStyleSheet(save.styleSheet() + "QPushButton{padding:6px 26px;font-weight:600;}")
        save.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _field_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"font-size: 11px; color: #8e8e93; font-weight: 600;")
        return lbl

    def _pick_kb(self) -> None:
        from pathlib import Path

        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self, "选择知识库文档", "", "文档 (*.txt *.docx *.pdf)"
        )
        if not path:
            return
        with open(path, "rb") as fh:
            self._pending_kb = (Path(path).name, fh.read())
        self._kb_label.setText("待上传：" + Path(path).name)
        self._kb_label.setStyleSheet(f"font-size: 12px; color: {ACCENT}; background: transparent;")

    def _save(self) -> None:
        name = self._name.text().strip()
        cookie = self._cookie.toPlainText().strip()
        if not name:
            dlg = ConfirmDialog("提示", "昵称不能为空", "知道了", False, self)
            dlg.exec()
            return
        if self._account:
            fields = {"name": name}
            if cookie:
                fields["cookie"] = cookie
            self._api.update_account(self._account["account_id"], **fields)
            aid = self._account["account_id"]
        else:
            if not cookie:
                dlg = ConfirmDialog("提示", "新增账号必须填写 Cookie", "知道了", False, self)
                dlg.exec()
                return
            created = self._api.create_account(name, cookie, enabled=True)
            aid = created["account_id"]
        if self._pending_kb:
            fname, data = self._pending_kb
            self._api.upload_kb(aid, fname, data)
        self.accept()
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
        self._base_subtitle = subtitle

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("pageSub")
        title_col.addWidget(title_label)
        title_col.addWidget(self.subtitle_label)
        header.addLayout(title_col)
        header.addStretch(1)
        self.toolbar = QHBoxLayout()
        self.toolbar.setSpacing(8)
        header.addLayout(self.toolbar)
        layout.addLayout(header)

        card = QFrame()
        card.setObjectName("card")
        _card_shadow(card)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(4, 4, 4, 4)
        card_layout.setSpacing(0)

        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setWordWrap(False)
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

        self.empty_label = QLabel("🗂️  暂无数据")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {TEXT_2}; font-size: 14px; padding: 44px;")
        self.empty_label.setVisible(False)
        card_layout.addWidget(self.empty_label)

        layout.addWidget(card, 1)

    def add_toolbar_widget(self, widget: QWidget) -> None:
        self.toolbar.addWidget(widget)

    def set_account(self, name: str) -> None:
        if name:
            self.subtitle_label.setText(f"{self._base_subtitle} · 当前账号：{name}")
        else:
            self.subtitle_label.setText(self._base_subtitle)

    def set_rows(self, rows: List[Dict[str, Any]]) -> None:
        self.subtitle_label.setText(f"{self._base_subtitle} · 共 {len(rows)} 条")
        self.empty_label.setVisible(not rows)
        self.table.setVisible(bool(rows))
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


# ---------- 手动回复弹窗（无边框 macOS 风格） ----------
class ReplyDialog(QDialog):
    def __init__(
        self,
        conversations: List[Dict[str, Any]],
        default_cid: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("手动回复")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedSize(560, 400)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        root = QFrame()
        root.setObjectName("dialogRoot")
        _card_shadow(root, blur=40, dy=6, alpha=60)
        outer.addWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 20, 24, 22)
        layout.setSpacing(12)

        title_row = QHBoxLayout()
        title = QLabel("手动回复")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        title_row.addWidget(title)
        title_row.addStretch(1)
        close_btn = QPushButton("✕")
        close_btn.setObjectName("iconbtn")
        close_btn.setFixedSize(26, 26)
        close_btn.setToolTip("关闭")
        close_btn.clicked.connect(self.reject)
        title_row.addWidget(close_btn)
        layout.addLayout(title_row)

        combo_cap = QLabel("选择会话")
        combo_cap.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
        layout.addWidget(combo_cap)
        self.combo = QComboBox()
        for conv in conversations:
            peer = conv.get("peer_name") or conv.get("peer_id") or "未知"
            self.combo.addItem(f"{peer}（{conv.get('cid') or ''}）", conv.get("cid") or "")
        if default_cid:
            index = self.combo.findData(default_cid)
            if index >= 0:
                self.combo.setCurrentIndex(index)
        layout.addWidget(self.combo)

        edit_cap = QLabel("回复内容")
        edit_cap.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
        layout.addWidget(edit_cap)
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
        self.setMinimumSize(960, 640)

        self._data: Dict[str, Any] = {}
        self._connected = False
        self._last_error = ""
        self._resize_edge = ""
        self.current_account_id = ""
        self._accounts: List[dict] = []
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

        # Toast 淡入淡出
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._fade_out_toast)

        QShortcut(QKeySequence("F5"), self, activated=self.refresh)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.refresh)

        QApplication.instance().installEventFilter(self)
        self.refresh()

    # ---------- UI 构建 ----------
    def _build_ui(self) -> None:
        self._root = QFrame(self)
        self._root.setObjectName("root")
        self._root_shadow = _card_shadow(self._root, blur=36, dy=8, alpha=60)
        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(14, 14, 14, 14)
        self._outer_layout.setSpacing(0)
        self._outer_layout.addWidget(self._root)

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
        separator.setObjectName("hairline")
        separator.setFixedWidth(1)
        body.addWidget(separator)

        right = QVBoxLayout()
        right.setContentsMargins(30, 12, 30, 12)
        right.setSpacing(10)
        self.stack = QStackedWidget()

        self.stat_page = StatPage(retry_cb=self._retry)
        self.conv_page = TablePage("会话", "最近 50 条会话", ["会话 ID", "对方", "最后消息时间"], _fmt_conv)
        self.orders_page = TablePage("订单", "最近 50 条卖出订单 · 仅统计我作为卖家的订单", ["订单号", "状态", "金额", "商品", "买家"], _fmt_order)
        self.projects_page = TablePage("项目", "最近 50 个项目", ["项目名", "类型", "难度", "报价", "状态", "目录"], _fmt_project)
        self.audit_page = TablePage("审计日志", "最近 100 条审计记录", ["时间", "动作", "详情"], _fmt_audit)

        for page in (self.stat_page, self.conv_page, self.orders_page, self.projects_page, self.audit_page):
            self.stack.addWidget(page)
            refresh_btn = QPushButton("↻ 刷新")
            refresh_btn.setObjectName("toolbtn")
            refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            page.add_toolbar_widget(refresh_btn)
            refresh_btn.clicked.connect(self.refresh)

        reply_btn = QPushButton("手动回复")
        reply_btn.setObjectName("primary")
        reply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reply_btn.clicked.connect(self._open_reply)
        self.conv_page.add_toolbar_widget(reply_btn)

        self.accounts_page = AccountsPage(self._api)
        self.stack.addWidget(self.accounts_page)
        self.accounts_page.changed.connect(self.refresh)

        right.addWidget(self.stack, 1)

        footer_sep = QFrame()
        footer_sep.setObjectName("hairline")
        footer_sep.setFixedHeight(1)
        right.addWidget(footer_sep)
        self.footer_label = QLabel("")
        self.footer_label.setObjectName("footer")
        right.addWidget(self.footer_label)
        body.addLayout(right, 1)

        # Toast 浮层
        self._toast_label = QLabel(self)
        self._toast_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._toast_label.setStyleSheet(
            "background: rgba(42, 42, 46, 0.94); color: #ffffff; border-radius: 9px;"
            "padding: 9px 16px; font-size: 12px;"
        )
        self._toast_label.hide()
        self._toast_effect = QGraphicsOpacityEffect(self._toast_label)
        self._toast_label.setGraphicsEffect(self._toast_effect)
        self._toast_in = QPropertyAnimation(self._toast_effect, b"opacity", self)
        self._toast_in.setDuration(160)
        self._toast_in.setStartValue(0.0)
        self._toast_in.setEndValue(1.0)
        self._toast_in.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._toast_out = QPropertyAnimation(self._toast_effect, b"opacity", self)
        self._toast_out.setDuration(240)
        self._toast_out.setStartValue(1.0)
        self._toast_out.setEndValue(0.0)
        self._toast_out.setEasingCurve(QEasingCurve.Type.InCubic)
        self._toast_out.finished.connect(self._toast_label.hide)

        self._update_root_style()

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(236)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_row.addWidget(AppIcon(36))
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand = QLabel("智能客服")
        brand.setObjectName("brand")
        brand_sub = QLabel("咸鱼毕设 · 本地面板")
        brand_sub.setObjectName("brandSub")
        brand_col.addWidget(brand)
        brand_col.addWidget(brand_sub)
        brand_row.addLayout(brand_col)
        brand_row.addStretch(1)
        layout.addLayout(brand_row)
        layout.addSpacing(18)

        section = QLabel("管理")
        section.setObjectName("sectionLabel")
        layout.addWidget(section)
        layout.addSpacing(2)

        # 账号区
        account_label = QLabel("账号")
        account_label.setObjectName("sectionLabel")
        layout.addWidget(account_label)
        layout.addSpacing(2)
        self.account_buttons: Dict[str, QPushButton] = {}
        self._account_row = QVBoxLayout()
        self._account_row.setSpacing(2)
        layout.addLayout(self._account_row)
        manage_btn = QPushButton("＋ 管理账号")
        manage_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        manage_btn.setStyleSheet(
            "QPushButton{background:#e8f1ff;color:#0060df;border:1px solid #cfdfff;"
            "border-radius:10px;padding:8px 14px;font-size:13px;font-weight:600;text-align:left;}"
            "QPushButton:hover{background:#dcebff;}"
            "QPushButton:pressed{background:#cfe2ff;}"
        )
        manage_btn.clicked.connect(self._open_accounts_page)
        layout.addWidget(manage_btn)
        layout.addSpacing(10)

        self.nav_buttons: List[QPushButton] = []
        self._nav_keys = ["status", "conv", "orders", "projects", "audit"]
        for key, glyph, color, label in (
            ("status", "bolt", ACCENT, "状态"),
            ("conv", "bubble", GREEN, "会话"),
            ("orders", "bag", ORANGE, "订单"),
            ("projects", "folder", PURPLE, "项目"),
            ("audit", "list", "#8e8e93", "审计"),
        ):
            btn = NavButton(glyph, color, label)
            btn.clicked.connect(lambda _checked=False, k=key: self._switch(k))
            layout.addWidget(btn)
            self.nav_buttons.append(btn)
        self.nav_buttons[0].setChecked(True)
        layout.addStretch(1)

        # 连接状态卡片
        conn_card = QFrame()
        conn_card.setStyleSheet(
            f"background: #ffffff; border: 1px solid #e3e3e8; border-radius: 10px;"
        )
        conn_layout = QHBoxLayout(conn_card)
        conn_layout.setContentsMargins(10, 8, 8, 8)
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
        sidebar_refresh.setFixedSize(26, 26)
        sidebar_refresh.setToolTip("刷新（F5）")
        sidebar_refresh.clicked.connect(self.refresh)
        conn_layout.addWidget(sidebar_refresh)
        layout.addWidget(conn_card)

        foot = QLabel("每 8 秒自动刷新 · F5 手动")
        foot.setStyleSheet(f"font-size: 10px; color: #98989d; padding: 4px 6px;")
        layout.addWidget(foot)
        return sidebar
    def _retry(self) -> None:
        """重试前先尝试拉起本地服务（watchdog 单实例锁，重复调用安全）。"""
        try:
            from xianyu_cs.desktop.api import ensure_service
            ensure_service(wait_sec=10.0)
        except Exception:
            pass
        self.refresh()

    # ---------- 数据刷新 ----------
    def refresh(self) -> None:
        QMetaObject.invokeMethod(
            self._worker, "fetch_all", Qt.ConnectionType.QueuedConnection,
            Q_ARG(str, self.current_account_id),
        )

    def _on_data(self, data: Dict[str, Any]) -> None:
        self._data = data
        self._connected = True
        self._last_error = ""
        self._set_connected(True)
        status = dict(data.get("status") or {})
        accounts = status.get("accounts") or []
        self._rebuild_account_buttons(accounts)
        if self.current_account_id and self.current_account_id not in {a.get("account_id") for a in accounts}:
            self.current_account_id = ""
        if not self.current_account_id and accounts:
            self._switch_account(accounts[0].get("account_id", ""))
        if self.current_account_id:
            self._apply_account_ui()
        self.stat_page.render(self._current_status() if self.current_account_id else status)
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

    # ---------- 账号切换 ----------
    def _open_accounts_page(self) -> None:
        self.accounts_page.refresh()
        self.stack.setCurrentWidget(self.accounts_page)
        for btn in self.nav_buttons:
            btn.setChecked(False)

    def _rebuild_account_buttons(self, accounts: List[dict]) -> None:
        self._accounts = list(accounts)
        while self._account_row.count():
            item = self._account_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.account_buttons.clear()
        if not accounts:
            hint = QLabel("未配置账号")
            hint.setStyleSheet(f"font-size: 11px; color: {TEXT_2}; padding: 4px 12px;")
            self._account_row.addWidget(hint)
            return
        for acc in accounts:
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setFixedHeight(38)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            aid = acc.get("account_id", "")
            name = acc.get("name", aid)
            online = acc.get("ws_phase") == "registered"
            dot = "🟢" if online else "⚪"
            doc = "📄 " if acc.get("kb_ready") else ""
            btn.setText(f"  {dot}{doc}{name}")
            btn.setStyleSheet(
                "QPushButton{background:transparent;border:none;border-radius:10px;"
                "padding:0 12px;text-align:left;font-size:13px;color:#3a3a3c}"
                "QPushButton:hover{background:rgba(0,0,0,16)}"
                "QPushButton:checked{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,"
                "stop:0 #0a84ff,stop:1 #0060df);color:#ffffff;font-weight:600}"
            )
            btn.clicked.connect(lambda _c=False, a=aid: self._switch_account(a))
            self._account_row.addWidget(btn)
            self.account_buttons[aid] = btn
        self._sync_account_selection()

    def _sync_account_selection(self) -> None:
        for aid, btn in self.account_buttons.items():
            btn.setChecked(aid == self.current_account_id)

    def _switch_account(self, account_id: str) -> None:
        if not account_id:
            return
        self.current_account_id = account_id
        self._sync_account_selection()
        self._apply_account_ui()
        self.stat_page.render(self._current_status())
        self.refresh()

    def _account_name(self, account_id: str) -> str:
        for acc in self._accounts:
            if acc.get("account_id") == account_id:
                return acc.get("name") or account_id
        return account_id

    def _apply_account_ui(self) -> None:
        name = self._account_name(self.current_account_id) if self.current_account_id else ""
        self.stat_page.set_current_account(name)
        for page in (self.conv_page, self.orders_page, self.projects_page, self.audit_page):
            page.set_account(name)

    def _current_status(self) -> Dict[str, Any]:
        """合并当前账号会话状态与聚合指标。"""
        base = dict(self._data.get("status") or {})
        for acc in self._accounts:
            if acc.get("account_id") == self.current_account_id:
                base.update({
                    "ws_phase": acc.get("ws_phase"),
                    "reconnect_count": acc.get("reconnect_count", 0),
                    "cookie_ready": acc.get("cookie_ready"),
                    "captcha_url": acc.get("captcha_url"),
                    "unb": acc.get("unb"),
                })
                break
        return base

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
        self.conn_label.setStyleSheet(
            f"font-size: 12px; color: {TEXT if ok else TEXT_2};"
        )

    def _footer_text(self) -> str:
        state = "已连接" if self._connected else "未连接"
        return f"最近刷新 {time.strftime('%H:%M:%S')} · {self._api.base_url} · {state}"

    def _toast(self, message: str, error: bool = False) -> None:
        self._toast_label.setText(message)
        self._toast_out.stop()
        self._toast_in.stop()
        self._toast_effect.setOpacity(0.0)
        self._toast_label.adjustSize()
        x = self.width() - self._toast_label.width() - 24
        y = max(58, self.height() - self._toast_label.height() - 24)
        self._toast_label.move(x, y)
        self._toast_label.show()
        self._toast_label.raise_()
        self._toast_in.start()
        self._toast_timer.start(3600)

    def _fade_out_toast(self) -> None:
        self._toast_out.start()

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
        margin = 0 if self.isMaximized() else 14
        self._outer_layout.setContentsMargins(margin, margin, margin, margin)
        self._root_shadow.setEnabled(not self.isMaximized())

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
    app.setFont(QFont("Segoe UI Variable Text", 10))
    app.setStyleSheet(APP_QSS)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
