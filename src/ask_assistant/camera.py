"""USB 摄像头采集。

采集跑在独立线程里，通过信号把 BGR 帧交给界面，避免阻塞事件循环。

Windows 上有个必须绕开的坑：DirectShow 打开设备不是线程安全的。只要两个线程
同时构造 VideoCapture（典型场景是后台枚举设备的同时前台正在开摄像头），驱动
就会抛 "Unknown C++ exception"，摄像头直接开不起来。所以本模块里所有
打开 / 枚举 / 释放 的动作都要先拿 _DEVICE_LOCK；读帧不需要。
"""

from __future__ import annotations

import sys
import threading

import cv2
import numpy as np
from PySide6.QtCore import QMutex, QMutexLocker, QThread, Signal

# Windows 上 DSHOW 打开外接摄像头最快最稳，MSMF 常有数秒延迟，但个别设备只认 MSMF。
if sys.platform == "win32":
    _BACKENDS = (cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY)
else:
    _BACKENDS = (cv2.CAP_ANY,)

# 多数 USB 摄像头在默认的 YUY2 下跑不到 1080p30，必须切到 MJPG。
# 少数设备反过来只认 YUY2，所以 MJPG 只是首选而非必选。
_MJPG = getattr(cv2, "VideoWriter_fourcc", None)
_MJPG = _MJPG(*"MJPG") if _MJPG else cv2.VideoWriter.fourcc(*"MJPG")

# 见模块开头说明：DirectShow 的开关设备必须串行。
_DEVICE_LOCK = threading.Lock()

# 索引探测上限。USB 摄像头一般不会超过这个数。
MAX_DEVICE_INDEX = 6


def _release(cap) -> None:
    """释放句柄，永不抛异常。"""
    if cap is None:
        return
    try:
        with _DEVICE_LOCK:
            cap.release()
    except Exception:
        pass


def _open_raw(index: int, backend: int, width: int, height: int,
              fps: int, mjpg: bool):
    """按给定参数打开并读一帧验证，失败返回 None（句柄保证已释放）。

    width/height 传 0 表示不动分辨率，用驱动的默认值。
    """
    cap = None
    try:
        with _DEVICE_LOCK:
            cap = cv2.VideoCapture(index, backend)
            if not cap.isOpened():
                cap.release()
                return None
            if mjpg:
                cap.set(cv2.CAP_PROP_FOURCC, _MJPG)
            if width and height:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            if fps:
                cap.set(cv2.CAP_PROP_FPS, fps)
    except Exception:
        # cv2.error 在这里是常态（设备忙、参数不支持），不该让线程崩掉。
        _release(cap)
        return None

    # isOpened() 为真但一帧都读不出来的设备很常见，必须实拍一帧才算成功。
    try:
        ok, frame = cap.read()
    except Exception:
        ok, frame = False, None
    if not ok or frame is None:
        _release(cap)
        return None
    return cap


def open_camera(index: int, width: int, height: int, fps: int):
    """依次尝试若干「后端 × 编码 × 分辨率」组合，返回第一个真能出帧的句柄。

    顺序是按成功率和耗时排的：绝大多数设备第一次就成。
    """
    attempts = [
        # (后端, 用 MJPG, 宽, 高)
        (_BACKENDS[0], True, width, height),   # 常规路径
        (_BACKENDS[0], False, width, height),  # 设备不支持 MJPG
        (_BACKENDS[0], True, 0, 0),            # 设备不支持该分辨率
        (_BACKENDS[0], False, 0, 0),
    ]
    for backend in _BACKENDS[1:]:
        attempts.append((backend, False, width, height))
        attempts.append((backend, False, 0, 0))

    for backend, mjpg, w, h in attempts:
        cap = _open_raw(index, backend, w, h, fps, mjpg)
        if cap is not None:
            return cap
    return None


