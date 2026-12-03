"""Preset catalog for LiveFuse.

Presets are safe, declarative rule/action templates. No command strings from user.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PresetDef:
    id: str
    title: str
    description: str
    category: str
    rule: dict[str, Any]


PRESETS: list[PresetDef] = [
    PresetDef(
        id="gift_say",
        title="Gift Say",
        description="Anuncia presente no chat do Minecraft.",
        category="Gift",
        rule={
            "event": "gift",
            "action_ref": "say",
            "filter": {"min_count": 1},
            "cooldown_s": 0,
        },
    ),
    PresetDef(
        id="gift_spawn_zombie",
        title="Gift Spawn Zombie",
        description="Presente grande invoca zumbi (function segura).",
        category="Gift",
        rule={
            "event": "gift",
            "action_ref": "spawn_zombie",
            "filter": {"min_count": 5},
            "cooldown_s": 5,
        },
    ),
    PresetDef(
        id="follow_say",
        title="Follow Say",
        description="Novo seguidor anunciado no servidor.",
        category="Follow",
        rule={
            "event": "follow",
            "action_ref": "say",
            "filter": {},
            "cooldown_s": 0,
        },
    ),
    PresetDef(
        id="share_say",
        title="Share Say",
        description="Compartilhamento anunciado no servidor.",
        category="Share",
        rule={
            "event": "share",
            "action_ref": "say",
            "filter": {},
            "cooldown_s": 0,
        },
    ),
    PresetDef(
        id="like_colheita_random",
        title="Like Colheita Random",
        description="Likes acumulados disparam colheita aleatória.",
        category="Like",
        rule={
            "event": "like",
            "action_ref": "colheita_random",
            "filter": {"like_threshold": 20},
            "cooldown_s": 10,
        },
    ),
    PresetDef(
        id="chat_colheita_boa",
        title="Chat !boa",
        description="Chat exato !boa dispara colheita boa.",
        category="Chat",
        rule={
            "event": "chat",
            "action_ref": "colheita_boa",
            "filter": {"chat_exact": "!boa"},
            "cooldown_s": 15,
        },
    ),
    PresetDef(
        id="chat_colheita_ruim",
        title="Chat !ruim",
        description="Chat exato !ruim dispara colheita ruim.",
        category="Chat",
        rule={
            "event": "chat",
            "action_ref": "colheita_ruim",
            "filter": {"chat_exact": "!ruim"},
            "cooldown_s": 15,
        },
    ),
]


def list_presets() -> list[dict[str, Any]]:
    return [
        {
            "id": p.id,
            "title": p.title,
            "description": p.description,
            "category": p.category,
            "rule": dict(p.rule),
        }
        for p in PRESETS
    ]


def get_preset(preset_id: str) -> dict[str, Any] | None:
    for p in PRESETS:
        if p.id == preset_id:
            return {
                "id": p.id,
                "title": p.title,
                "description": p.description,
                "category": p.category,
                "rule": dict(p.rule),
            }
    return None
