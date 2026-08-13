"""窗口画布：渐变底 + 顶部氛围光 + 磨砂噪点。

卡片是半透明的，透出来的就是这一层。少了它，界面会退化成一堆实色方块叠在
纯色背景上——那是「深色扁平」，不是「亚克力」。

三样东西凑出玻璃感：
    渐变   上浅下深，像光从屏幕顶部打下来
    氛围光 顶部偏左一团极淡的强调色晕开，压得很低，只在余光里成立
    噪点   亚克力的招牌颗粒感；没有它，渐变会显出色带
"""

from __future__ import annotations

import ctypes
import random
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from .. import palette as p

_NOISE_TILE = 128     # 噪点贴图边长，平铺用
_NOISE_STRENGTH = 5   # 噪点振幅（0-255），再大就脏了
_NOISE_ALPHA = 16     # 噪点整体不透明度


def _make_noise(seed: int = 7) -> QImage:
    """生成一小块可平铺的灰度噪点。

    固定随机种子：每次启动的纹理都一样，不会出现「重开一次界面质感变了」。
    """
    image = QImage(_NOISE_TILE, _NOISE_TILE, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    rng = random.Random(seed)
    for y in range(_NOISE_TILE):
        for x in range(_NOISE_TILE):
            v = 128 + rng.randint(-_NOISE_STRENGTH, _NOISE_STRENGTH)
            image.setPixelColor(x, y, QColor(v, v, v, _NOISE_ALPHA))
    return image


class Backdrop(QWidget):
    """整窗背景。放在最底层，其余控件都叠在它上面。"""

    _noise: QImage | None = None  # 全窗口共用一张，别每个实例都算一遍

    def __init__(self, parent=None):
        super().__init__(parent)
        # 别让样式表再给它刷一层底色，否则渐变就被盖住了
        self.setAttribute(Qt.WA_StyledBackground, False)
        if Backdrop._noise is None:
            Backdrop._noise = _make_noise()
        self._cache: QPixmap | None = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._cache = None  # 尺寸变了，缓存作废
        super().resizeEvent(event)

    def _render_cache(self) -> QPixmap:
        """把渐变 + 氛围光 + 噪点合成到一张位图上。

        卡片是半透明的，所以摄像头每刷新一帧，Qt 都得连带重画它下面这块背景。
        要是每帧都重算两个渐变再平铺一遍噪点，30fps 下就是纯烧 CPU。
        合成一次存下来，之后每帧只是一次 drawPixmap。
        """
        pixmap = QPixmap(self.size())
        painter = QPainter(pixmap)
        rect = QRectF(pixmap.rect())

        # 1) 主渐变：上浅下深
        grad = QLinearGradient(0, 0, 0, rect.height())
        grad.setColorAt(0.0, QColor(p.CANVAS_TOP))
        grad.setColorAt(1.0, QColor(p.CANVAS_BOTTOM))
        painter.fillRect(rect, grad)

        # 2) 氛围光：顶部偏左一团强调色，alpha 压到几乎看不见
        glow = QRadialGradient(
            QPointF(rect.width() * 0.28, rect.height() * -0.05),
            max(rect.width(), rect.height()) * 0.75,
        )
        tint = QColor(p.ACCENT)
        tint.setAlpha(26)
        glow.setColorAt(0.0, tint)
        tint_end = QColor(p.ACCENT)
        tint_end.setAlpha(0)
        glow.setColorAt(1.0, tint_end)
        painter.fillRect(rect, glow)

        # 3) 磨砂噪点，平铺满
        painter.fillRect(rect, QBrush(Backdrop._noise))
        painter.end()
        return pixmap

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._cache is None or self._cache.size() != self.size():
            self._cache = self._render_cache()
        painter = QPainter(self)
        # 只重画脏区域，别整屏 blit
        painter.drawPixmap(event.rect(), self._cache, event.rect())


# DwmSetWindowAttribute 的属性号
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_ROUND = 2


def apply_win11_chrome(window) -> bool:
    """给窗口打上 Win11 的深色标记和圆角偏好。

    刻意**不设** DWMWA_SYSTEMBACKDROP_TYPE（Mica / Acrylic）。实测在本应用这种
    全屏无边框窗口上：ACRYLIC 出来是 (84,84,84) 灰白、AUTO 平均亮度 206、
    MICA 是 (32,32,32) 中性灰，没有一个能配深蓝主题——因为系统亚克力模糊的是
    窗口背后的画面，而全屏应用背后什么都没有。玻璃质感由 Backdrop 自己画。

    这两个属性留着是有意义的：深色标记让系统绘制的边框/阴影跟着深色走，
    圆角偏好在窗口不是全屏时会生效。失败也无所谓，纯锦上添花。
    """
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        dwm = ctypes.windll.dwmapi
        hwnd = wintypes.HWND(int(window.winId()))
        for attr, value in ((_DWMWA_USE_IMMERSIVE_DARK_MODE, 1),
                            (_DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWA_ROUND)):
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, wintypes.DWORD(attr),
                                      ctypes.byref(v), ctypes.sizeof(v))
        return True
    except Exception:
        return False  # 老系统上没这些属性，不影响使用
