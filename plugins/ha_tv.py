"""
JARVIS plugin - the volume and power of a TV, through Home Assistant.

    "TV volume 20"   "turn the TV up"   "mute the TV"   "unmute"
    "what is the TV volume"             "turn the TV off"

This is the TV's own volume, not the computer's. Works with any media_player
that reports a volume. Settings: see README.md.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

FOLDER = Path.home() / ".jarvis-home"
STEP = 5

PLUGIN = {
    "name": "ha_tv",
    "description": (
        "The TV's own volume and power, not the computer's. Use it for 'TV volume', "
        "'turn the TV up/down', 'mute the TV', 'turn the TV off'. "
        "action: 'set' (value 0-100), 'up', 'down' (value: steps, default 1 = 5%), "
        "'mute', 'unmute', 'get', 'off'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "set, up, down, mute, unmute, get or off."},
            "value": {"type": "STRING", "description": "Volume 0-100 for set, number of steps for up/down."},
        },
        "required": ["action"],
    },
}


def _config() -> dict:
    try:
        d = json.loads((FOLDER / "config.json").read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _access() -> tuple[str, str]:
    url = os.environ.get("HA_URL") or _config().get("ha_url") or "http://homeassistant.local:8123"
    token = os.environ.get("HA_TOKEN", "").strip()
    if not token:
        try:
            raw = (FOLDER / "token.txt").read_bytes()   # PowerShell 5.1 writes UTF-16 with ">"
            token = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig").strip()
        except Exception:
            token = ""
    return str(url).rstrip("/"), token


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        import requests
    except Exception:
        return "The requests library is missing, so I cannot reach the TV."
    p = parameters if isinstance(parameters, dict) else {}
    action = str(p.get("action", "get")).lower().strip()
    m = re.search(r"\d{1,4}", str(p.get("value", "")))
    number = int(m.group()) if m else None
    if action not in ("set", "up", "down", "mute", "unmute", "get", "off"):
        return "I can set the TV volume, mute it or turn the TV off."
    if action == "set" and number is None:
        return "Which volume, from 0 to 100?"
    url, token = _access()
    tv = str(_config().get("tv") or "")
    if not token:
        return "I have no Home Assistant access yet: the token is missing."
    if not re.fullmatch(r"media_player\.[a-z0-9_]+", tv):
        return "No TV is chosen yet: set 'tv' in the config file."
    h = {"Authorization": f"Bearer {token}"}

    def call(service: str, **data) -> None:
        r = requests.post(f"{url}/api/services/media_player/{service}", headers=h,
                          json={"entity_id": tv, **data}, timeout=8, allow_redirects=False)
        if r.status_code != 200:
            raise RuntimeError(r.status_code)

    try:
        r = requests.get(f"{url}/api/states/{tv}", headers=h, timeout=5, allow_redirects=False)
        if r.status_code == 401:
            return "Home Assistant refused the access token."
        if r.status_code == 404:
            return "Home Assistant does not know this TV."
        if r.status_code != 200:
            raise RuntimeError(r.status_code)
        state = r.json()
        if state.get("state") in ("off", "unavailable", "unknown", "standby"):
            return "The TV is off."
        if action == "off":
            call("turn_off")
            return "TV off."
        if action in ("mute", "unmute"):
            call("volume_mute", is_volume_muted=action == "mute")
            return "TV muted." if action == "mute" else "TV sound is back."
        level = (state.get("attributes") or {}).get("volume_level")
        if level is None and action != "set":
            return "The TV does not say its volume."
        now = round(float(level or 0) * 100)
        if action == "get":
            return f"The TV volume is at {now}."
        if action == "set":
            new = number
        else:
            steps = 1 if number is None else min(number, 20)
            new = now + (STEP * steps if action == "up" else -STEP * steps)
        new = max(0, min(100, new))
        call("volume_set", volume_level=new / 100)
        return f"TV volume at {new}."
    except Exception:
        return "I cannot reach the TV right now."