def frame_size(cap) -> tuple[int, int]:
    """回读实际生效的分辨率；驱动不一定接受我们请求的值。"""
    try:
        return (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    except Exception:
        return (0, 0)


def list_devices(max_index: int = MAX_DEVICE_INDEX,
                 skip: tuple[int, ...] = ()) -> list[int]:
    """探测可用的摄像头索引。逐个尝试打开是唯一可移植的做法。

    skip 里的索引会被当作「已确认可用」直接计入而不去打开——正在采集的那个
    设备再开一次必然失败，而且会干扰当前的采集。
    """
    found: list[int] = []
    misses = 0
    for index in range(max_index):
        if index in skip:
            found.append(index)
            misses = 0
            continue
        cap = _open_raw(index, _BACKENDS[0], 0, 0, 0, False)
        if cap is not None:
            found.append(index)
            misses = 0
            _release(cap)
        else:
            # 索引通常是连号的，连续两个空位基本就是到头了，别再白等。
            misses += 1
            if misses >= 2 and found:
                break
    return found


class CameraWorker(QThread):
    """持续读帧并广播最新一帧。"""

    frame_ready = Signal(np.ndarray)
    opened = Signal(int, int, int)  # index, width, height
    failed = Signal(str)
    notice = Signal(str)  # 非致命提示，比如自动换了设备

    # cap 为 None 时每隔多少个循环重试一次（循环间隔 200ms）。
    _RETRY_TICKS = 15

    def __init__(self, index: int, width: int, height: int, fps: int, parent=None):
        super().__init__(parent)
        self._index = index
        self._width = width
        self._height = height
        self._fps = fps
        self._running = True
        self._mutex = QMutex()
        self._pending_index: int | None = None

    @property
    def index(self) -> int:
        """当前实际在用的设备索引（可能因回退而不同于配置值）。"""
        return self._index

    def request_device(self, index: int) -> None:
        """切换摄像头。真正的重开在采集线程里做，避免跨线程操作句柄。"""
        with QMutexLocker(self._mutex):
            self._pending_index = index

    def stop(self) -> None:
        self._running = False

    def _take_pending(self) -> int | None:
        with QMutexLocker(self._mutex):
            index, self._pending_index = self._pending_index, None
            return index

    def _acquire(self, index: int, *, fallback: bool = True, announce: bool = True):
        """打开指定索引；打不开时可以自动退到别的能用的设备。"""
        cap = open_camera(index, self._width, self._height, self._fps)
        if cap is not None:
            width, height = frame_size(cap)
            self._index = index
            self.opened.emit(index, width, height)
            return cap

        if fallback:
            for alt in range(MAX_DEVICE_INDEX):
                if alt == index:
                    continue
                cap = open_camera(alt, self._width, self._height, self._fps)
                if cap is not None:
                    width, height = frame_size(cap)
                    self._index = alt
                    self.notice.emit(
                        f"摄像头 {index} 打不开，已自动切到摄像头 {alt}。"
                        f"可在 config.toml 的 [camera].index 里改成 {alt}。"
                    )
                    self.opened.emit(alt, width, height)
                    return cap

        if announce:
            self.failed.emit(
                f"打不开摄像头 {index}。请确认设备已连接、未被其他程序"
                "（相机、会议软件、浏览器）占用，"
                "并在 Windows「设置 → 隐私和安全性 → 相机」中允许桌面应用访问。"
            )
        return None

    def run(self) -> None:  # noqa: D102 - QThread 入口
        # 兜底：采集线程绝不能静默死掉，否则界面永远停在「正在启动摄像头…」。
        try:
            self._loop()
        except Exception as exc:
            self.failed.emit(f"采集线程异常退出：{type(exc).__name__}: {exc}")

    def _loop(self) -> None:
        cap = self._acquire(self._index)
        misses = 0
        idle_ticks = 0

        while self._running:
            switch_to = self._take_pending()
            if switch_to is not None and switch_to != self._index:
                _release(cap)
                # 手动切换时不做回退：用户点了哪个就试哪个，失败要如实说。
                cap = self._acquire(switch_to, fallback=False)
                self._index = switch_to
                misses = 0
                idle_ticks = 0

            if cap is None:
                # 设备可能只是暂时被占用，隔几秒自己重试，插拔后能恢复。
                self.msleep(200)
                idle_ticks += 1
                if idle_ticks >= self._RETRY_TICKS:
                    idle_ticks = 0
                    cap = self._acquire(self._index, fallback=False, announce=False)
                continue

            try:
                ok, frame = cap.read()
            except Exception:
                ok, frame = False, None

            if not ok or frame is None:
                misses += 1
                if misses >= 30:
                    _release(cap)
                    cap = None
                    misses = 0
                    idle_ticks = 0
                    self.failed.emit("摄像头连续读帧失败，可能是设备被拔出或被占用。正在重试…")
                self.msleep(30)
                continue

            misses = 0
            self.frame_ready.emit(frame)

        _release(cap)


def encode_jpeg(frame: np.ndarray, max_edge: int, quality: int) -> bytes:
    """等比缩放到长边不超过 max_edge 后编码为 JPEG。"""
    height, width = frame.shape[:2]
    longest = max(height, width)
    if longest > max_edge:
        scale = max_edge / longest
        # 缩小用 INTER_AREA，文字边缘比默认的双线性干净。
        frame = cv2.resize(
            frame, (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    ok, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("JPEG 编码失败。")
    return buffer.tobytes()
