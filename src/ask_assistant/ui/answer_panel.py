"""右侧答案面板：大字体 HTML 渲染，无滚动条，上下键翻页，代码语法高亮。"""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from .. import palette as p
from ..render import render_answer, size_wrap, split_answer_analysis
from .card import Card
from .textview import ReaderView

# 列宽用 HTML 的 width 属性而不是 CSS：Qt 的富文本引擎不认 td 上的 CSS width，
# 各行会各自算宽度，快捷键和说明就对不齐了。
# 只列最核心的三步。其余快捷键底栏一直挂着，这里再抄一遍既冗余又撑爆卡片。
_KEYS = [
    ("空格", "拍一张加入待发送，可连拍多张"),
    ("Enter", "把这批照片一起发给模型"),
    ("退格", "删掉最后一张（Shift+退格 清空）"),
]

_KEY_ROWS = "\n".join(
    f'<tr><td width="96"><span class="kbd">{key}</span></td>'
    f'<td class="d">{desc}</td></tr>'
    for key, desc in _KEYS
)

_IDLE_BODY = f"""
<style>
body {{ font-family: {p.FONT_UI}; color: {p.TEXT}; background: transparent;
        padding: 6px 4px; line-height: 1.7; }}
h2 {{ color: {p.TEXT}; font-size: 1.2em; font-weight: 600; margin: 0 0 6px; }}
p.sub {{ color: {p.TEXT_MUTED}; margin: 0 0 22px; font-size: 0.78em; }}
.kbd {{ background: {p.SURFACE_ALT}; border: 1px solid {p.LINE_STRONG};
        border-radius: 5px; padding: 2px 10px;
        font-size: 0.78em; color: {p.TEXT}; }}
td.d {{ color: {p.TEXT_MUTED}; font-size: 0.82em; }}
p.tip {{ color: {p.TEXT_FAINT}; font-size: 0.78em; margin: 22px 0 0; }}
</style>
<h2>把题目对准摄像头，按空格拍照</h2>
<p class="sub">一道题拍不下就多按几次空格，攒够了按回车一起发送。</p>
<table cellpadding="7" cellspacing="0" border="0">
{_KEY_ROWS}
</table>
<p class="tip">其余快捷键见底栏。拍摄建议：让题目填满画面，避免反光和阴影，尽量端平相机。</p>
"""

# 待机页是使用说明，不是答案内容，不该跟着 +/- 一起放大到撑爆卡片。
# 给个上限，字号调得再大它也只跟到这里。
_IDLE_MAX_PT = 15

# 解析区是最大的一块，空着的时候一行字挂在左上角显得没写完。
# 往下推一段、居中排，才像个「刻意留白的空状态」。
_ANALYSIS_IDLE_BODY = f"""
<style>
body {{ font-family: {p.FONT_UI}; color: {p.TEXT_FAINT};
        background: transparent; padding: 110px 0 0 0; }}
p {{ text-align: center; margin: 0; }}
</style>
<p>解题过程会显示在这里</p>
"""


def idle_html(font_size: int) -> str:
    """待机页（快捷键说明）。"""
    return size_wrap(_IDLE_BODY, min(font_size, _IDLE_MAX_PT))


def analysis_placeholder(font_size: int) -> str:
    """解析区空着时的占位文案，避免开机是一大块纯黑。

    传进来的就是解析区自己的字号，这里不再另外减——解析和答案现在各调各的。
    """
    return size_wrap(_ANALYSIS_IDLE_BODY, font_size)


