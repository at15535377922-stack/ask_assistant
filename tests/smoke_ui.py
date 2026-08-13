"""界面冒烟测试：不碰真实摄像头和网络，渲染一屏并存成 PNG 供人工核对。

运行：python tests/smoke_ui.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import ask_assistant.camera as camera_mod  # noqa: E402
import ask_assistant.ui.main_window as mw_mod  # noqa: E402

camera_mod.CameraWorker.run = lambda self: None
mw_mod.DeviceScanner.run = lambda self: self.found.emit([0, 1])

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ask_assistant.config import (  # noqa: E402
    AppConfig,
    CameraConfig,
    CaptureConfig,
    HistoryConfig,
    ModelConfig,
    UiConfig,
)
from ask_assistant.ui.main_window import MainWindow  # noqa: E402

ANSWER = """## 答案

1. B
2. x = ½
3. 加速度 a = 5 m/s²

## 解析

**第 1 题** 由题意得初速度 v₀ = 0，代入位移公式 x = v₀t + ½at²。

- 当 t = 2 时 x = 10，解得 a = 5 m/s²
- 故选 **B**

**第 2 题** 解方程 2x − 1 = 0，移项得 x = ½。

| 选项 | 判断 |
| --- | --- |
| A | 错，用了错误的时间平方 |
| B | 正确 |

## 考点

匀变速直线运动的位移公式与一元一次方程求解。

## 代码示例

```python
# 求解加速度
def solve_acceleration(v0, t, x):
    return 2 * (x - v0 * t) / (t ** 2)

a = solve_acceleration(0, 2, 10)
print(f"加速度 a = {a} m/s²")
```
"""


def fake_question_frame() -> np.ndarray:
    frame = np.full((1080, 1920, 3), 245, dtype=np.uint8)
    lines = [
        "1. A car starts from rest with constant",
        "   acceleration. After 2 s it moved 10 m.",
        "   What is the acceleration?",
        "   A. 1 m/s^2    B. 5 m/s^2",
        "   C. 10 m/s^2   D. 20 m/s^2",
        "",
        "2. Solve for x:   2x - 1 = 0",
    ]
    for i, line in enumerate(lines):
        cv2.putText(frame, line, (90, 220 + i * 95), cv2.FONT_HERSHEY_SIMPLEX,
                    1.5, (30, 30, 30), 3, cv2.LINE_AA)
    return frame


def main() -> int:
    app = QApplication(sys.argv + ["-platform", "offscreen"])
    config = AppConfig(
        model=ModelConfig(api_key="dummy", name="doubao-seed-2-1-pro-260628"),
        camera=CameraConfig(), capture=CaptureConfig(save_captures=False),
        history=HistoryConfig(),
        # 关掉拍照定格：它会排一个 550ms 的自动恢复定时器，和本脚本 500ms 的
        # 截图时机打架。下面手动 freeze 一次来验证定格本身。
        ui=UiConfig(freeze_on_capture=False),
    )
    window = MainWindow(config)
    window.resize(1500, 900)
    window.show()

    frame = fake_question_frame()
    window._on_frame(frame)
    window._on_camera_opened(1, 1920, 1080)

    # 攒两张待发送，让缩略图条在截图里也有内容
    window._latest = frame
    window.trigger_capture()
    window.trigger_capture()

    window._last_sent_jpegs = list(window._pending_jpegs)
    window._preview.freeze(frame)

    panel = window._panel
    panel.begin()
    for i in range(0, len(ANSWER), 40):
        panel.append_chunk(ANSWER[i:i + 40])
    panel._flush(force=True)
    panel.finish(3.42, "输入 1832 / 输出 604 tokens")

    QApplication.processEvents()

    # finish 后：答案面板只显示 "## 答案" 部分，解析在 think_view
    answer_rendered = panel._view.toPlainText()
    analysis_rendered = window._think_view.toPlainText()

    out = Path(__file__).resolve().parents[1] / "screenshot.png"

    def finish():
        checks = {
            "原始文本已完整累积": panel.answer_text == ANSWER,
            "答案区有分数 ½": "½" in answer_rendered,
            "答案区有 m/s²": "m/s²" in answer_rendered,
            "答案区有选项 B": "B" in answer_rendered,
            "预览已定格": window._preview.is_frozen,
            "复制按钮可用": panel._copy_btn.isEnabled(),
            "解析区有内容": len(analysis_rendered) > 0,
            "解析区有代码函数名": "solve_acceleration" in analysis_rendered or "def" in analysis_rendered,
            "解析区有考点关键词": "位移公式" in analysis_rendered or "匀变速" in analysis_rendered,
            "设备下拉有 2 项": window._device_box.count() == 2,
            "待发送队列有 2 张": len(window._pending_jpegs) == 2,
            "缩略图条渲染了 2 张": len(window._strip._thumbs) == 2,
            "发送按钮显示张数": "2" in window._send_btn.text(),
            "状态显示完成": panel._status.text() == "完成",
            "耗时与用量已显示": "3.4s" in panel._meta.text() and "tokens" in panel._meta.text(),
        }
        window.grab().save(str(out))

        failed = [name for name, ok in checks.items() if not ok]
        for name, ok in checks.items():
            print(f"{'PASS' if ok else 'FAIL'}  {name}")
        print(f"\n渲染结果已保存到 {out}")
        print(f"{len(checks) - len(failed)}/{len(checks)} 通过")
        app.quit()

    QTimer.singleShot(500, finish)
    result = app.exec()
    return result


if __name__ == "__main__":
    sys.exit(main())
