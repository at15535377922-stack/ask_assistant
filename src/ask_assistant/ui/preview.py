"""摄像头预览控件：等比居中显示视频帧，带取景引导线和拍照定格反馈。"""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from .. import palette as p

_RADIUS = 8


def bgr_to_qimage(frame: np.ndarray) -> QImage:
    """OpenCV 的 BGR 转成 QImage。copy() 是必须的：底层 numpy 缓冲随后会被复用。"""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    height, width, _ = rgb.shape
    return QImage(rgb.data, width, height, 3 * width, QImage.Format_RGB888).copy()


class PreviewWidget(QWidget):
    """等比居中显示视频帧。画面本身圆角裁切，和外面的卡片保持同一种形状语言。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._frozen = False
        self._flash = 0.0
        self._hint = "正在启动摄像头…"
        self._show_guide = True
        self.setMinimumSize(200, 120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAutoFillBackground(False)

    def show_frame(self, frame: np.ndarray) -> None:
        if self._frozen:
            return
        self._pixmap = QPixmap.fromImage(bgr_to_qimage(frame))
        self.update()

    def freeze(self, frame: np.ndarray) -> None:
        self._pixmap = QPixmap.fromImage(bgr_to_qimage(frame))
        self._frozen = True
        self._flash = 1.0
        self.update()

    def unfreeze(self) -> None:
        self._frozen = False
        self.update()

    @property
    def is_frozen(self) -> bool:
        return self._frozen

    def set_hint(self, text: str) -> None:
        self._hint = text
        self.update()

    def set_guide_visible(self, visible: bool) -> None:
        self._show_guide = visible
        self.update()

    def decay_flash(self) -> bool:
        if self._flash <= 0:
            return False
        self._flash = max(0.0, self._flash - 0.18)
        self.update()
        return self._flash > 0

    def _target_rect(self) -> QRect | None:
        if self._pixmap is None or self._pixmap.isNull():
            return None
        scaled = self._pixmap.size().scaled(self.size(), Qt.KeepAspectRatio)
        return QRect(
            (self.width() - scaled.width()) // 2,
            (self.height() - scaled.height()) // 2,
            scaled.width(), scaled.height(),
        )

    def _draw_guide(self, painter: QPainter, target: QRect) -> None:
        """四角 L 形取景框。比整圈实线干扰小，又能提示「把题目放这里」。"""
        if not self._show_guide or self._frozen:
            return
        margin = max(8, min(target.width(), target.height()) // 14)
        inner = target.adjusted(margin, margin, -margin, -margin)
        arm = max(12, min(inner.width(), inner.height()) // 8)

        painter.setPen(QPen(QColor(255, 255, 255, 26), 1, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(inner)

        pen = QPen(QColor(p.ACCENT), 2)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        x1, y1 = inner.left(), inner.top()
        x2, y2 = inner.right(), inner.bottom()
        for sx, sy, dx, dy in [
            (x1, y1, arm, 0), (x1, y1, 0, arm),
            (x2, y1, -arm, 0), (x2, y1, 0, arm),
            (x1, y2, arm, 0), (x1, y2, 0, -arm),
            (x2, y2, -arm, 0), (x2, y2, 0, -arm),
        ]:
            painter.drawLine(sx, sy, sx + dx, sy + dy)

    def _draw_badge(self, painter: QPainter, target: QRect,
                    text: str, color: QColor) -> None:
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 26
        badge = QRect(target.left() + 8, target.top() + 8, width, 22)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawRoundedRect(badge, 11, 11)

        dot = QRect(badge.left() + 9, badge.top() + 8, 6, 6)
        painter.setBrush(color)
        painter.drawEllipse(dot)

        painter.setPen(QPen(QColor(p.TEXT)))
        painter.drawText(
            badge.adjusted(20, 0, -6, 0), Qt.AlignVCenter | Qt.AlignLeft, text
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.Antialiasing)

        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QPen(QColor(p.TEXT_FAINT)))
            font = self.font()
            font.setPointSizeF(max(8.0, font.pointSizeF()))
            painter.setFont(font)
            painter.drawText(
                self.rect().adjusted(16, 0, -16, 0),
                Qt.AlignCenter | Qt.TextWordWrap,
                self._hint,
            )
            return

        target = self._target_rect()

        # 圆角裁切：让画面和卡片是同一种形状，边缘不会出现生硬的直角。
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(target), _RADIUS, _RADIUS)
        painter.setClipPath(clip)
        painter.drawPixmap(target, self._pixmap)
        self._draw_guide(painter, target)

        if self._flash > 0:
            painter.fillRect(target, QColor(255, 255, 255, int(190 * self._flash)))
        painter.setClipping(False)

        font = QFont(self.font())
        font.setPointSizeF(8.5)
        font.setBold(True)
        painter.setFont(font)

        if self._frozen:
            painter.setPen(QPen(QColor(p.ACCENT), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(
                QRectF(target).adjusted(1, 1, -1, -1), _RADIUS, _RADIUS
            )
            self._draw_badge(painter, target, "已送出此帧", QColor(p.ACCENT))
        else:
            self._draw_badge(painter, target, "LIVE", QColor(p.SUCCESS))
