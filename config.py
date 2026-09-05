from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class GroupMapping:
    tg_chat_id: int
    max_chat_id: int


@dataclass(frozen=True)
class Config:
    tg_token: str
    max_token: str
    temp_dir: str
    groups: list[GroupMapping] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> Config:
        raw = json.loads(Path(path).read_text())
        groups = [
            GroupMapping(
                tg_chat_id=g["tg_chat_id"],
                max_chat_id=g["max_chat_id"],
            )
            for g in raw.get("groups", [])
        ]
        return cls(
            tg_token=raw["tg_token"],
            max_token=raw["max_token"],
            temp_dir=raw.get("temp_dir", "/tmp/max-tg-bot"),
            groups=groups,
        )
