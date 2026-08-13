"""待发送照片的缩略图条。

一道题拍不下一张的时候，空格可以连拍多张攒成一批，这条就是这批的可视化：
拍了几张、顺序是什么、哪张是刚拍的，一眼能看出来。
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from .. import palette as p
from .preview import bgr_to_qimage

_HEIGHT = 76        # 控件高度
_THUMB_H = 58       # 缩略图高度
_GAP = 8
_RADIUS = 6


class CaptureStrip(QWidget):
    """横向排列的待发送缩略图。空的时候显示一句提示。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thumbs: list[QPixmap] = []
        self._hint = "按空格拍照，可连拍多张"
        self.setFixedHeight(_HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_frames(self, frames: list[np.ndarray]) -> None:
        """重建缩略图。张数不多（上限十几张），整条重建比增量维护简单可靠。"""
        self._thumbs = [
            QPixmap.fromImage(bgr_to_qimage(frame)).scaledToHeight(
                _THUMB_H, Qt.SmoothTransformation
            )
            for frame in frames
        ]
        self.update()

    def set_hint(self, text: str) -> None:
        self._hint = text
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        if not self._thumbs:
            painter.setPen(QPen(QColor(p.TEXT_FAINT)))
            font = QFont(self.font())
            font.setPointSizeF(8.5)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, self._hint)
            return

        top = (self.height() - _THUMB_H) // 2
        x = 0
        last = len(self._thumbs) - 1
        for i, thumb in enumerate(self._thumbs):
            rect = QRect(x, top, thumb.width(), _THUMB_H)
            if rect.right() > self.width():
                # 放不下就省略，用 +N 收尾，避免画到控件外面。
                painter.setPen(QPen(QColor(p.TEXT_MUTED)))
                painter.drawText(
                    QRect(x, top, self.width() - x, _THUMB_H),
                    Qt.AlignVCenter | Qt.AlignLeft, f"+{len(self._thumbs) - i}",
                )
                break

            path = QPainterPath()
            path.addRoundedRect(QRectF(rect), _RADIUS, _RADIUS)
            painter.save()
            painter.setClipPath(path)
            painter.drawPixmap(rect, thumb)
            painter.restore()

            # 最后一张是刚拍的，用强调色描边点出来。
            painter.setPen(QPen(QColor(p.ACCENT if i == last else p.LINE_STRONG), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(
                QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS
            )

            self._draw_index(painter, rect, i + 1, highlight=i == last)
            x += thumb.width() + _GAP

    def _draw_index(self, painter: QPainter, rect: QRect,
                    number: int, *, highlight: bool) -> None:
        badge = QRect(rect.left() + 4, rect.top() + 4, 17, 17)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(p.ACCENT) if highlight else QColor(0, 0, 0, 165))
        painter.drawRoundedRect(badge, 5, 5)

        font = QFont(self.font())
        font.setPointSizeF(8.0)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#ffffff")))
        painter.drawText(badge, Qt.AlignCenter, str(number))
