"""圆角卡片容器。

界面上每个功能区（摄像头 / 答案 / 解析）都装在一张卡片里：统一的圆角、
发丝边框和小标题。焦点态由 focused 动态属性驱动，样式表负责画高亮边框。

内容控件放在卡片内部而不是直接给 QTextBrowser 加圆角，是因为
QAbstractScrollArea 的 viewport 不跟随边框圆角，直接加会露出方角。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import palette as p
from .icons import LineIcon


class Card(QFrame):
    """带小标题的圆角卡片。

    header 是暴露出来的 QHBoxLayout，调用方可以往标题右边继续塞控件。

    基类必须是 QFrame 而不是 QWidget：Qt 只给 QFrame 系（或显式打开
    WA_StyledBackground 的控件）画样式表里的 background / border，
    直接继承 QWidget 的话圆角和底色根本不会渲染出来。
    """

    def __init__(self, title: str, icon: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setProperty("focused", False)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFrameShape(QFrame.NoFrame)

        # 标题前的线性图标：焦点在哪张卡片上，图标会点亮成强调色
        self._icon = LineIcon(icon) if icon else None

        self._title = QLabel(title)
        self._title.setObjectName("cardTitle")

        self.header = QHBoxLayout()
        self.header.setContentsMargins(0, 0, 0, 0)
        self.header.setSpacing(8)
        if self._icon is not None:
            self.header.addWidget(self._icon)
        self.header.addWidget(self._title)

        self._body = QVBoxLayout()
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(0)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 14, 16)
        outer.setSpacing(10)
        outer.addLayout(self.header)
        outer.addLayout(self._body, 1)

    def set_content(self, widget: QWidget) -> None:
        self._body.addWidget(widget, 1)

    def add_footer(self, layout) -> None:
        self._body.addLayout(layout)

    def set_title(self, text: str) -> None:
        self._title.setText(text)

    def set_focused(self, focused: bool) -> None:
        """切换焦点高亮。Qt 的属性选择器需要手动 unpolish/polish 才会重算样式。"""
        if self.property("focused") == focused:
            return
        self.setProperty("focused", focused)
        self.style().unpolish(self)
        self.style().polish(self)
        if self._icon is not None:
            # 图标是自绘的，样式表管不到，得手动跟着焦点变色
            self._icon.set_color(p.ACCENT_SOFT if focused else p.TEXT_MUTED)


def make_separator() -> QWidget:
    """顶栏用的 1px 竖直分隔线。"""
    sep = QFrame()
    sep.setObjectName("vSep")
    sep.setAttribute(Qt.WA_StyledBackground, True)
    sep.setFixedWidth(1)
    sep.setFixedHeight(16)
    return sep


def make_dot(color: str, size: int = 7) -> QLabel:
    """状态小圆点。用背景色 + 圆角画，比字符 ● 在各字体下更一致。"""
    dot = QLabel()
    dot.setFixedSize(size, size)
    dot.setStyleSheet(
        f"background: {color}; border-radius: {size // 2}px; border: none;"
    )
    return dot


def make_hint(text: str) -> QLabel:
    """底栏的弱提示文字。"""
    label = QLabel(text)
    label.setObjectName("cardMeta")
    label.setAlignment(Qt.AlignVCenter)
    label.setStyleSheet(f"color: {p.TEXT_FAINT}; background: transparent;")
    return label
