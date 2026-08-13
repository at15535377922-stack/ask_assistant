"""配置加载：config.toml -> 环境变量 -> 内置默认值。"""

from __future__ import annotations

import os
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config.toml"
EXAMPLE_PATH = PROJECT_ROOT / "config.example.toml"
CAPTURE_DIR = PROJECT_ROOT / "captures"


class ConfigError(RuntimeError):
    """配置缺失或非法。"""


def display_name(model_id: str) -> str:
    """把模型 ID 缩成顶栏放得下的样子。

    接入点 ID 形如 ep-20260807195916-7trn5，中间那串时间戳没有信息量，
    只留头尾。普通模型 ID 本来就可读，原样返回。
    """
    if model_id.startswith("ep-") and len(model_id) > 20:
        return f"{model_id[:3]}…{model_id.rsplit('-', 1)[-1]}"
    return model_id


@dataclass
class ModelConfig:
    api_key: str = ""
    base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    name: str = "doubao-seed-2-1-pro-260628"
    model_names: str = ""  # 逗号分隔的可切换模型列表，留空则只用 name
    temperature: float = 0.2
    max_tokens: int = 4096
    timeout: float = 120.0


@dataclass
class CameraConfig:
    index: int = 0
    width: int = 1920
    height: int = 1080
    fps: int = 30


@dataclass
class CaptureConfig:
    max_edge: int = 1600
    jpeg_quality: int = 88
    save_captures: bool = True
    enhance_contrast: bool = True   # CLAHE 对比度增强
    enhance_sharpen: bool = True    # USM 锐化
    max_images: int = 6             # 一次最多能攒多少张一起发


@dataclass
class HistoryConfig:
    max_entries: int = 50           # 最多保留的历史记录数
    save_jpeg: bool = True          # 是否在历史中保存原始 JPEG（占内存但支持回看）


@dataclass
class UiConfig:
    font_size: int = 20             # 答案区字号，运行时可用 +/- 调
    freeze_on_capture: bool = True
    show_guide: bool = True         # 摄像头取景引导线


# 答案区字号的可调范围。太小看不清，太大一屏放不下几个字。
MIN_FONT_SIZE = 12
MAX_FONT_SIZE = 40


@dataclass
class AppConfig:
    model: ModelConfig
    camera: CameraConfig
    capture: CaptureConfig
    history: HistoryConfig
    ui: UiConfig

    @property
    def model_choices(self) -> list[tuple[str, str]]:
        """Shift 键循环切换的 (显示名, 模型ID) 列表。

        model_names 里每一项可以是裸的模型 ID，也可以写成 `显示名=模型ID`。
        接入点 ID（ep-2026...）当标签用太长也认不出，起个名字界面上好看得多。
        """
        choices: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in self.model.model_names.split(","):
            item = item.strip()
            if not item:
                continue
            label, sep, ident = item.partition("=")
            label, ident = label.strip(), ident.strip()
            if not sep or not ident:
                label, ident = "", label
            if ident in seen:
                continue
            seen.add(ident)
            choices.append((label or display_name(ident), ident))

        # 当前模型必须在列表里，否则 Shift 第一下会跳到别的模型上。
        if self.model.name and self.model.name not in seen:
            choices.insert(0, (display_name(self.model.name), self.model.name))
        return choices

    @property
    def model_names(self) -> list[str]:
        """可切换的模型 ID 列表。"""
        return [ident for _, ident in self.model_choices]

    def require_api_key(self) -> str:
        """在真正要发请求时才校验 Key，让界面能先起来并给出可读提示。"""
        if not self.model.api_key:
            raise ConfigError(
                "未找到 API Key。请在 config.toml 的 [model].api_key 中填写，"
                "或设置环境变量 ARK_API_KEY。"
            )
        return self.model.api_key


def _section(raw: dict, key: str) -> dict:
    value = raw.get(key, {})
    if not isinstance(value, dict):
        raise ConfigError(f"config.toml 中 [{key}] 必须是一个配置段。")
    return value


# 因为本模块启用了 PEP 563，dataclass 字段的 .type 是字符串而不是类型对象。
_COERCERS = {"bool": bool, "int": int, "float": float, "str": str}


def _build(cls, data: dict, section: str):
    """按 dataclass 字段类型转换，忽略未知键，出错时指明具体字段。"""
    fields = cls.__dataclass_fields__
    kwargs = {}
    for key, value in data.items():
        if key not in fields:
            continue
        coerce = _COERCERS.get(fields[key].type, str)
        try:
            kwargs[key] = coerce(value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"config.toml 中 [{section}].{key} 取值非法：{value!r}") from exc
    return cls(**kwargs)


def ensure_config_file() -> bool:
    """首次运行时从 example 生成 config.toml。返回是否新建。"""
    if CONFIG_PATH.exists():
        return False
    if EXAMPLE_PATH.exists():
        shutil.copyfile(EXAMPLE_PATH, CONFIG_PATH)
        return True
    return False


def load_config() -> AppConfig:
    raw: dict = {}
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("rb") as fh:
                raw = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"config.toml 语法错误：{exc}") from exc

    model = _build(ModelConfig, _section(raw, "model"), "model")
    camera = _build(CameraConfig, _section(raw, "camera"), "camera")
    capture = _build(CaptureConfig, _section(raw, "capture"), "capture")
    history = _build(HistoryConfig, _section(raw, "history"), "history")
    ui = _build(UiConfig, _section(raw, "ui"), "ui")

    # 环境变量作为兜底，方便临时切换而不改文件。
    model.api_key = model.api_key or os.environ.get("ARK_API_KEY", "")
    model.base_url = os.environ.get("ARK_BASE_URL") or model.base_url
    model.name = os.environ.get("ARK_MODEL") or model.name

    if not model.name:
        raise ConfigError("config.toml 中 [model].name 不能为空。")

    ui.font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, ui.font_size))
    capture.jpeg_quality = max(1, min(100, capture.jpeg_quality))
    capture.max_edge = max(320, capture.max_edge)
    # 上限卡在 12：再多就会撑爆模型的图片数量限制和上下文。
    capture.max_images = max(1, min(12, capture.max_images))

    return AppConfig(model=model, camera=camera, capture=capture, history=history, ui=ui)
