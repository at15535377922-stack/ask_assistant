"""只读文本区：底部渐隐 + 右侧极简滚动指示。

滚动条是刻意隐藏的（全键盘操作，用户用不了鼠标），于是有两个问题没人回答：
下面还有没有内容？现在翻到哪儿了？内容被硬生生裁在卡片边缘也很难看。

底部渐隐回答前者——文字淡出去而不是被切断；右侧那根细条回答后者。两者都只在
内容真的超出一屏时才出现，不占版面。
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QSizePolicy, QTextBrowser

from .. import palette as p

_FADE = 40        # 渐隐高度
_BAR_W = 3        # 指示条宽度
_BAR_PAD = 2      # 指示条离右边缘的距离
_MIN_THUMB = 28   # 指示条最短长度，太短了看不清


class ReaderView(QTextBrowser):
    """答案区和解析区共用的阅读控件。"""

    def __init__(self, surface: str = p.SURFACE, parent=None):
        super().__init__(parent)
        self._surface = surface
        self.setFrameShape(QTextBrowser.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # viewport 默认自己填背景，会盖掉卡片底色，必须关掉
        self.viewport().setAutoFillBackground(False)
        # 翻页后渐隐和指示条都要重画
        self.verticalScrollBar().valueChanged.connect(self.viewport().update)

    # ---- 绘制 ----

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)

        bar = self.verticalScrollBar()
        if bar.maximum() <= 0:
            return  # 一屏放得下，什么都不用画

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.Antialiasing)
        self._draw_fades(painter, bar)
        self._draw_indicator(painter, bar)

    def _draw_fades(self, painter: QPainter, bar) -> None:
        width = self.viewport().width()
        height = self.viewport().height()
        solid = QColor(self._surface)
        clear = QColor(self._surface)
        clear.setAlpha(0)

        if bar.value() < bar.maximum():
            grad = QLinearGradient(0, height - _FADE, 0, height)
            grad.setColorAt(0.0, clear)
            grad.setColorAt(1.0, solid)
            painter.fillRect(QRectF(0, height - _FADE, width, _FADE), grad)

        if bar.value() > 0:
            grad = QLinearGradient(0, 0, 0, _FADE)
            grad.setColorAt(0.0, solid)
            grad.setColorAt(1.0, clear)
            painter.fillRect(QRectF(0, 0, width, _FADE), grad)

    def _draw_indicator(self, painter: QPainter, bar) -> None:
        """右侧细条：长度代表这一屏占全文的比例，位置代表翻到哪儿了。"""
        height = self.viewport().height()
        x = self.viewport().width() - _BAR_W - _BAR_PAD

        track = QColor(p.LINE)
        track.setAlpha(120)
        painter.setPen(Qt.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(
            QRectF(x, 0, _BAR_W, height), _BAR_W / 2, _BAR_W / 2
        )

        span = height + bar.maximum()  # 全文总高度
        thumb_h = max(_MIN_THUMB, height * height / span)
        thumb_y = (height - thumb_h) * (bar.value() / bar.maximum())

        thumb = QColor(p.ACCENT)
        thumb.setAlpha(150)
        painter.setBrush(thumb)
        painter.drawRoundedRect(
            QRectF(x, thumb_y, _BAR_W, thumb_h), _BAR_W / 2, _BAR_W / 2
        )
