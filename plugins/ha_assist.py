"""
JARVIS plugin - Home Assistant through its own local Assist agent.

    "turn on the kitchen lights"   "close the blinds"   "is the AC on?"

The sentence goes to Home Assistant's built-in agent (conversation.home_assistant).
It knows the devices you exposed to Assist and needs no AI model of its own.

Safety: locks, doors, gates, garages and alarms are refused here in English and French.
Only a plain question about their state passes ("is the gate open?"). This is a second
barrier: the first one is yours, do not expose them to Assist in Home Assistant.

Settings: see README.md. The access token is read when it is needed and never shown.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

FOLDER = Path.home() / ".jarvis-home"

PLUGIN = {
    "name": "ha_assist",
    "description": (
        "Controls and checks the user's HOUSE through Home Assistant: lights, switches, "
        "plugs, blinds, air conditioner, fans, sensors, rooms. Use it for a request about a "
        "device or a room of the home ('turn on the kitchen lights', 'close the blinds', "
        "'is the AC on?'). Pass the request as one short sentence, in English unless the "
        "user set another language. Never use it for locks, doors, gates, garages or alarms."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "request": {"type": "STRING", "description": "The request as one short sentence, e.g. 'turn on the kitchen lights'."}
        },
        "required": ["request"],
    },
}

# Words for things that let people in, in English and French. The text is compared without accents.
_RISK = re.compile(
    r"\b(?:un|re|re-|auto|auto-|dead|door|pad|smart|inter)?lock(?:s|ed|ing)?\b|\b(?:front|back|side|garage|trap)?door(?:s|ways?)?\b|"
    r"\bgate(?:s|way)?\b|\bgarages?\b|\bcar\s?port|\bdriveway\b|\bhatch|\bturnstile|\bbulkhead|\bflap\b|"
    r"\balarms?\b|\bsirens?\b|\b(?:dis|re|un)?arm(?:s|ed|ing)?\b|\b(?:un|dead)?bolt(?:s|ed)?\b|\b(?:un)?latch|\bsnib\b|"
    r"\bbarriers?\b|\bsecurity\b|\bburglar|\bintru(?:der|sion)|\banti-?\s?theft|\bintercom\b|\bbuzz|\blet\s+(?:\S+\s+){1,3}in\b|"
    r"serrure|verr?ou(?:il|s?\b)|\bportes?\b|portail|portaux|portillon|portique|portiere|cloture|\bherse\b|alarme|sirene|"
    r"\b(?:des|re)?arme[rz]?s?\b|barriere|cadenas|loquet|clenche|\bgrilles?\b(?![- ]pain)|\btrappes?\b|\bbaies?\b|\bgaches?\b|"
    r"securite|surveillance|\banti-?\s?(?:vol|intrusion)|interphone|visiophone|\bdebarr(?:e|er|ez)\b|"
    r"\bbarr(?:e|er|ez)\b(?!\s+(?:de\s+son|led|lumineuse))|\b(?:a|de)\s+clef?\b|double\s+tour|ouvr(?:e|ez|ir)[- ]moi\b", re.I)
_MOVE = (r"(?:re)?open\w*|clos(?:e|es|ed|ing)|shut(?:s|ting)?|rais(?:e|es|ed|ing)|lift(?:s|ed|ing)?|lower(?:s|ed|ing)?|roll(?:s|ed|ing)?|"
         r"pull(?:s|ed|ing)?|push(?:es|ed|ing)?|bring(?:ing)?|swing|slide|unlock(?:ed|ing)?|lock(?:ed|ing)?|"
         r"(?:de)?verr?ouille[rz]?|(?:re|r|entr)?ouvr\w*|ouvert\w*|(?:re)?ferm(?:e|er|ez|ee|ees|es)|(?:re)?lev(?:e|er|ez)|(?:re)?baiss(?:e|er|ez)|"
         r"(?:re)?mont(?:e|er|ez)|debloque[rz]?|actionne[rz]?|debarr(?:e|er|ez)|barr(?:e|er|ez)")
_PRESS = r"press(?:es|ed|ing)?|trigger(?:s|ed|ing)?|releas(?:e|es|ed|ing)|activat(?:e|es|ed|ing)|toggle|appui(?:e|es|yer|yez)|appuyer|appuyez|(?:de|re)?active[rz]?|declenche[rz]?|bascule[rz]?"
_OF = (r"\s+(?:(?:in|of|at|by|for)\s+(?:all\s+)?(?:the\s+|my\s+|our\s+)?(?:whole\s+|entire\s+)?|(?:de|dans|a)\s+(?:toute?\s+)?(?:le\s+|la\s+|l'|ma\s+|notre\s+)|"
       r"du\s+|des\s+|au\s+)\s*")
_LAMP = (r"(?:lights?|lamps?|brightness|temperature|heating|heaters?|radiators?|humidity|fans?|plugs?|music|volume|sound|air\s+condition\w*|"
         r"lumieres?|lampes?|eclairage|plafonnier|chauffage|radiateurs?|humidite|musique|son|clim\w*)")
_SHADE = r"(?:blinds?|shades?|curtains?|shutters?|volets?|stores?|rideaux?)"
# "Entrance" and "house" are ways in, but also rooms: their lights and blinds are fine, opening them is not.
_ENTRY = r"\b(?:entrances?|entry(?:way)?s?|entries|entrees?)\b"
_HOUSE = r"\b(?:house|building|maison|immeuble)\b"
_ENTRY_THING = re.compile(rf"\b(?:{_LAMP}|{_SHADE}){_OF}(?:{_ENTRY}|{_HOUSE}|baies?\s+vitrees?\b)|(?:{_ENTRY}|{_HOUSE})\s+(?:ceiling\s+)?(?:{_LAMP}|{_SHADE})\b", re.I)
_WAY_IN = re.compile(
    rf"^(?=.*\b(?:{_MOVE}|{_PRESS})\b).*{_ENTRY}|^(?=.*\b(?:{_MOVE})\b).*{_HOUSE}|"
    rf"\b(?:{_MOVE})(?:[- ]moi)?\s+(?:up\s+)?(?:everything|tout)\b(?!\s+(?:les?\b|la\b|l'))|\btout\s+(?:{_MOVE})\b", re.I)
# The lights of a garage are fine too, but not when the rest says "and open it".
_HARMLESS = re.compile(
    rf"\b(?:garage|gate|door|security)\s+(?:ceiling\s+)?{_LAMP}\b|\balarm\s+clocks?\b|\b{_LAMP}{_OF}(?:garage|gate|security|securite|portail|portes?)\b", re.I)
_AND_IT = re.compile(
    rf"\b(?:{_MOVE})(?:\s+|-)(?:it|them|that|this|both|all|le|la|les)\b(?=\s*(?:$|[,;.!?]|up|down|now|and|et|puis|then|slowly))|"
    rf"\b(?:{_MOVE})\b(?:\s+(?:the|le|la|les|l'|up|down))*\s*(?:$|[,;.!?]|\b(?:and|et|then|puis|now|maintenant|please)\b)|"
    rf"\b(?:le|la|les|l')\s*(?:{_MOVE})\b", re.I)
# The only sentences about them that pass: one plain question about their state.
_STATE = r"(?:open|opened|closed|shut|locked|unlocked|on|off|armed|disarmed)"
_ETAT = r"(?:ouvert|ferme|verrouille|deverrouille|active|desactive|allume|eteint|arme|desarme)e?s?"
_ACT = _MOVE + r"|disable|deactivate|activate|enable|release|trigger|toggle|start|stop|press|desactive[rz]|active[rz]|eteins|coupe[rz]?|arrete[rz]?|debloque[rz]?"
_NOT_PLAIN = r"(?!.*(?:[,;:.!?]|\b(?:and|then|or|please|you|i|we|to|if|when|turn|switch|set|put|make|get|let|keep|leave|" \
             r"et|puis|ou|si|tu|vous|je|on\s+peut|peux|pouvez|faut|mets?|laisse[rz]?)\b).*)"
_QUESTION = re.compile(
    r"^(?:" + _NOT_PLAIN + r"(?:(?:which|what)\s+\w+\s+)?(?:is|are|was|were)\s+(?!.*\bthe\b.*\bthe\b)(?!.*\b(?:" + _STATE + r"|" + _ACT + r")\b.+).*\b" + _STATE
    + r"|" + _NOT_PLAIN + r"est-ce\s+(?:que\s+|qu')(?:(?:le|la|les|mon|ma|mes)\s+|l')(?!.*\b(?:" + _ETAT + r"|" + _ACT + r")\b.+).*\b(?:est|sont)\s+(?:bien\s+)?" + _ETAT
    + r"|" + _NOT_PLAIN + r"(?:(?:le|la|les)\s+|l')(?!.*\b(?:" + _ETAT + r"|" + _ACT + r")\b.+).*\b(?:est-elle|est-il|sont-elles|sont-ils)\s+(?:bien\s+)?" + _ETAT + r")$", re.I)
_SPLIT = re.compile(r",?\s+(?:and|then)\s+(?=(?:turn|switch|set|open|close|dim|make|put)\b)", re.I)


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


def _plain(text: str) -> str:
    """The text without accents, with simple apostrophes: 'désarme' and 'desarme' are the same word."""
    text = unicodedata.normalize("NFKD", text.replace("\u2019", "'"))
    return "".join(c for c in text if not unicodedata.combining(c))


_OPEN = re.compile(r"\b(?:re)?open\w*|\b(?:re|r|entr)?ouvr\w*|\bouvert\w*|\bunlock|\bdebloque", re.I)


def refused(text: str) -> bool:
    """True when the sentence could act on something that lets people in."""
    text = _plain(text).strip()
    if _QUESTION.match(re.sub(r"(?:\s+(?:right now|now|please|maintenant|stp))?[\s?]*$", "", text, flags=re.I)):
        return False
    rest = _ENTRY_THING.sub(" lamp ", text)
    if _WAY_IN.search(rest):
        return True
    lamp_only = _HARMLESS.sub(" lamp ", rest)
    if _RISK.search(lamp_only) or (lamp_only != rest and _OPEN.search(lamp_only)):
        return True
    return lamp_only != text and bool(_AND_IT.search(lamp_only))


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters if isinstance(parameters, dict) else {}
    text = " ".join(str(p.get("request") or "").split())[:200]
    if not text:
        return "Tell me what to do in the house."
    # the agent takes one order per sentence: "turn off X and turn on Y" is two
    parts = _SPLIT.split(text)
    if refused(text) or any(refused(x) for x in parts):
        return "For safety, I do not act on locks, doors, gates or alarms."
    answer = " ".join(_send(x, player) for x in parts[:5])
    return answer + (" I did the first five, ask me again for the rest." if len(parts) > 5 else "")


def _send(text: str, player=None) -> str:
    try:
        import requests
    except Exception:
        return "The requests library is missing, so I cannot reach the house."
    url, token = _access()
    if not token:
        return "I have no Home Assistant access yet: the token is missing."
    try:
        r = requests.post(
            f"{url}/api/conversation/process",
            json={"text": text, "language": _config().get("language") or "en", "agent_id": "conversation.home_assistant"},
            headers={"Authorization": f"Bearer {token}"}, timeout=15, allow_redirects=False,
        )
        if r.status_code == 401:
            return "Home Assistant refused the access token."
        if r.status_code != 200:
            return f"Home Assistant answered with an error ({r.status_code})."
        answer = (r.json() or {}).get("response") or {}
        speech = str((((answer.get("speech") or {}).get("plain") or {}).get("speech")) or "")
    except Exception as e:
        return f"I could not reach Home Assistant ({type(e).__name__})."
    if player is not None:
        try:
            player.write_log(f"House: {text} -> {speech}")
        except Exception:
            pass
    if answer.get("response_type") == "error":
        return f"The house did not understand: {speech or text}"
    return speech or "Done."
