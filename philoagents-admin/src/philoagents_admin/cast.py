"""Canonical metadata for the 12 portrait philosophers (static display only)."""

from __future__ import annotations

PHILOSOPHERS: tuple[dict, ...] = (
    {"id": "socrates", "zh": "苏格拉底", "name": "Socrates", "ext": "png"},
    {"id": "plato", "zh": "柏拉图", "name": "Plato", "ext": "jpg"},
    {"id": "aristotle", "zh": "亚里士多德", "name": "Aristotle", "ext": "jpg"},
    {"id": "confucius", "zh": "孔子", "name": "Confucius", "ext": "jpg"},
    {"id": "newton", "zh": "牛顿", "name": "Isaac Newton", "ext": "jpg"},
    {"id": "hegel", "zh": "黑格尔", "name": "G. W. F. Hegel", "ext": "jpg"},
    {"id": "marx", "zh": "马克思", "name": "Karl Marx", "ext": "jpg"},
    {"id": "nietzsche", "zh": "尼采", "name": "Friedrich Nietzsche", "ext": "jpg"},
    {"id": "turing", "zh": "图灵", "name": "Alan Turing", "ext": "jpg"},
    {"id": "von-neumann", "zh": "冯·诺依曼", "name": "John von Neumann", "ext": "jpg"},
    {"id": "kant", "zh": "康德", "name": "Immanuel Kant", "ext": "jpg"},
    {"id": "keynes", "zh": "凯恩斯", "name": "J. M. Keynes", "ext": "jpg"},
)

PHILOSOPHER_IDS: tuple[str, ...] = tuple(p["id"] for p in PHILOSOPHERS)
PHILOSOPHER_MAP: dict[str, dict] = {p["id"]: p for p in PHILOSOPHERS}


def avatar_path(philosopher_id: str, base_prefix: str = "/admin") -> str:
    p = PHILOSOPHER_MAP[philosopher_id]
    prefix = base_prefix.rstrip("/")
    return f"{prefix}/avatars/{p['id']}.{p['ext']}"