class AnswerPanel(Card):
    """大字体答案展示区，支持翻页浏览。整体是一张卡片。"""

    copy_requested = Signal()
    retry_requested = Signal()
    analysis_ready = Signal(str)  # 解析文本拆分完毕后发给主窗口

    def __init__(self, font_size: int, parent=None):
        super().__init__("答案", "answer", parent)
        self._raw = ""
        self._dirty = False
        self._font_size = font_size
        # 记住当前显示的是什么，字号一变要按原样重渲染一遍
        self._rendered = ""      # 正在显示的 Markdown 原文
        self._plain_html = ""    # 或者一段直接给定的 HTML（错误提示等）
        self._idle = True

        # ---- 标题栏右侧：状态 / 页码 / 耗时 ----
        self._status = QLabel("待机")
        self._status.setObjectName("cardMeta")
        self._nav_label = QLabel("")
        self._nav_label.setObjectName("cardNav")
        self._nav_label.setAlignment(Qt.AlignCenter)
        self._nav_label.hide()
        self._meta = QLabel("")
        self._meta.setObjectName("cardMeta")
        self._meta.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.header.addSpacing(4)
        self.header.addWidget(self._status)
        self.header.addStretch(1)
        self.header.addWidget(self._nav_label)
        self.header.addSpacing(8)
        self.header.addWidget(self._meta)

        # ---- 答案主体 ----
        self._view = ReaderView()
        self._view.setObjectName("answerView")
        self._view.setOpenExternalLinks(True)
        self.set_content(self._view)

        # ---- 底部按钮 ----
        self._copy_btn = QPushButton("复制答案")
        self._copy_btn.setObjectName("ghostBtn")
        self._copy_btn.setCursor(Qt.PointingHandCursor)
        self._copy_btn.setEnabled(False)
        self._copy_btn.clicked.connect(self.copy_requested)

        self._retry_btn = QPushButton("重新识别上一批")
        self._retry_btn.setObjectName("ghostBtn")
        self._retry_btn.setCursor(Qt.PointingHandCursor)
        self._retry_btn.setEnabled(False)
        self._retry_btn.clicked.connect(self.retry_requested)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 6, 0, 0)
        footer.setSpacing(8)
        footer.addWidget(self._copy_btn)
        footer.addWidget(self._retry_btn)
        footer.addStretch(1)
        self.add_footer(footer)

        # 流式刷新：每 90ms 重渲染一次，比每个分片都渲染省得多
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setInterval(90)
        self._repaint_timer.timeout.connect(self._flush)

        self.reset_idle()

    # ---- 公开 API ----

    def set_font_size(self, size: int) -> None:
        """改答案区字号并按原样重渲染。"""
        if size == self._font_size:
            return
        self._font_size = size
        if self._idle:
            self._view.setHtml(idle_html(size))
        elif self._plain_html:
            self._set_html(self._plain_html)
        else:
            self._render_html(self._rendered)

    @property
    def font_size(self) -> int:
        return self._font_size

    def reset_idle(self) -> None:
        self._raw = ""
        self._idle = True
        self._plain_html = ""
        self._rendered = ""
        self._view.setHtml(idle_html(self._font_size))
        self._status.setText("待机")
        self._nav_label.clear()
        self._nav_label.hide()
        self._meta.clear()
        self._copy_btn.setEnabled(False)

    def begin(self) -> None:
        self._raw = ""
        self._dirty = False
        self._set_html(f"<p style='color:{p.TEXT_MUTED}'>正在识别题目…</p>")
        self._status.setText("识别中…")
        self._meta.clear()
        self._nav_label.hide()
        self._copy_btn.setEnabled(False)
        self._retry_btn.setEnabled(False)
        self._repaint_timer.start()

    def append_chunk(self, text: str) -> None:
        if not self._raw:
            self._status.setText("正在作答…")
        self._raw += text
        self._dirty = True

    def finish(self, elapsed: float, usage: str) -> None:
        self._repaint_timer.stop()
        # 拆分答案 / 解析
        answer_part, analysis_part = split_answer_analysis(self._raw)
        self._render_html(answer_part)
        self._status.setText("完成")
        parts = [f"{elapsed:.1f}s"]
        if usage:
            parts.append(usage)
        self._meta.setText("  ·  ".join(parts))
        self._copy_btn.setEnabled(bool(self._raw))
        self._retry_btn.setEnabled(True)
        # 通知主窗口显示解析
        if analysis_part:
            self.analysis_ready.emit(analysis_part)

    def show_error(self, message: str) -> None:
        self._repaint_timer.stop()
        self._status.setText("出错")
        self._meta.clear()
        self._set_html(
            f"<h2 style='color:{p.DANGER};margin:0 0 8px'>请求失败</h2>"
            f"<p style='color:{p.TEXT_MUTED};white-space:pre-wrap'>{message}</p>"
        )
        self._retry_btn.setEnabled(True)

    def show_cancelled(self) -> None:
        self._repaint_timer.stop()
        self._flush(force=True)
        self._status.setText("已取消")
        self._retry_btn.setEnabled(True)

    def enable_retry(self, enabled: bool) -> None:
        self._retry_btn.setEnabled(enabled)

    @property
    def answer_text(self) -> str:
        return self._raw

    @answer_text.setter
    def answer_text(self, value: str) -> None:
        """直接设置答案文本（用于历史切换）。"""
        self._raw = value
        answer_part, analysis_part = split_answer_analysis(value)
        self._render_html(answer_part)
        if analysis_part:
            self.analysis_ready.emit(analysis_part)

    def set_nav_info(self, text: str) -> None:
        self._nav_label.setText(text)
        self._nav_label.setVisible(bool(text))

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def set_meta(self, text: str) -> None:
        self._meta.setText(text)

    # ---- 翻页 ----

    def scroll_up(self) -> None:
        bar = self._view.verticalScrollBar()
        bar.setValue(bar.value() - max(1, bar.pageStep()))

    def scroll_down(self) -> None:
        bar = self._view.verticalScrollBar()
        bar.setValue(bar.value() + max(1, bar.pageStep()))

    # ---- 内部 ----

    def _set_html(self, body: str) -> None:
        """直接设置 HTML body 内容。背景透明，底色由外层卡片提供。"""
        self._idle = False
        self._plain_html = body
        self._rendered = ""
        css = (
            f"body {{ font-family: {p.FONT_UI}; color: {p.TEXT}; "
            f"background: transparent; padding: 2px 4px; line-height: 1.75; }}"
        )
        # 字号必须内联在元素上，Qt 不认 body 选择器里的 font-size
        self._view.setHtml(f"<style>{css}</style>{size_wrap(body, self._font_size)}")

    def _render_html(self, text: str) -> None:
        """用自定义渲染器把 Markdown 转成带语法高亮的 HTML。"""
        if not text:
            self._set_html(f"<p style='color:{p.TEXT_MUTED}'>（空）</p>")
            return
        self._idle = False
        self._plain_html = ""
        self._rendered = text
        self._view.setHtml(render_answer(text, self._font_size))

    def _flush(self, force: bool = False) -> None:
        if not (self._dirty or force):
            return
        self._dirty = False
        if self._raw:
            # 流式阶段：先去掉末尾可能的不完整 ## 解析 头，以免渲染闪烁
            text = re.sub(r"\n##\s*[^#\n]*$", "", self._raw)
            self._render_html(text)
