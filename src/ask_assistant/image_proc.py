"""摄像头图像预处理：在送去模型之前做对比度增强和锐化，提升 OCR 识别率。

题目照片常见的质量问题：
- 室内灯光下偏暗、对比度不足，灰色纸面上的铅笔字几乎看不清
- 摄像头自动对焦后轻微模糊
- 白平衡偏移导致色彩偏黄或偏蓝

这里只做轻量级处理（CLAHE + USM 锐化），避免引入伪影或过度失真。
"""

from __future__ import annotations

import cv2
import numpy as np


def enhance(frame: np.ndarray, *, contrast: bool = True, sharpen: bool = True) -> np.ndarray:
    """对 BGR 帧做对比度增强 + 锐化，返回处理后的副本。

    Parameters
    ----------
    frame : np.ndarray
        BGR 格式的原始帧。
    contrast : bool
        是否应用 CLAHE 对比度增强。对暗光和铅笔字效果明显。
    sharpen : bool
        是否应用 USM（Unsharp Mask）锐化。
    """
    out = frame.copy()

    if contrast:
        out = _apply_clahe(out)

    if sharpen:
        out = _apply_usm(out)

    return out


def _apply_clahe(frame: np.ndarray) -> np.ndarray:
    """CLAHE（限制对比度自适应直方图均衡），只动亮度通道，色彩不失真。"""
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    channels = list(cv2.split(lab))
    # clipLimit=2.0 是经验值：太低效果不明显，太高会在纯色区域引入噪声。
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    channels[0] = clahe.apply(channels[0])
    lab = cv2.merge(channels)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


def _apply_usm(frame: np.ndarray, sigma: float = 1.5, strength: float = 0.6) -> np.ndarray:
    """USM 锐化：用高斯模糊的差值叠加回原图，只增强边缘。

    Parameters
    ----------
    sigma : float
        高斯核半径，控制锐化的"粗细"。1.0~2.0 适合文字。
    strength : float
        锐化强度。0.3~0.8 较安全，太高会在噪声上放大。
    """
    blurred = cv2.GaussianBlur(frame, (0, 0), sigma)
    # sharpened = original + strength * (original - blurred)
    sharpened = cv2.addWeighted(frame, 1.0 + strength, blurred, -strength, 0)
    return sharpened
