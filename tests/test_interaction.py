"""交互链路测试：空格触发拍照、Esc 中断、错误提示，全部不联网不开摄像头。

运行：python tests/test_interaction.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import os  # noqa: E402

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np  # noqa: E402

import ask_assistant.camera as camera_mod  # noqa: E402
import ask_assistant.ui.main_window as mw_mod  # noqa: E402

camera_mod.CameraWorker.run = lambda self: None
mw_mod.DeviceScanner.run = lambda self: None

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication, QTextBrowser  # noqa: E402

from ask_assistant.config import (  # noqa: E402
    AppConfig,
    CameraConfig,
    CaptureConfig,
    ConfigError,
    HistoryConfig,
    ModelConfig,
    UiConfig,
)
from ask_assistant.solver import SolveWorker, _friendly_error  # noqa: E402
from ask_assistant.ui.main_window import MainWindow  # noqa: E402

results: dict[str, bool] = {}


def check(name: str, ok: bool) -> None:
    results[name] = bool(ok)


class FakeSolver(SolveWorker):
    """替换掉真正的网络请求，直接吐出预置分片。"""

    started_count = 0
    last_jpegs: list = []

    def run(self):
        FakeSolver.started_count += 1
        FakeSolver.last_jpegs = list(self._jpegs)
        self.chunk.emit("## 答案\n\n1. B\n")
        self.done.emit(1.23, "输入 100 / 输出 20 tokens")


def make_window() -> MainWindow:
    config = AppConfig(
        model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
        capture=CaptureConfig(save_captures=False), history=HistoryConfig(),
        ui=UiConfig(),
    )
    window = MainWindow(config)
    window.show()
    window._latest = np.full((720, 1280, 3), 200, dtype=np.uint8)
    return window


def test_shortcuts(window: MainWindow) -> None:
    from PySide6.QtGui import QShortcut
    bound = {s.key().toString() for s in window.findChildren(QShortcut)}
    for expected in ("Space", "Return", "Enter", "Esc", "Left", "Right", "Up",
                     "Down", "Backspace"):
        check(f"已绑定快捷键 {expected}", any(expected in k for k in bound))
    check("已绑定复制快捷键", QKeySequence(QKeySequence.Copy).toString() in bound)
    check("Shift+退格 已绑定清空", "Shift+Backspace" in bound)


def _drain(window: MainWindow) -> None:
    QApplication.processEvents()
    if window._solver is not None:
        window._solver.wait(2000)
    QApplication.processEvents()


def test_capture_queues_without_sending(window: MainWindow) -> None:
    """空格只入队，不发请求——这是多图流程的核心。"""
    mw_mod.SolveWorker = FakeSolver
    before = FakeSolver.started_count

    window.trigger_capture()
    check("拍一张后队列有 1 张", len(window._pending_jpegs) == 1)
    check("拍照没有触发请求", FakeSolver.started_count == before)

    window._latest = np.full((720, 1280, 3), 160, dtype=np.uint8)
    window.trigger_capture()
    check("再拍一张后队列有 2 张", len(window._pending_jpegs) == 2)
    check("缩略图条同步了 2 张", len(window._strip._thumbs) == 2)
    check("发送按钮已可用", window._send_btn.isEnabled())
    check("发送按钮显示张数", "2" in window._send_btn.text())
    check("仍然没有发请求", FakeSolver.started_count == before)


def test_backspace_drops_and_clears(window: MainWindow) -> None:
    window.drop_last()
    check("退格删掉一张", len(window._pending_jpegs) == 1)

    window._latest = np.full((720, 1280, 3), 140, dtype=np.uint8)
    window.trigger_capture()
    window.trigger_capture()
    check("重新攒到 3 张", len(window._pending_jpegs) == 3)

    window.clear_pending()
    check("Shift+退格 清空了队列", window._pending_jpegs == [])
    check("清空后缩略图也空了", window._strip._thumbs == [])
    check("清空后发送按钮禁用", not window._send_btn.isEnabled())


def test_enter_sends_whole_batch(window: MainWindow) -> None:
    mw_mod.SolveWorker = FakeSolver
    window._latest = np.full((720, 1280, 3), 200, dtype=np.uint8)
    window.trigger_capture()
    window.trigger_capture()
    before = FakeSolver.started_count

    window.send_batch()
    check("发送后队列立刻清空", window._pending_jpegs == [])

    # solver 跑在独立线程里，计数要等它真正执行完才准
    _drain(window)
    check("回车触发了搜题", FakeSolver.started_count == before + 1)
    check("两张一起送出", len(FakeSolver.last_jpegs) == 2)
    check("答案已写入面板", "1. B" in window._panel.answer_text)
    check("完成后按钮已恢复", window._capture_btn.isEnabled())
    check("完成后解除定格", not window._preview.is_frozen)
    check("状态为完成", window._panel._status.text() == "完成")
    check("历史里存了 2 张图", len(window._history[-1].jpegs) == 2)


def test_solver_builds_multi_image_message() -> None:
    """多图时消息体里要有多个 image_url，且文案说明它们是一组。"""
    config = AppConfig(model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
                       capture=CaptureConfig(), history=HistoryConfig(), ui=UiConfig())
    worker = SolveWorker(config, [b"aaa", b"bbb", b"ccc"])
    content = worker._messages()[1]["content"]
    images = [c for c in content if c["type"] == "image_url"]
    texts = [c for c in content if c["type"] == "text"]
    check("三张图产生三个 image_url", len(images) == 3)
    check("文字块排在图片之后", content[-1]["type"] == "text")
    check("多图提示说明是同一道题", "3 张" in texts[0]["text"])

    single = SolveWorker(config, [b"aaa"])
    single_text = single._messages()[1]["content"][-1]["text"]
    check("单图用单图提示词", "张照片是同一道" not in single_text)


def test_no_frame_guard(window: MainWindow) -> None:
    window._latest = None
    before = FakeSolver.started_count
    window.trigger_capture()
    check("无画面时不入队", FakeSolver.started_count == before
          and window._pending_jpegs == [])
    window.send_batch()
    check("空队列时不发请求", FakeSolver.started_count == before)


def test_max_images_guard() -> None:
    config = AppConfig(
        model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
        capture=CaptureConfig(save_captures=False, max_images=2),
        history=HistoryConfig(), ui=UiConfig(),
    )
    window = MainWindow(config)
    window.show()
    window._latest = np.full((720, 1280, 3), 200, dtype=np.uint8)
    for _ in range(4):
        window.trigger_capture()
    check("超过 max_images 不再入队", len(window._pending_jpegs) == 2)
    check("超限时给出提示", "最多" in window._toast.text())
    window.close()


def test_retry_uses_last_batch(window: MainWindow) -> None:
    mw_mod.SolveWorker = FakeSolver
    before = FakeSolver.started_count
    window._retry()
    _drain(window)
    check("重试复用了上一批图", FakeSolver.started_count == before + 1)
    check("重试送的还是 2 张", len(FakeSolver.last_jpegs) == 2)


def test_encode_downscales() -> None:
    frame = np.full((2160, 3840, 3), 128, dtype=np.uint8)
    jpeg = camera_mod.encode_jpeg(frame, max_edge=1600, quality=88)
    import cv2
    decoded = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    check("超大图已缩放到长边 1600", max(decoded.shape[:2]) == 1600)
    check("缩放保持了 16:9 比例", decoded.shape[0] == 900)
    check("JPEG 体积合理(<1MB)", len(jpeg) < 1_000_000)


def test_error_messages() -> None:
    class Err(Exception):
        status_code = 401

    check("401 给出 Key 修复指引", "API Key" in _friendly_error(Err(), "m", "u"))

    class NotFound(Exception):
        status_code = 404

    msg = _friendly_error(NotFound(), "doubao-seed-1-6-vision", "u")
    check("404 提示要填完整模型 ID", "完整模型 ID" in msg and "doubao-seed-1-6-vision" in msg)

    class Rate(Exception):
        status_code = 429

    check("429 提示稍后重试", "429" in _friendly_error(Rate(), "m", "u"))


def test_history_navigation(window: MainWindow) -> None:
    """测试左右键切换历史记录。"""
    from ask_assistant.history import HistoryEntry
    import datetime as dt
    # 手动添加几条历史记录
    window._history.add(HistoryEntry(
        timestamp=dt.datetime.now(), answer="答案1", reasoning="思考1"))
    window._history.add(HistoryEntry(
        timestamp=dt.datetime.now(), answer="答案2", reasoning="思考2"))
    window._history_index = len(window._history) - 1

    # ← 键：切换到更早的
    window._history_prev()
    check("← 切换到了上一条", window._history_index == len(window._history) - 2)
    check("答案已更新", "答案1" in window._panel.answer_text)

    # → 键：切换回更新的
    window._history_next()
    check("→ 切换到了下一条", window._history_index == len(window._history) - 1)
    check("答案已更新2", "答案2" in window._panel.answer_text)

    # 边界检查
    window._history_index = 0
    window._history_prev()
    check("← 不会越界", window._history_index == 0)

    window._history_index = len(window._history) - 1
    window._history_next()
    check("→ 不会越界", window._history_index == len(window._history) - 1)


def test_scroll_shortcuts(window: MainWindow) -> None:
    """测试上下键滚动（仅验证不崩溃）。"""
    window._panel.answer_text = "## 测试\n\n" + "内容\n" * 100
    QApplication.processEvents()
    window._panel.scroll_down()
    window._panel.scroll_up()
    check("上下键滚动不崩溃", True)


def _tap(widget, key: int, modifiers=Qt.NoModifier) -> None:
    """把一次真实的按下+松开发给控件，走完整的事件分发链路。"""
    for kind in (QEvent.KeyPress, QEvent.KeyRelease):
        QApplication.sendEvent(widget, QKeyEvent(kind, key, modifiers))


def test_shift_cycles_model() -> None:
    """Shift 单击切模型。

    这条以前是坏的：主窗口重写 keyPressEvent 收不到事件——焦点在 QTextBrowser
    上，键盘事件根本到不了 QMainWindow。现在靠 QApplication 级事件过滤器。
    """
    config = AppConfig(
        model=ModelConfig(api_key="dummy", name="model-a",
                          model_names="model-a, 深度=model-b"),
        camera=CameraConfig(), capture=CaptureConfig(save_captures=False),
        history=HistoryConfig(), ui=UiConfig(),
    )
    window = MainWindow(config)
    window.show()

    check("配置解析出 2 个模型", len(config.model_choices) == 2)
    check("别名被解析出来", config.model_choices[1][0] == "深度")

    # 关键：焦点放在答案区（真实使用时就是这样），而不是主窗口上。
    focus_target = window._panel._view
    focus_target.setFocus()

    _tap(focus_target, Qt.Key_Shift, Qt.ShiftModifier)
    check("Shift 切到了第 2 个模型", config.model.name == "model-b")
    check("顶栏芯片显示别名", window._model_chip.text() == "深度")

    _tap(focus_target, Qt.Key_Shift, Qt.ShiftModifier)
    check("Shift 循环回第 1 个模型", config.model.name == "model-a")

    # 组合键不该顺带切模型
    QApplication.sendEvent(
        focus_target, QKeyEvent(QEvent.KeyPress, Qt.Key_Shift, Qt.ShiftModifier))
    QApplication.sendEvent(
        focus_target, QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.ShiftModifier))
    QApplication.sendEvent(
        focus_target, QKeyEvent(QEvent.KeyRelease, Qt.Key_Shift, Qt.NoModifier))
    check("Shift+空格 不切模型", config.model.name == "model-a")

    window.close()


def test_font_size_keys() -> None:
    """+ / - 实时调答案区字号，并且不影响界面外壳。"""
    config = AppConfig(
        model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
        capture=CaptureConfig(save_captures=False), history=HistoryConfig(),
        ui=UiConfig(font_size=20),
    )
    window = MainWindow(config)
    window.show()
    target = window._panel._view
    target.setFocus()

    check("默认字号取自配置", window._panel.font_size == 20)

    # Shift+= 打出的是 Key_Plus，裸 = 键是 Key_Equal，两个都要认
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_Plus, Qt.ShiftModifier))
    check("+ 放大字号", window._panel.font_size == 21)
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_Equal, Qt.NoModifier))
    check("= 也放大字号", window._panel.font_size == 22)
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_Minus, Qt.NoModifier))
    check("- 缩小字号", window._panel.font_size == 21)

    # 上下边界
    for _ in range(60):
        QApplication.sendEvent(
            target, QKeyEvent(QEvent.KeyPress, Qt.Key_Plus, Qt.NoModifier))
    check("放大到上限就停住", window._panel.font_size == 40)
    for _ in range(60):
        QApplication.sendEvent(
            target, QKeyEvent(QEvent.KeyPress, Qt.Key_Minus, Qt.NoModifier))
    check("缩小到下限就停住", window._panel.font_size == 12)

    check("Shift+= 没有顺带切模型", window._config.model.name == ModelConfig().name)
    window.close()


def test_font_size_rerenders_content() -> None:
    """改字号后已显示的答案要按新字号重渲染，而不是被清空。"""
    config = AppConfig(
        model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
        capture=CaptureConfig(save_captures=False), history=HistoryConfig(),
        ui=UiConfig(font_size=20),
    )
    window = MainWindow(config)
    window.show()
    # 不用 "1. B"：它会被渲染成有序列表，toPlainText() 拿不到 "1." 这个序号标记
    window._panel.answer_text = "## 答案\n\n选 B 项\n\n## 解析\n\n因为如此。"
    QApplication.processEvents()

    window._adjust_font(6)
    check("字号已变", window._panel.font_size == 26)
    check("答案内容还在", "选 B 项" in window._panel._view.toPlainText())
    check("解析内容还在", "因为如此" in window._think_view.toPlainText())
    check("配置里的默认值没被改写", config.ui.font_size == 20)
    window.close()


def test_font_size_actually_changes_rendering() -> None:
    """字号必须真的影响渲染结果，而不只是改了个数字。

    这条是补一个静默 bug：之前字号写在 <style> 的 body 选择器里，Qt 的富文本
    引擎根本不认，填 12 还是 40 渲染出来一模一样，而所有测试照样绿。
    """
    from ask_assistant.render import render_answer
    from ask_assistant.ui.answer_panel import analysis_placeholder, idle_html
    from ask_assistant.ui.theme import stylesheet

    md = "选 B 项\n\n## 解析\n\n- 要点一\n\n```python\nx = 1\n```"

    def height(html: str) -> float:
        view = QTextBrowser()
        view.resize(900, 600)
        view.setStyleSheet(stylesheet())  # 控件样式表在场，容易把字号覆盖掉
        view.setHtml(html)
        view.show()
        QApplication.processEvents()
        return view.document().size().height()

    small, large = height(render_answer(md, 12)), height(render_answer(md, 32))
    check("答案区字号真的生效", large > small * 1.3)
    check("解析占位字号真的生效",
          height(analysis_placeholder(40)) > height(analysis_placeholder(12)) * 1.3)

    # 待机页是使用说明，跟到 _IDLE_MAX_PT 就封顶，否则字号调大会撑爆卡片
    check("待机页字号在上限内会变大", height(idle_html(15)) > height(idle_html(11)))
    check("待机页字号超过上限就封顶", height(idle_html(40)) == height(idle_html(15)))


def test_alt_toggles_focus() -> None:
    """Alt 单击接替原来回车的功能：在答案区和解析区之间切换。"""
    config = AppConfig(
        model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
        capture=CaptureConfig(save_captures=False), history=HistoryConfig(),
        ui=UiConfig(),
    )
    window = MainWindow(config)
    window.show()
    target = window._panel._view
    target.setFocus()

    check("初始焦点在答案区", window._focus == "answer")
    _tap(target, Qt.Key_Alt, Qt.AltModifier)
    check("Alt 切到解析区", window._focus == "analysis")
    _tap(target, Qt.Key_Alt, Qt.AltModifier)
    check("Alt 再切回答案区", window._focus == "answer")

    # Alt+Tab 这类组合不该顺带切区域
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_Alt, Qt.AltModifier))
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.AltModifier))
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyRelease, Qt.Key_Alt, Qt.NoModifier))
    check("Alt+Tab 不切区域", window._focus == "answer")
    window.close()


def _make_plain_window(**ui_kwargs) -> MainWindow:
    config = AppConfig(
        model=ModelConfig(api_key="dummy"), camera=CameraConfig(),
        capture=CaptureConfig(save_captures=False), history=HistoryConfig(),
        ui=UiConfig(**ui_kwargs),
    )
    window = MainWindow(config)
    window.show()
    return window


def _replay_real_tap(window: MainWindow, key: int, modifier) -> int:
    """按真机上抓到的事件序列回放一次修饰键单击，返回被消费的次数。

    真实序列（Windows + PySide6 实测，用 keybd_event 打真键抓的）是：
        ShortcutOverride(键) ×6 → KeyPress(键) ×6 → KeyRelease(键) ×6
    每个物理按键会沿 viewport → QTextBrowser → 卡片 → 主窗口 一路上传，
    装在 QApplication 上的过滤器每层都会再过一遍，所以是 6 份而不是 1 份。
    """
    for kind in (QEvent.ShortcutOverride, QEvent.KeyPress):
        ev = QKeyEvent(kind, key, modifier)
        for _ in range(6):
            window.eventFilter(window, ev)
    release = QKeyEvent(QEvent.KeyRelease, key, Qt.NoModifier)
    return [window.eventFilter(window, release) for _ in range(6)].count(True)


def test_modifier_tap_survives_duplicate_delivery() -> None:
    """回放真机事件序列：重复投递不能把 armed 状态清掉。

    这条是补 Alt 失效的坑。事件每层都会再进一次 eventFilter（实测一次 Alt 走
    6 遍），原来的判断只看 _tap_key 非空就认为「按了另一个修饰键」，第 2 遍就
    把自己取消了。单次投递的测试完全测不出来，必须按真实的重复次数回放。
    """
    window = _make_plain_window()

    fired = _replay_real_tap(window, Qt.Key_Alt, Qt.AltModifier)
    check("重复投递后 Alt 仍然生效", window._focus == "analysis")
    check("Alt 只触发一次", fired == 1)

    _replay_real_tap(window, Qt.Key_Control, Qt.ControlModifier)
    check("重复投递后 Ctrl 仍然生效", window._camera_only)

    before = window._config.model.name
    _replay_real_tap(window, Qt.Key_Shift, Qt.ShiftModifier)
    check("重复投递后 Shift 仍有反应",
          window._config.model.name != before or "model_names" in window._toast.text())
    window.close()


def test_swallowed_shortcut_key_cancels_tap() -> None:
    """被快捷键系统吃掉的按键也要能取消单击判定。

    Ctrl+C 命中复制快捷键时，字母 C 的 KeyPress 根本到不了事件过滤器——
    只会看到 ShortcutOverride(C) 和 Shortcut。如果只盯着 KeyPress，_tap_key
    会一直 armed，松开 Ctrl 就误切成全屏取景了。
    """
    window = _make_plain_window()
    ctrl_press = QKeyEvent(QEvent.KeyPress, Qt.Key_Control, Qt.ControlModifier)
    for _ in range(6):
        window.eventFilter(window, ctrl_press)
    check("Ctrl 按下后已 armed", window._tap_key == Qt.Key_Control)

    # 复制快捷键命中：只有 ShortcutOverride，没有 C 的 KeyPress
    window.eventFilter(
        window, QKeyEvent(QEvent.ShortcutOverride, Qt.Key_C, Qt.ControlModifier))
    check("命中快捷键后取消 armed", window._tap_key is None)

    release = QKeyEvent(QEvent.KeyRelease, Qt.Key_Control, Qt.NoModifier)
    for _ in range(6):
        window.eventFilter(window, release)
    check("Ctrl+C 不会误切全屏取景", not window._camera_only)
    window.close()


def test_ctrl_toggles_camera_only() -> None:
    """Ctrl 单击只留取景大画面，再按一次还原。"""
    window = _make_plain_window()
    target = window._panel._view
    target.setFocus()

    check("默认是三面板", not window._camera_only)
    _tap(target, Qt.Key_Control, Qt.ControlModifier)
    QApplication.processEvents()
    check("Ctrl 进入全屏取景", window._camera_only)
    check("答案面板已隐藏", not window._panel.isVisible())
    check("解析面板已隐藏", not window._think_card.isVisible())
    check("取景卡片仍在", window._preview_card.isVisible())

    # 全屏取景下拍照 / 发送照常工作
    mw_mod.SolveWorker = FakeSolver
    window._latest = np.full((720, 1280, 3), 200, dtype=np.uint8)
    before = FakeSolver.started_count
    window.trigger_capture()
    check("全屏取景下能拍照入队", len(window._pending_jpegs) == 1)
    window.send_batch()
    _drain(window)
    check("全屏取景下能发送识别", FakeSolver.started_count == before + 1)
    check("答案照样写进了面板", "1. B" in window._panel.answer_text)

    _tap(target, Qt.Key_Control, Qt.ControlModifier)
    QApplication.processEvents()
    check("再按 Ctrl 回到三面板", not window._camera_only)
    check("答案面板恢复显示", window._panel.isVisible())

    # Ctrl+C 是复制快捷键，不该顺带切换视图
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_Control, Qt.ControlModifier))
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyPress, Qt.Key_C, Qt.ControlModifier))
    QApplication.sendEvent(
        target, QKeyEvent(QEvent.KeyRelease, Qt.Key_Control, Qt.NoModifier))
    check("Ctrl+C 不切视图", not window._camera_only)
    window.close()


def _press_key(window: MainWindow, key: int) -> bool:
    """模拟一次真实按键：事件沿控件链上传，一旦被过滤器吃掉就不再往上传。

    直接连调 6 次 eventFilter 是不对的——那会让「按下就触发」的键连触发 6 次，
    而真机上 Qt 见到 True 就停止投递，只会触发一次。
    """
    event = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)
    for _ in range(6):
        if window.eventFilter(window, event):
            QApplication.processEvents()
            return True
    QApplication.processEvents()
    return False


def test_tab_swaps_panels() -> None:
    """Tab 让答案和解析互换位置；默认答案在右、解析在左下。"""
    window = _make_plain_window()
    window.resize(1600, 950)
    QApplication.processEvents()

    check("默认没有换位标记", not window._swapped)
    check("默认解析在左、答案在右", window._think_card.x() < window._panel.x())
    check("取景和解析同在左列", window._preview_card.x() == window._think_card.x())

    check("Tab 被拦下，不做焦点跳转", _press_key(window, Qt.Key_Tab))
    check("换位标记已置位", window._swapped)
    check("Tab 后答案换到左边", window._panel.x() < window._think_card.x())
    check("换位后取景和答案同列", window._preview_card.x() == window._panel.x())
    check("取景始终在左上", window._preview_card.y() < window._panel.y())

    _press_key(window, Qt.Key_Tab)
    check("再按 Tab 换回来", window._think_card.x() < window._panel.x())
    check("换位标记已复位", not window._swapped)

    # Alt+Tab 是系统切窗口，不该顺手把版面也换了
    before = window._swapped
    window.eventFilter(
        window, QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.AltModifier))
    check("Alt+Tab 不换位", window._swapped == before)

    # 两个面板都得还在，别被 removeWidget 弄丢了
    check("答案面板仍可见", window._panel.isVisible())
    check("解析面板仍可见", window._think_card.isVisible())
    window.close()


def test_font_keys_only_affect_right_panel() -> None:
    """+/- 只调右侧那块大面板；左下角那块保持自己的字号。"""
    window = _make_plain_window(font_size=20)
    window._panel.answer_text = "## 答案\n\n选 B 项\n\n## 解析\n\n因为如此。"
    QApplication.processEvents()

    answer0, analysis0 = window._answer_font_size, window._analysis_font_size
    check("答案和解析各有各的字号", (answer0, analysis0) == (20, 16))

    _press_key(window, Qt.Key_Plus)
    check("默认时 + 放大右侧的答案", window._answer_font_size == answer0 + 1)
    check("默认时 + 不动左下的解析", window._analysis_font_size == analysis0)
    check("答案面板字号已同步", window._panel.font_size == answer0 + 1)

    _press_key(window, Qt.Key_Tab)  # 解析换到右侧
    _press_key(window, Qt.Key_Plus)
    check("换位后 + 放大右侧的解析", window._analysis_font_size == analysis0 + 1)
    check("换位后 + 不动左下的答案", window._answer_font_size == answer0 + 1)

    # 改字号不能把已有内容弄丢
    check("答案内容还在", "选 B 项" in window._panel._view.toPlainText())
    check("解析内容还在", "因为如此" in window._think_view.toPlainText())

    # 各自独立触底：解析降到下限时，答案不该跟着被拖下去
    for _ in range(60):
        _press_key(window, Qt.Key_Minus)
    check("解析可以单独降到下限", window._analysis_font_size == 12)
    check("答案不受牵连", window._answer_font_size == answer0 + 1)
    window.close()


def test_tab_blocked_in_camera_only() -> None:
    """全屏取景时两个面板都藏着，换位没有意义，给提示而不是偷偷改状态。"""
    window = _make_plain_window()
    window._toggle_camera_only()
    before = window._swapped
    window._swap_panels()
    check("全屏取景时不换位", window._swapped == before)
    check("全屏取景时给出提示", "Ctrl" in window._toast.text())
    window.close()


def test_no_horizontal_overflow() -> None:
    """长代码行必须换行，不能横向溢出——用户没有鼠标，横向内容等于看不到。"""
    from ask_assistant.render import render_answer
    from ask_assistant.ui.theme import stylesheet

    md = (
        "```python\n"
        "def addTwoNumbers(self, l1: Optional[ListNode], l2: Optional[ListNode],"
        " carry_in: int = 0) -> Optional[ListNode]:\n"
        "    result = some_function(argument_one, argument_two, argument_three)\n"
        "```\n\n"
        "一段没有空格可断的超长中文说明" * 10
    )
    for width in (420, 700, 1100):
        view = QTextBrowser()
        view.setStyleSheet(stylesheet())
        view.resize(width, 500)
        view.setHtml(render_answer(md, 20))
        view.show()
        QApplication.processEvents()
        port = view.viewport().width()
        check(f"视口 {width}px 时不横向溢出",
              view.document().idealWidth() <= port + 1)


def test_single_model_does_not_crash() -> None:
    """只配了一个模型时按 Shift 应该给提示而不是静默或报错。"""
    config = AppConfig(
        model=ModelConfig(api_key="dummy", name="only-one"),
        camera=CameraConfig(), capture=CaptureConfig(save_captures=False),
        history=HistoryConfig(), ui=UiConfig(),
    )
    window = MainWindow(config)
    window.show()
    window._cycle_model()
    check("单模型时给出可执行提示", "model_names" in window._toast.text())
    check("单模型时模型没变", config.model.name == "only-one")
    window.close()


def test_missing_key_is_reported() -> None:
    config = AppConfig(model=ModelConfig(api_key=""), camera=CameraConfig(),
                       capture=CaptureConfig(), history=HistoryConfig(),
                       ui=UiConfig())
    try:
        config.require_api_key()
        check("缺少 Key 时抛出 ConfigError", False)
    except ConfigError as exc:
        check("缺少 Key 时抛出 ConfigError", "ARK_API_KEY" in str(exc))


def main() -> int:
    app = QApplication(sys.argv)
    window = make_window()

    test_shortcuts(window)
    test_capture_queues_without_sending(window)
    test_backspace_drops_and_clears(window)
    test_enter_sends_whole_batch(window)
    test_solver_builds_multi_image_message()
    test_no_frame_guard(window)
    test_retry_uses_last_batch(window)
    test_max_images_guard()
    test_history_navigation(window)
    test_scroll_shortcuts(window)
    test_encode_downscales()
    test_error_messages()
    test_missing_key_is_reported()

    window.close()
    QApplication.processEvents()

    # 这两个自己建窗口（要独立的模型配置），放在主窗口关掉之后跑
    test_shift_cycles_model()
    test_alt_toggles_focus()
    test_font_size_keys()
    test_font_size_rerenders_content()
    test_font_size_actually_changes_rendering()
    test_modifier_tap_survives_duplicate_delivery()
    test_swallowed_shortcut_key_cancels_tap()
    test_ctrl_toggles_camera_only()
    test_tab_swaps_panels()
    test_font_keys_only_affect_right_panel()
    test_tab_blocked_in_camera_only()
    test_no_horizontal_overflow()
    test_single_model_does_not_crash()
    del app

    failed = [k for k, ok in results.items() if not ok]
    for name, ok in results.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    print(f"\n{len(results) - len(failed)}/{len(results)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
