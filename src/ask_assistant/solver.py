"""调用火山方舟视觉模型解题。

方舟提供 OpenAI 兼容端点，所以直接用 openai SDK，换 base_url 即可对接其他兼容服务。
请求跑在独立线程里并以流式返回，界面可以边收边显示。
"""

from __future__ import annotations

import base64
import time

from PySide6.QtCore import QThread, Signal

from .config import AppConfig
from .prompts import SYSTEM_PROMPT, user_prompt


class SolveWorker(QThread):
    """把一批图片送去解题，流式吐出结果。"""

    reasoning = Signal(str)   # 思考过程增量（部分模型才有）
    chunk = Signal(str)       # 正式回答增量
    done = Signal(float, str)  # 耗时秒数, token 用量描述
    failed = Signal(str)

    def __init__(self, config: AppConfig, jpegs: list[bytes] | bytes, parent=None):
        super().__init__(parent)
        self._config = config
        # 允许直接传单张，省得调用方到处包 list。
        self._jpegs = [jpegs] if isinstance(jpegs, (bytes, bytearray)) else list(jpegs)
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _messages(self) -> list[dict]:
        content: list[dict] = []
        for jpeg in self._jpegs:
            data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
            # detail=high 保留细节，题目上的小字才认得清。
            content.append(
                {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}}
            )
        # 文字放在所有图片之后，模型才知道前面这几张是一组的。
        content.append({"type": "text", "text": user_prompt(len(self._jpegs))})
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ]

    def run(self) -> None:  # noqa: D102 - QThread 入口
        try:
            from openai import OpenAI
        except ImportError:
            self.failed.emit("缺少依赖 openai。请运行：pip install -r requirements.txt")
            return

        try:
            api_key = self._config.require_api_key()
        except Exception as exc:
            self.failed.emit(str(exc))
            return

        model = self._config.model
        client = OpenAI(api_key=api_key, base_url=model.base_url, timeout=model.timeout,
                        max_retries=1)
        started = time.perf_counter()

        try:
            stream = client.chat.completions.create(
                model=model.name,
                messages=self._messages(),
                temperature=model.temperature,
                max_tokens=model.max_tokens,
                stream=True,
                stream_options={"include_usage": True},
            )
        except Exception as exc:
            self.failed.emit(_friendly_error(exc, model.name, model.base_url))
            return

        usage_text = ""
        try:
            for event in stream:
                if self._cancelled:
                    stream.close()
                    return
                if getattr(event, "usage", None):
                    usage_text = _format_usage(event.usage)
                if not event.choices:
                    continue
                delta = event.choices[0].delta
                if delta is None:
                    continue
                # 深度思考模型会先吐 reasoning_content，单独展示避免界面像卡住。
                thought = getattr(delta, "reasoning_content", None)
                if thought:
                    self.reasoning.emit(thought)
                if delta.content:
                    self.chunk.emit(delta.content)
        except Exception as exc:
            if not self._cancelled:
                self.failed.emit(_friendly_error(exc, model.name, model.base_url))
            return

        if not self._cancelled:
            self.done.emit(time.perf_counter() - started, usage_text)


def _format_usage(usage) -> str:
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    if prompt is None and completion is None:
        return ""
    return f"输入 {prompt or 0} / 输出 {completion or 0} tokens"


def _friendly_error(exc: Exception, model_name: str, base_url: str) -> str:
    """把 SDK 抛出的异常翻译成能直接照着修的提示。"""
    text = str(exc)
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__

    if status == 401 or "AuthenticationError" in name or "InvalidApiKey" in text:
        return (
            "API Key 无效或已失效（401）。\n\n"
            "请检查 config.toml 里 [model].api_key，或重新获取：\n"
            "  arkcli auth login volc-sso\n  arkcli auth apikey"
        )
    if status == 404 or "NotFound" in text:
        return (
            f"模型 `{model_name}` 不存在或未开通（404）。\n\n"
            "方舟要求填写带版本号的完整模型 ID（如 doubao-seed-1-6-vision-250815），\n"
            "光写系列名会 404。可用以下命令查询正确 ID：\n"
            "  arkcli models search vision\n"
            "然后更新 config.toml 的 [model].name。"
        )
    if status == 429 or "RateLimit" in name:
        return "请求过于频繁或已超出配额（429）。稍等几秒再按空格重试。"
    if status == 400 and ("image" in text.lower() or "content" in text.lower()):
        return f"模型拒绝了这张图片（400）。可能是分辨率过大或内容被审核拦截。\n\n原始信息：{text}"
    if "APIConnectionError" in name or "ConnectError" in text or "getaddrinfo" in text:
        return f"连不上 {base_url}。请检查网络、代理设置和 base_url 是否正确。\n\n原始信息：{text}"
    if "Timeout" in name:
        return "请求超时。可以在 config.toml 中调大 [model].timeout，或降低 [capture].max_edge。"
    return f"请求失败（{name}）：{text}"
