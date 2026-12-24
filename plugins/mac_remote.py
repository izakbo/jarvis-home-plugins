"""
JARVIS plugin - a Mac, driven from another computer over SSH (key only).

    "open Safari on the Mac"      "lock the Mac"       "put the Mac to sleep"
    "pause the music on the Mac"  "next song on the Mac"
    "set the Mac volume to 30"    "say hello on the Mac"
    "show me the Mac screen"      "what is open on the Mac"

It cannot restart or shut down the Mac. No password is used or stored.
Settings: see README.md.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import tempfile
from pathlib import Path

FOLDER = Path.home() / ".jarvis-home"

PLUGIN = {
    "name": "mac_remote",
    "description": (
        "Controls the user's Mac from this computer. action: 'open' (value: app), "
        "'quit' (value: app), 'lock', 'sleep', 'music' (value: play, pause, next, previous), "
        "'volume' (value 0-100), 'say' (value: text spoken by the Mac), "
        "'screen' (show the Mac screen here), 'status' (is it on, which apps are open)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "open, quit, lock, sleep, music, volume, say, screen or status."},
            "value": {"type": "STRING", "description": "App name, text, volume or music command."},
        },
        "required": ["action"],
    },
    "guarded": True,   # it acts on a computer: JARVIS checks an unknown voice first
}

_MUSIC = {"play": "play", "pause": "pause", "stop": "pause", "next": "next track", "previous": "previous track"}


def _config() -> dict:
    try:
        d = json.loads((FOLDER / "config.json").read_text(encoding="utf-8-sig")).get("mac")
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _apple(s: str) -> str:
    """A safe AppleScript string: one line, quotes and backslashes escaped."""
    s = re.sub(r"[\x00-\x1f\x7f]", " ", str(s))
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ssh(command: str, timeout: int = 15) -> tuple[int, str]:
    c = _config()
    host, user = str(c.get("host") or ""), str(c.get("user") or "")
    key = Path(str(c.get("key") or Path.home() / ".ssh" / "jarvis_mac")).expanduser()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]*", host) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", user) or not key.exists():
        return 99, "not set up"
    r = subprocess.run(
        ["ssh", "-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
         "-o", "StrictHostKeyChecking=accept-new", "-l", user, host, command],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or r.stderr or "").strip()


def _osa(script: str) -> tuple[int, str]:
    return _ssh("osascript -e '" + script.replace("'", "'\\''") + "'")


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters if isinstance(parameters, dict) else {}
    action = str(p.get("action", "status")).lower().strip()
    value = str(p.get("value") or "").strip()[:300]
    if action in ("open", "quit") and not value:
        return "Which app on the Mac?"
    try:
        if action == "open":
            code, out = _osa(f"tell application {_apple(value)} to activate")
            done = f"{value} is open on the Mac."
        elif action == "quit":
            code, out = _osa(f"tell application {_apple(value)} to quit")
            done = f"{value} is closed on the Mac."
        elif action == "lock":
            code, out = _ssh("pmset displaysleepnow")
            done = "The Mac screen is off."
        elif action == "sleep":
            code, out = _ssh("pmset sleepnow")
            done = "The Mac is going to sleep."
        elif action == "music":
            word = (value.lower().split() or ["play"])[0]
            if word not in _MUSIC:
                return "For the music I know play, pause, next and previous."
            code, out = _osa(f'tell application "Music" to {_MUSIC[word]}')
            done = "Done on the Mac."
        elif action == "volume":
            m = re.search(r"\d+", value)
            if not m:
                return "Which volume, from 0 to 100?"
            n = min(100, int(m.group()))
            code, out = _osa(f"set volume output volume {n}")
            done = f"Mac volume at {n}."
        elif action == "say":
            if not value:
                return "What should the Mac say?"
            code, out = _osa(f"say {_apple(value)}")
            done = "Said on the Mac."
        elif action == "screen":
            code, out = _ssh('f=$(mktemp) && screencapture -x -t jpg "$f" && base64 -i "$f"; s=$?; rm -f "$f"; exit $s', 30)
            done = "I did not get the picture of the Mac screen."
            if code == 0 and out:
                picture = Path(tempfile.gettempdir()) / "jarvis_mac_screen.jpg"
                picture.write_bytes(base64.b64decode(out))
                if player is None or not hasattr(player, "show_image"):
                    done = f"The picture of the Mac screen is in {picture}."
                else:
                    player.show_image(str(picture), "MAC")
                    done = "Here is the Mac screen."
        elif action == "status":
            code, out = _osa('tell application "System Events" to get name of (processes where background only is false)')
            done = f"The Mac is on. Open: {out}." if out else "The Mac is on."
        else:
            return "I do not know this action for the Mac."
    except subprocess.TimeoutExpired:
        return "The Mac did not answer. It may be asleep or off."
    except Exception as e:
        return f"I could not talk to the Mac ({type(e).__name__})."
    if code == 99:
        return "The Mac is not set up yet."
    if code == 255:
        return "I cannot reach the Mac. Check that it is on and that Remote Login is enabled."
    if code != 0:
        return "The Mac refused that command."
    return done
