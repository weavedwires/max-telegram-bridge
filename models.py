from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class UnifiedPhoto:
    file_id: str
    path: Path
    width: int | None = None
    height: int | None = None


@dataclass
class UnifiedVideo:
    file_id: str
    path: Path
    duration: int | None = None
    width: int | None = None
    height: int | None = None


@dataclass
class UnifiedVoice:
    file_id: str
    path: Path
    duration: int | None = None


@dataclass
class UnifiedVideoNote:
    file_id: str
    path: Path
    duration: int | None = None
    length: int | None = None


@dataclass
class UnifiedDocument:
    file_id: str
    path: Path
    file_name: str | None = None
    mime_type: str | None = None


@dataclass
class UnifiedMessage:
    text: str
    sender_name: str
    source_chat_id: int
    platform: str  # "telegram" | "max"
    photos: list[UnifiedPhoto] = field(default_factory=list)
    video: UnifiedVideo | None = None
    voice: UnifiedVoice | None = None
    video_note: UnifiedVideoNote | None = None
    document: UnifiedDocument | None = None
