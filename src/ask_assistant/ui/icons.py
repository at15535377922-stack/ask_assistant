"""简约线性图标。

Win11 的图标是等粗描边、圆角端点、没有填充。这里手绘几个够用的，不引入
图标字体或 SVG 资源——只有三四个形状，为它拉一整套依赖不值当。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .. import palette as p

_STROKE = 1.5  # 描边宽度，Win11 的线性图标就是这个量级


def _pen(color: str) -> QPen:
    pen = QPen(QColor(color), _STROKE)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _draw_camera(painter: QPainter, r: QRectF) -> None:
    """机身 + 顶部取景凸起 + 镜头。"""
    body = QRectF(r.left(), r.top() + r.height() * 0.28,
                  r.width(), r.height() * 0.58)
    painter.drawRoundedRect(body, 2.5, 2.5)
    bump = QRectF(r.left() + r.width() * 0.3, r.top() + r.height() * 0.12,
                  r.width() * 0.28, r.height() * 0.18)
    painter.drawRoundedRect(bump, 1.5, 1.5)
    painter.drawEllipse(body.center(), r.width() * 0.17, r.width() * 0.17)


def _draw_answer(painter: QPainter, r: QRectF) -> None:
    """一张纸 + 一个勾。"""
    sheet = QRectF(r.left() + r.width() * 0.12, r.top(),
                   r.width() * 0.76, r.height())
    painter.drawRoundedRect(sheet, 2.0, 2.0)
    check = QPainterPath()
    check.moveTo(sheet.left() + sheet.width() * 0.22,
                 sheet.top() + sheet.height() * 0.52)
    check.lineTo(sheet.left() + sheet.width() * 0.43,
                 sheet.top() + sheet.height() * 0.72)
    check.lineTo(sheet.left() + sheet.width() * 0.80,
                 sheet.top() + sheet.height() * 0.28)
    painter.drawPath(check)


def _draw_steps(painter: QPainter, r: QRectF) -> None:
    """三条带项目符号的横线，表示分步解析。"""
    for i in range(3):
        y = r.top() + r.height() * (0.16 + i * 0.34)
        painter.drawEllipse(QPointF(r.left() + 1.2, y), 1.2, 1.2)
        painter.drawLine(QPointF(r.left() + r.width() * 0.32, y),
                         QPointF(r.right() - (r.width() * 0.18 if i == 2 else 0), y))


def _draw_scan(painter: QPainter, r: QRectF) -> None:
    """四角取景框 + 中间一条扫描线——应用本身的标记。"""
    arm = r.width() * 0.3
    for cx, cy, dx, dy in (
        (r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
        (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1),
    ):
        painter.drawLine(QPointF(cx, cy), QPointF(cx + arm * dx, cy))
        painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + arm * dy))
    mid = r.center().y()
    painter.drawLine(QPointF(r.left() + r.width() * 0.18, mid),
                     QPointF(r.right() - r.width() * 0.18, mid))


_SHAPES = {
    "camera": _draw_camera,
    "answer": _draw_answer,
    "steps": _draw_steps,
    "scan": _draw_scan,
}


class LineIcon(QWidget):
    """单色线性图标。颜色跟着卡片焦点状态走。"""

    def __init__(self, shape: str, size: int = 14, parent=None):
        super().__init__(parent)
        self._shape = shape
        self._color = p.TEXT_MUTED
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        if color != self._color:
            self._color = color
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        draw = _SHAPES.get(self._shape)
        if draw is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(_pen(self._color))
        painter.setBrush(Qt.NoBrush)
        # 留出半个描边宽，否则边缘会被裁掉半条线
        inset = _STROKE / 2 + 0.5
        draw(painter, QRectF(self.rect()).adjusted(inset, inset, -inset, -inset))
