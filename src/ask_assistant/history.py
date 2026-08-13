"""搜题历史记录：保存每次问答的快照，支持回看。

记录存储在内存里（进程退出即丢），如果需要持久化可以后续改成 SQLite 或 JSON 文件。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field


@dataclass
class HistoryEntry:
    """一次搜题的完整快照。"""

    timestamp: dt.datetime
    answer: str          # 模型正式回答的 Markdown 原文
    reasoning: str = ""  # 思考过程（部分模型才有）
    elapsed: float = 0.0
    usage: str = ""
    error: str = ""      # 非空表示本次失败
    # 送去识别的 JPEG 原图（用于重试/回看）。一次可以送多张。
    jpegs: list[bytes] = field(default_factory=list)

    @property
    def is_error(self) -> bool:
        return bool(self.error)

    @property
    def short_title(self) -> str:
        """用于列表显示的简短标题：时间 + 答案首行。"""
        time_str = self.timestamp.strftime("%H:%M:%S")
        if self.is_error:
            return f"{time_str}  ✗ 失败"
        # 取答案的第一行非空文本
        first_line = ""
        for line in self.answer.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                first_line = stripped
                break
        if not first_line:
            first_line = self.answer[:60].replace("\n", " ")
        if len(first_line) > 50:
            first_line = first_line[:50] + "…"
        return f"{time_str}  {first_line}"


class History:
    """搜题历史管理器。"""

    def __init__(self, max_entries: int = 50):
        self._entries: list[HistoryEntry] = []
        self._max = max_entries

    def add(self, entry: HistoryEntry) -> None:
        self._entries.append(entry)
        if len(self._entries) > self._max:
            self._entries = self._entries[-self._max:]

    def all(self) -> list[HistoryEntry]:
        """按时间正序返回所有记录。"""
        return list(self._entries)

    def latest(self) -> HistoryEntry | None:
        return self._entries[-1] if self._entries else None

    def __len__(self) -> int:
        return len(self._entries)

    def __getitem__(self, index: int) -> HistoryEntry:
        return self._entries[index]

    def clear(self) -> None:
        self._entries.clear()
