"""主窗口：顶栏 + 左右分栏卡片 + 底栏，全屏无边框，纯键盘操作。"""

from __future__ import annotations

import datetime as dt

import numpy as np
from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import palette as p
from ..camera import CameraWorker, encode_jpeg, list_devices
from ..config import (
    CAPTURE_DIR,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    AppConfig,
    display_name,
)
from ..history import History, HistoryEntry
from ..image_proc import enhance
from ..render import render_analysis, split_answer_analysis
from ..solver import SolveWorker
from .answer_panel import AnswerPanel, analysis_placeholder
from .backdrop import Backdrop, apply_win11_chrome
from .card import Card, make_dot, make_hint, make_separator
from .icons import LineIcon
from .preview import PreviewWidget
from .strip import CaptureStrip
from .textview import ReaderView
from .theme import stylesheet


class DeviceScanner(QThread):
    """后台枚举可用摄像头。

    必须等主摄像头开完再跑：DirectShow 不允许两个线程同时开设备，
    否则驱动会抛异常，两边都开不起来。skip 里是正在采集的索引。
    """

    found = Signal(list)

    def __init__(self, skip: tuple[int, ...] = (), parent=None):
        super().__init__(parent)
        self._skip = skip

    def run(self) -> None:  # noqa: D102
        self.found.emit(list_devices(skip=self._skip))


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig):
        super().__init__()
        self._config = config
        self._latest: np.ndarray | None = None
        # 待发送的一批照片：拍照只入队，回车才真的发出去。
        self._pending_frames: list[np.ndarray] = []
        self._pending_jpegs: list[bytes] = []
        self._current_jpegs: list[bytes] = []
        self._last_sent_jpegs: list[bytes] = []
        self._solver: SolveWorker | None = None
        self._history = History(max_entries=config.history.max_entries)
        self._current_answer = ""
        self._current_reasoning = ""
        self._history_index: int = -1
        self._tap_key: int | None = None  # 正在等松开的单击修饰键
        # 答案和解析各有各的字号：+/- 只调右侧那块大面板里的内容，
        # 两边共用一个值的话，放大右边会连带把左下角那块也撑掉。
        self._answer_font_size = config.ui.font_size
        self._analysis_font_size = max(MIN_FONT_SIZE, config.ui.font_size - 4)
        self._camera_only = False              # Ctrl 单击：只留取景大画面
        self._swapped = False                  # Tab：答案和解析是否已对调位置
        self._current_analysis = ""            # 解析原文，改字号时要重渲染
        self._focus = "answer"  # "answer" | "analysis"
        self._question_count = 0
        self._scanner: DeviceScanner | None = None
        self._scan_started = False

        self.setWindowTitle("搜题助手")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        # 外壳字号固定，不跟着答案区的 +/- 变动，否则顶栏会忽大忽小
        self.setStyleSheet(stylesheet())

        self._build_ui()
        self._bind_shortcuts()
        self._start_camera()
        self._start_clock()
        self.showFullScreen()
        apply_win11_chrome(self)

        # Shift 单击切模型：焦点通常在 QTextBrowser/QComboBox 上，keyPressEvent
        # 根本轮不到主窗口，只有装在 QApplication 上的事件过滤器才收得全。
        QApplication.instance().installEventFilter(self)

        # 摄像头开不起来时也要枚举一次，兜个底。
        QTimer.singleShot(2500, self._start_device_scan)

    # ---- 构建界面 ----

    def _build_ui(self) -> None:
        self.setCentralWidget(self._make_container())
        self._update_focus_highlight()
        self._sync_pending()

        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(35)
        self._flash_timer.timeout.connect(self._tick_flash)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast.clear)

    def _make_container(self) -> QWidget:
        root = QVBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._make_top_bar())
        root.addWidget(self._make_content(), 1)
        root.addWidget(self._make_bottom_bar())

        # 容器本身就是画布：渐变 + 氛围光 + 磨砂噪点，上面的卡片都是半透明的，
        # 透出来的就是这一层。少了它，界面会退化成实色方块叠实色背景。
        container = Backdrop()
        container.setLayout(root)
        return container

    def _make_top_bar(self) -> QWidget:
        """左边是设备控制，右边是运行状态，中间留白。"""
        brand = QLabel("搜题助手")
        brand.setObjectName("brand")
        brand_mark = LineIcon("scan", 15)
        brand_mark.set_color(p.ACCENT)

        self._device_box = QComboBox()
        self._device_box.setMinimumWidth(112)
        self._device_box.setCursor(Qt.PointingHandCursor)
        self._device_box.addItem(f"摄像头 {self._config.camera.index}",
                                 self._config.camera.index)
        self._device_box.currentIndexChanged.connect(self._on_device_changed)

        self._resolution_label = QLabel(
            f"{self._config.camera.width}×{self._config.camera.height}"
        )
        self._resolution_label.setObjectName("topInfo")

        self._capture_btn = QPushButton("拍照")
        self._capture_btn.setObjectName("accentBtn")
        self._capture_btn.setCursor(Qt.PointingHandCursor)
        self._capture_btn.setToolTip("拍一张加入待发送（空格）。一道题拍不下可以连拍多张。")
        self._capture_btn.clicked.connect(self.trigger_capture)

        self._send_btn = QPushButton("发送")
        self._send_btn.setObjectName("primaryBtn")
        self._send_btn.setCursor(Qt.PointingHandCursor)
        self._send_btn.setToolTip("把待发送的照片一起交给模型（回车）")
        self._send_btn.setEnabled(False)
        self._send_btn.clicked.connect(self.send_batch)

        self._exit_btn = QPushButton("退出")
        self._exit_btn.setObjectName("dangerBtn")
        self._exit_btn.setCursor(Qt.PointingHandCursor)
        self._exit_btn.setToolTip("退出程序（Esc）")
        self._exit_btn.clicked.connect(self.close)

        self._model_chip = QLabel(display_name(self._config.model.name))
        self._model_chip.setObjectName("modelChip")
        self._model_chip.setToolTip(self._model_tooltip())

        self._question_label = QLabel("第 0 题")
        self._question_label.setObjectName("topInfoStrong")

        self._clock_label = QLabel("--:--:--")
        self._clock_label.setObjectName("topInfo")

        self._status_dot = make_dot(p.SUCCESS)
        self._status_label = QLabel("空闲")
        self._status_label.setObjectName("statusChip")
        self._status_label.setProperty("state", "idle")

        status_box = QWidget()
        sb = QHBoxLayout(status_box)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(6)
        sb.addWidget(self._status_dot)
        sb.addWidget(self._status_label)

        bar = QWidget()
        bar.setObjectName("topBar")
        bar.setFixedHeight(48)
        tb = QHBoxLayout(bar)
        tb.setContentsMargins(16, 0, 16, 0)
        tb.setSpacing(10)
        tb.addWidget(brand_mark)
        tb.addWidget(brand)
        tb.addSpacing(6)
        tb.addWidget(make_separator())
        tb.addSpacing(6)
        tb.addWidget(self._device_box)
        tb.addWidget(self._resolution_label)
        tb.addSpacing(4)
        tb.addWidget(self._capture_btn)
        tb.addWidget(self._send_btn)
        tb.addStretch(1)
        tb.addWidget(self._model_chip)
        tb.addSpacing(4)
        tb.addWidget(make_separator())
        tb.addSpacing(4)
        tb.addWidget(self._question_label)
        tb.addWidget(self._clock_label)
        tb.addSpacing(4)
        tb.addWidget(status_box)
        tb.addSpacing(6)
        tb.addWidget(self._exit_btn)
        return bar

    def _make_content(self) -> QWidget:
        """左窄右宽：左列是取景 + 解析，右列是答案。"""
        self._preview = PreviewWidget()
        self._preview.set_guide_visible(self._config.ui.show_guide)

        self._strip = CaptureStrip()

        self._preview_card = Card("取景", "camera")
        self._preview_card.set_content(self._preview)
        self._preview_card.add_footer(self._strip_row())

        self._think_view = ReaderView()
        self._think_view.setObjectName("thinkView")

        # 卡片标题不叫「解析」：正文里 解析/考点/代码示例 是并列的小标题，
        # 卡片再叫一次「解析」会和正文第一段撞名。
        self._think_card = Card("解题过程", "steps")
        self._think_card.set_content(self._think_view)
        self._clear_analysis()

        self._panel = AnswerPanel(self._answer_font_size)
        self._panel.copy_requested.connect(self._copy_answer)
        self._panel.retry_requested.connect(self._retry)
        self._panel.analysis_ready.connect(self._on_analysis_ready)

        # 取景固定在左上：它是 16:9 的宽扁画面，这个格子的比例跟它接近，
        # 不至于上下大片留白。答案和解析谁占右边那一大块，Tab 随时对调——
        # 答案短就让解析去右边铺开，答案长就换过来。
        # 左列上半固定是取景，下半和右侧那一大块可以用 Tab 对调。
        self._left_col = QVBoxLayout()
        self._left_col.setContentsMargins(0, 0, 0, 0)
        self._left_col.setSpacing(p.GUTTER)
        self._left_col.addWidget(self._preview_card, 45)

        self._content_row = QHBoxLayout()
        self._content_row.setContentsMargins(p.GUTTER, p.GUTTER, p.GUTTER, p.GUTTER)
        self._content_row.setSpacing(p.GUTTER)
        self._content_row.addLayout(self._left_col, 38)

        self._apply_panel_positions()
        content = self._content_row

        wrapper = QWidget()
        wrapper.setObjectName("contentArea")
        wrapper.setLayout(content)
        return wrapper

    def _strip_row(self) -> QHBoxLayout:
        """取景卡片底部的缩略图条。"""
        self._pending_label = QLabel("")
        self._pending_label.setObjectName("cardMeta")
        self._preview_card.header.addStretch(1)
        self._preview_card.header.addWidget(self._pending_label)

        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 0)
        row.addWidget(self._strip, 1)
        return row

    def _make_bottom_bar(self) -> QWidget:
        """快捷键说明条。按钮平时几乎隐形，鼠标划过才浮现。"""

        def bar_btn(key: str, text: str, slot) -> QPushButton:
            btn = QPushButton(f"{key}   {text}")
            btn.setObjectName("barBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(slot)
            return btn

        self._toast = QLabel("")
        self._toast.setObjectName("toast")

        bar = QWidget()
        bar.setObjectName("bottomBar")
        bar.setFixedHeight(40)
        bb = QHBoxLayout(bar)
        bb.setContentsMargins(16, 0, 16, 0)
        bb.setSpacing(2)
        bb.addWidget(make_hint("快捷键"))
        bb.addSpacing(10)
        bb.addWidget(bar_btn("空格", "拍照", self.trigger_capture))
        bb.addWidget(bar_btn("Enter", "发送", self.send_batch))
        # 用「退格」两个字而不是 ⌫：那个符号不在中文字体里，会渲染成方框。
        bb.addWidget(bar_btn("退格", "删最后一张", self.drop_last))
        bb.addWidget(bar_btn("Ctrl", "全屏取景", self._toggle_camera_only))
        bb.addWidget(bar_btn("Tab", "换位", self._swap_panels))
        bb.addWidget(bar_btn("Alt", "切区域", self._toggle_focus))
        bb.addWidget(bar_btn("+ −", "右侧字号", lambda: self._adjust_font(1)))
        bb.addWidget(bar_btn("← →", "历史", self._history_prev))
        bb.addWidget(bar_btn("↑ ↓", "翻页", lambda: self._page("down")))
        bb.addWidget(bar_btn("Shift", "切模型", self._cycle_model))
        bb.addWidget(bar_btn("Esc", "退出", self.close))
        bb.addStretch(1)
        bb.addWidget(self._toast)
        return bar

    def _bind_shortcuts(self) -> None:
        # 空格拍照入队，回车才发送；Alt 单击切区域（在事件过滤器里处理）。
        bindings = [
            (Qt.Key_Space, self.trigger_capture),
            (Qt.Key_Return, self.send_batch),
            (Qt.Key_Enter, self.send_batch),
            (Qt.Key_Backspace, self.drop_last),
            (Qt.Key_Escape, self.close),
            (Qt.Key_Left, self._history_prev),
            (Qt.Key_Right, self._history_next),
            (Qt.Key_Up, lambda: self._page("up")),
            (Qt.Key_Down, lambda: self._page("down")),
        ]
        for key, slot in bindings:
            s = QShortcut(QKeySequence(key), self)
            s.setContext(Qt.ApplicationShortcut)
            s.activated.connect(slot)

        # Shift+退格：一次清空整批，省得连按。
        clear = QShortcut(QKeySequence("Shift+Backspace"), self)
        clear.setContext(Qt.ApplicationShortcut)
        clear.activated.connect(self.clear_pending)

        copy = QShortcut(QKeySequence.Copy, self)
        copy.setContext(Qt.ApplicationShortcut)
        copy.activated.connect(self._copy_answer)

    # ---- 提示条 ----

    def _notify(self, text: str, msecs: int = 3000) -> None:
        """底栏右侧的一行临时提示，取代原来的状态栏。"""
        self._toast.setText(text)
        self._toast_timer.start(msecs)

    def _set_state(self, text: str, state: str = "idle") -> None:
        """顶栏状态芯片。state ∈ idle | busy | error，决定文字和圆点颜色。"""
        color = {"idle": p.SUCCESS, "busy": p.WARNING, "error": p.DANGER}[state]
        self._status_label.setText(text)
        self._status_label.setProperty("state", state)
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)
        self._status_dot.setStyleSheet(
            f"background: {color}; border-radius: 3px; border: none;"
        )

    # ---- 时钟 ----

    def _start_clock(self) -> None:
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start()
        self._tick_clock()

    def _tick_clock(self) -> None:
        self._clock_label.setText(dt.datetime.now().strftime("%H:%M:%S"))

    # ---- 焦点系统 ----

    def _toggle_focus(self) -> None:
        self._focus = "analysis" if self._focus == "answer" else "answer"
        self._update_focus_highlight()
        area = "答案" if self._focus == "answer" else "解析"
        self._notify(f"↑↓ 现在翻的是{area}区", 2500)

    # ---- 面板换位 ----

    def _apply_panel_positions(self) -> None:
        """按 _swapped 把答案和解析放到各自的位置。

        默认答案在右侧那一大块、解析在左下；Tab 之后对调。
        两个控件的父级都是同一个容器，所以先从旧布局里摘掉再插回新位置即可。
        """
        left = self._panel if self._swapped else self._think_card
        right = self._think_card if self._swapped else self._panel

        for widget in (self._panel, self._think_card):
            self._left_col.removeWidget(widget)
            self._content_row.removeWidget(widget)

        self._left_col.insertWidget(1, left, 55)
        self._content_row.addWidget(right, 62)
        left.show()
        right.show()

    def _swap_panels(self) -> None:
        """Tab：答案和解析互换位置。"""
        if self._camera_only:
            self._notify("全屏取景中，先按 Ctrl 返回三面板。", 3000)
            return
        self._swapped = not self._swapped
        self._apply_panel_positions()
        where = "左下" if self._swapped else "右侧"
        self._notify(f"已换位：答案在{where}，解析在{'右侧' if self._swapped else '左下'}。",
                     3000)

    # ---- 全屏取景 ----

    def _toggle_camera_only(self) -> None:
        """Ctrl 单击：把中间区域让给取景画面，方便确认对焦和清晰度。

        只是把另外两张卡片藏起来，布局会自动把空间让给取景卡片。拍照、发送、
        识别全都照常工作，答案在后台照写不误，切回来就能看到。
        """
        self._camera_only = not self._camera_only
        on = self._camera_only
        # 藏掉答案和解析，布局会把整块区域让给取景卡片
        self._panel.setVisible(not on)
        self._think_card.setVisible(not on)
        self._preview_card.set_title("取景 · 全屏" if on else "取景")
        self._notify(
            "全屏取景：空格拍照、回车发送照常，再按 Ctrl 返回。" if on
            else "已返回三面板。", 4000,
        )

    def _update_focus_highlight(self) -> None:
        self._panel.set_focused(self._focus == "answer")
        self._think_card.set_focused(self._focus == "analysis")

    def _page(self, direction: str) -> None:
        if self._focus == "answer":
            if direction == "up":
                self._panel.scroll_up()
            else:
                self._panel.scroll_down()
        else:
            bar = self._think_view.verticalScrollBar()
            step = max(1, bar.pageStep())
            offset = -step if direction == "up" else step
            bar.setValue(bar.value() + offset)

    # ---- 摄像头 ----

    def _start_camera(self) -> None:
        cam = self._config.camera
        self._camera = CameraWorker(cam.index, cam.width, cam.height, cam.fps, self)
        self._camera.frame_ready.connect(self._on_frame)
        self._camera.opened.connect(self._on_camera_opened)
        self._camera.failed.connect(self._on_camera_failed)
        self._camera.notice.connect(lambda msg: self._notify(msg, 8000))
        self._camera.start()

    def _start_device_scan(self) -> None:
        """摄像头打开成功或失败之后才枚举，避免和采集线程抢设备。"""
        if self._scan_started:
            return
        self._scan_started = True
        skip = (self._camera.index,) if self._camera.isRunning() else ()
        self._scanner = DeviceScanner(skip, self)
        self._scanner.found.connect(self._on_devices_found)
        self._scanner.start()

    def _on_frame(self, frame: np.ndarray) -> None:
        self._latest = frame
        self._preview.show_frame(frame)

    def _on_camera_opened(self, index: int, width: int, height: int) -> None:
        self._resolution_label.setText(f"{width}×{height}")
        self._preview.set_hint("等待画面…")
        self._set_state("空闲", "idle")
        self._sync_device_box(index)
        self._start_device_scan()

    def _on_camera_failed(self, message: str) -> None:
        self._latest = None
        self._preview.set_hint(message)
        self._set_state("摄像头异常", "error")
        self._start_device_scan()

    def _sync_device_box(self, index: int) -> None:
        """让下拉框显示实际在用的设备（可能因回退而不是配置里那个）。"""
        if self._device_box.findData(index) < 0:
            self._device_box.blockSignals(True)
            self._device_box.addItem(f"摄像头 {index}", index)
            self._device_box.blockSignals(False)
        self._device_box.blockSignals(True)
        self._device_box.setCurrentIndex(self._device_box.findData(index))
        self._device_box.blockSignals(False)

    def _on_devices_found(self, devices: list) -> None:
        if not devices:
            return
        current = self._device_box.currentData()
        self._device_box.blockSignals(True)
        self._device_box.clear()
        for index in devices:
            self._device_box.addItem(f"摄像头 {index}", index)
        if current in devices:
            self._device_box.setCurrentIndex(devices.index(current))
        elif current is not None:
            # 正在用的设备没被扫到（多半是它自己占着），也得留在列表里。
            self._device_box.addItem(f"摄像头 {current}", current)
            self._device_box.setCurrentIndex(self._device_box.count() - 1)
        self._device_box.blockSignals(False)

    def _on_device_changed(self, _: int) -> None:
        index = self._device_box.currentData()
        if index is None:
            return
        self._latest = None
        self._preview.unfreeze()
        self._preview.set_hint(f"正在切换到摄像头 {index}…")
        self._camera.request_device(int(index))

    def _tick_flash(self) -> None:
        if not self._preview.decay_flash():
            self._flash_timer.stop()

    # ---- 模型切换 ----

    def _model_tooltip(self) -> str:
        choices = self._config.model_choices
        if len(choices) <= 1:
            return (
                f"当前模型：{self._config.model.name}\n\n"
                "想用 Shift 切换，请在 config.toml 的 [model].model_names 里\n"
                "用逗号填写至少两个模型，例如：\n"
                '  model_names = "快速=ep-aaa, 深度=ep-bbb"'
            )
        lines = [f"Shift 循环切换（{len(choices)} 个）："]
        lines += [f"  {label}  →  {ident}" for label, ident in choices]
        return "\n".join(lines)

    def _cycle_model(self) -> None:
        choices = self._config.model_choices
        if len(choices) <= 1:
            self._notify(
                "只配置了 1 个模型；在 config.toml 的 [model].model_names 里"
                "逗号分隔填多个即可用 Shift 切换。", 6000,
            )
            return

        idents = [ident for _, ident in choices]
        try:
            idx = idents.index(self._config.model.name)
        except ValueError:
            idx = -1
        label, ident = choices[(idx + 1) % len(choices)]

        self._config.model.name = ident
        self._model_chip.setText(label)
        self._model_chip.setToolTip(self._model_tooltip())
        self._notify(f"已切换模型：{label}（{ident}）", 4000)

    # ---- 键盘事件 ----

    def _tap_actions(self) -> dict:
        """单击（按下后没碰别的键就松开）修饰键 → 动作。"""
        return {
            Qt.Key_Shift: self._cycle_model,
            Qt.Key_Alt: self._toggle_focus,
            Qt.Key_Control: self._toggle_camera_only,
        }

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        """全局捕获 Shift / Alt 的单击。

        装在 QApplication 上而不是重写 keyPressEvent：焦点通常在 QTextBrowser
        或 QComboBox 上，主窗口的 keyPressEvent 根本收不到这些键。

        「单击」= 按下后没碰任何别的键就松开。中途按了别的键（Alt+Tab、
        Shift+退格之类）就取消，免得组合键顺带触发。

        注意：装在 QApplication 上的过滤器，**同一次按键会被投递很多遍**——事件
        沿着 viewport → QTextBrowser → 卡片 → 主窗口 一层层往上传，每一层都会
        再经过这里一次（实测一次 Alt 走 6 遍）。所以判断「按下了另一个修饰键」
        必须比较键值，不能只看 _tap_key 是不是非空，否则第 2 次重复投递就把
        自己的 armed 状态清掉了——Alt 失效正是这么来的。
        """
        kind = event.type()
        actions = self._tap_actions()

        if kind == QEvent.KeyPress:
            key = event.key()
            # 字号在这里处理而不是用 QShortcut：+ 号要按 Shift+= 才打得出，
            # QShortcut 对「带 Shift 的 Key_Plus」匹配得并不可靠。
            if key in (Qt.Key_Plus, Qt.Key_Equal):
                self._tap_key = None
                self._adjust_font(1)
                return True
            if key in (Qt.Key_Minus, Qt.Key_Underscore):
                self._tap_key = None
                self._adjust_font(-1)
                return True
            # Tab 也只能在这里截：Qt 的焦点系统会先把 Tab 拿去做控件间跳转，
            # QShortcut 根本轮不到。返回 True 顺便挡住那个跳转。
            # 带 Alt/Ctrl 的不算——Alt+Tab 是系统切窗口，不该顺手换了版面。
            combo = event.modifiers() & (Qt.AltModifier | Qt.ControlModifier)
            if key in (Qt.Key_Tab, Qt.Key_Backtab) and not combo:
                self._tap_key = None
                self._swap_panels()
                return True
            if key in actions:
                if not event.isAutoRepeat():
                    # 同一个键被重复投递要保持 armed，只有真换了另一个修饰键才取消
                    self._tap_key = key if self._tap_key in (None, key) else None
            else:
                # 按了普通键，这次就不算「单击修饰键」了
                self._tap_key = None
        elif kind == QEvent.KeyRelease:
            key = event.key()
            if key in actions and not event.isAutoRepeat():
                armed, self._tap_key = self._tap_key, None
                if armed == key:
                    actions[key]()
                    # 吃掉这次松开，顺便挡住 Windows 上 Alt 唤起窗口菜单。
                    return True
        elif kind == QEvent.Shortcut:
            # 快捷键（Ctrl+C 之类）会被快捷键系统截胡，那个字母键的 KeyPress
            # 根本到不了这里。只看按键的话 _tap_key 会一直armed 着，松开 Ctrl
            # 就误触发了。快捷键一旦命中，这次就不算单击。
            self._tap_key = None
        elif kind == QEvent.ShortcutOverride:
            if event.key() not in actions:
                self._tap_key = None
        elif kind in (QEvent.MouseButtonPress, QEvent.WindowDeactivate):
            # 失焦时 release 可能收不到，别让状态卡住。
            self._tap_key = None
        return super().eventFilter(obj, event)

    # ---- 搜题流程 ----

    def trigger_capture(self) -> None:
        """空格：拍一张加入待发送队列，不发请求。"""
        if self._solver is not None and self._solver.isRunning():
            self._notify("正在识别中，稍等一下。", 3000)
            return
        if self._latest is None:
            self._notify("还没有拿到画面，检查一下摄像头。", 4000)
            return

        limit = self._config.capture.max_images
        if len(self._pending_frames) >= limit:
            self._notify(
                f"一次最多 {limit} 张，先按回车发送，或按退格删掉一张。", 5000)
            return

        frame = self._latest.copy()
        processed = enhance(
            frame,
            contrast=self._config.capture.enhance_contrast,
            sharpen=self._config.capture.enhance_sharpen,
        )
        try:
            jpeg = encode_jpeg(processed, self._config.capture.max_edge,
                               self._config.capture.jpeg_quality)
        except Exception as exc:
            self._panel.show_error(f"图片编码失败：{exc}")
            return

        self._pending_frames.append(frame)
        self._pending_jpegs.append(jpeg)

        # 定格一下给个「拍到了」的反馈，随即回到实时画面好取下一张景。
        if self._config.ui.freeze_on_capture:
            self._preview.freeze(frame)
            self._flash_timer.start()
            QTimer.singleShot(550, self._unfreeze_for_next)

        count = len(self._pending_frames)
        self._sync_pending()
        self._notify(f"已拍第 {count} 张；继续按空格加拍，回车发送。", 4000)

    def _unfreeze_for_next(self) -> None:
        """拍完短暂定格后恢复实时预览；正在识别时不要抢画面。"""
        if self._solver is None or not self._solver.isRunning():
            self._preview.unfreeze()

    def drop_last(self) -> None:
        """退格：删掉最近拍的那张。连按可以一张张退回去。"""
        if not self._pending_frames:
            self._notify("没有待发送的照片。", 2500)
            return
        self._pending_frames.pop()
        self._pending_jpegs.pop()
        self._preview.unfreeze()
        left = len(self._pending_frames)
        self._sync_pending()
        self._notify(
            "已删掉最后一张，队列已清空。" if left == 0
            else f"已删掉最后一张，还剩 {left} 张。", 3000,
        )

    def clear_pending(self) -> None:
        """Shift+退格：整批清空重拍。"""
        if not self._pending_frames:
            self._notify("没有待发送的照片。", 2500)
            return
        count = len(self._pending_frames)
        self._pending_frames.clear()
        self._pending_jpegs.clear()
        self._preview.unfreeze()
        self._sync_pending()
        self._notify(f"已清空 {count} 张，重新拍吧。", 3000)

    def send_batch(self) -> None:
        """回车：把待发送的照片一起交给模型。"""
        if self._solver is not None and self._solver.isRunning():
            self._notify("正在识别中，稍等一下。", 3000)
            return
        if not self._pending_frames:
            self._notify("还没有拍照片，先按空格拍一张。", 3500)
            return

        jpegs = list(self._pending_jpegs)
        if self._config.capture.save_captures:
            self._save_capture(jpegs)

        self._last_sent_jpegs = jpegs
        self._current_jpegs = jpegs
        self._current_answer = ""
        self._current_reasoning = ""
        self._history_index = -1
        self._clear_analysis()
        self._question_count += 1
        self._question_label.setText(f"第 {self._question_count} 题")

        # 队列交出去了就清空，缩略图条随之变回提示语。
        self._pending_frames.clear()
        self._pending_jpegs.clear()
        self._sync_pending()
        self._run_solver(jpegs)

    def _sync_pending(self) -> None:
        """把待发送队列的状态同步到缩略图条、计数和按钮上。"""
        count = len(self._pending_frames)
        limit = self._config.capture.max_images
        self._strip.set_frames(self._pending_frames)
        self._pending_label.setText(f"待发送 {count} / {limit}" if count else "")
        self._send_btn.setText(f"发送 {count} 张" if count else "发送")
        busy = self._solver is not None and self._solver.isRunning()
        self._send_btn.setEnabled(count > 0 and not busy)

    def _retry(self) -> None:
        if self._solver is not None and self._solver.isRunning():
            return
        if not self._last_sent_jpegs:
            self._notify("还没有发送过照片。", 3000)
            return
        self._current_jpegs = self._last_sent_jpegs
        self._history_index = -1
        self._clear_analysis()
        self._run_solver(self._last_sent_jpegs)

    def _run_solver(self, jpegs: list[bytes]) -> None:
        self._panel.begin()
        self._capture_btn.setEnabled(False)
        self._send_btn.setEnabled(False)
        self._set_state("识别中", "busy")

        self._solver = SolveWorker(self._config, jpegs, self)
        self._solver.reasoning.connect(self._on_reasoning_chunk)
        self._solver.chunk.connect(self._on_answer_chunk)
        self._solver.done.connect(self._on_solved)
        self._solver.failed.connect(self._on_solve_failed)
        self._solver.finished.connect(self._on_solver_finished)
        self._solver.start()

    def _on_reasoning_chunk(self, text: str) -> None:
        self._current_reasoning += text

    def _on_answer_chunk(self, text: str) -> None:
        self._current_answer += text
        self._panel.append_chunk(text)

    def _on_solved(self, elapsed: float, usage: str) -> None:
        self._panel.finish(elapsed, usage)
        self._save_history_entry(elapsed, usage)

    def _on_solve_failed(self, message: str) -> None:
        self._panel.show_error(message)
        self._save_history_entry(0.0, "", error=message)

    def _on_solver_finished(self) -> None:
        self._capture_btn.setEnabled(True)
        self._set_state("空闲", "idle")
        self._panel.enable_retry(bool(self._last_sent_jpegs))
        self._sync_pending()
        if self._preview.is_frozen:
            self._preview.unfreeze()
        # 全屏取景时答案是看不见的，提醒一声免得干等
        if self._camera_only:
            self._notify("识别完成，按 Ctrl 返回查看答案。", 6000)

    def _on_analysis_ready(self, analysis: str) -> None:
        self._current_analysis = analysis
        self._render_analysis()

    def _render_analysis(self) -> None:
        """按当前解析字号重画解析区。"""
        if self._current_analysis:
            self._think_view.setHtml(
                render_analysis(self._current_analysis, self._analysis_font_size)
            )
        else:
            self._think_view.setHtml(analysis_placeholder(self._analysis_font_size))

    def _clear_analysis(self) -> None:
        """清空解析区，留一句占位文案而不是一整块黑。"""
        self._current_analysis = ""
        self._render_analysis()

    # ---- 字号 ----

    def _adjust_font(self, delta: int) -> None:
        """+/- 只调右侧那块大面板里的内容。

        右边是当前主要在读的东西，左下角那块是余光扫的，两者需要的字号本来就
        不一样。配合 Tab：想细看哪个就把哪个换到右边，再放大。
        """
        analysis_on_right = self._swapped
        label = "解析" if analysis_on_right else "答案"
        current = (self._analysis_font_size if analysis_on_right
                   else self._answer_font_size)

        size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, current + delta))
        if size == current:
            edge = "最大" if delta > 0 else "最小"
            self._notify(f"{label}已经是{edge}字号（{size}pt）。", 2500)
            return

        if analysis_on_right:
            self._analysis_font_size = size
            self._render_analysis()
        else:
            self._answer_font_size = size
            self._panel.set_font_size(size)
        self._notify(f"{label}字号 {size}pt（右侧面板；Tab 可换位）", 3500)

    # ---- 历史导航 ----

    def _save_history_entry(
        self, elapsed: float, usage: str,
        error: str = "", cancelled: bool = False,
    ) -> None:
        entry = HistoryEntry(
            timestamp=dt.datetime.now(),
            answer=self._current_answer or ("(已取消)" if cancelled else ""),
            reasoning=self._current_reasoning,
            elapsed=elapsed,
            usage=usage,
            error=error,
            jpegs=list(self._current_jpegs) if self._config.history.save_jpeg else [],
        )
        self._history.add(entry)
        self._history_index = len(self._history) - 1
        self._question_label.setText(f"第 {self._question_count} 题")

    def _history_prev(self) -> None:
        if len(self._history) == 0:
            return
        if self._history_index <= 0:
            self._notify("已经是第一条。", 2000)
            return
        self._history_index -= 1
        self._show_history_at(self._history_index)

    def _history_next(self) -> None:
        if len(self._history) == 0:
            return
        if self._history_index >= len(self._history) - 1:
            self._notify("已经是最新。", 2000)
            return
        self._history_index += 1
        self._show_history_at(self._history_index)

    def _show_history_at(self, index: int) -> None:
        entry = self._history[index]
        if entry.is_error:
            self._panel.set_status(f"历史 · {entry.timestamp.strftime('%H:%M:%S')} · 失败")
            self._panel.answer_text = f"## ⚠ 请求失败\n\n{entry.error}"
        else:
            self._panel.set_status(f"历史 · {entry.timestamp.strftime('%H:%M:%S')}")
            self._panel.answer_text = entry.answer
        _, analysis = split_answer_analysis(entry.answer)
        if analysis:
            self._on_analysis_ready(analysis)
        else:
            self._clear_analysis()
        parts = []
        if entry.elapsed:
            parts.append(f"{entry.elapsed:.1f}s")
        if entry.usage:
            parts.append(entry.usage)
        self._panel.set_meta("  ·  ".join(parts))
        self._panel.set_nav_info(f"{self._history_index + 1} / {len(self._history)}")

    # ---- 其他 ----

    def _save_capture(self, jpegs: list[bytes]) -> None:
        """把整批存到 captures/。同一批共用时间戳前缀，加 -1 -2 区分顺序。"""
        try:
            CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
            for i, jpeg in enumerate(jpegs, start=1):
                suffix = f"-{i}" if len(jpegs) > 1 else ""
                (CAPTURE_DIR / f"{stamp}{suffix}.jpg").write_bytes(jpeg)
        except OSError as exc:
            self._notify(f"截图保存失败：{exc}", 4000)

    def _copy_answer(self) -> None:
        text = self._panel.answer_text
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self._notify("答案已复制到剪贴板。", 2500)

    # ---- 退出 ----

    def closeEvent(self, event) -> None:  # noqa: N802
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        if self._solver is not None and self._solver.isRunning():
            self._solver.cancel()
            self._solver.wait(1500)
        self._camera.stop()
        self._camera.wait(2000)
        if self._scanner is not None:
            self._scanner.wait(3000)
        super().closeEvent(event)
