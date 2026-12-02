"""
settings — settings of the stories page shared by every story (settings.json).

  chat_delay_s   seconds between two viewers' messages processed during a reading
                 (body-gateway story_mode.py), default 120
"""

import json
import os
import pathlib

FILE = "settings.json"
CHAT_DELAY_S = 120
CHAT_DELAY_MAX_S = 3600


def _valid(delay) -> bool:
    return type(delay) is int and 0 <= delay <= CHAT_DELAY_MAX_S


def chat_delay(root) -> int:
    """The default when nothing usable is saved."""
    try:
        data = json.loads((pathlib.Path(root) / FILE).read_text(encoding="utf-8"))
        delay = data["chat_delay_s"]
    except (OSError, ValueError, KeyError, TypeError):
        return CHAT_DELAY_S
    return delay if _valid(delay) else CHAT_DELAY_S


def load(root) -> dict:
    return {"chat_delay_s": chat_delay(root)}


def save(root, body: dict) -> dict:
    delay = body.get("chat_delay_s")
    if not _valid(delay):
        raise ValueError(f"délai : un nombre entier de 0 à {CHAT_DELAY_MAX_S} secondes")
    path = pathlib.Path(root) / FILE
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"chat_delay_s": delay}) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return load(root)
