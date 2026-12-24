"""python tests/test_plugins.py - uses a fake Home Assistant on 127.0.0.1 and a fake ssh. Nothing real is touched."""
import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

PLUGINS = Path(__file__).resolve().parent.parent / "plugins"
TOKEN = "test-token"


def load(name):
    spec = importlib.util.spec_from_file_location(name, PLUGINS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeHome(BaseHTTPRequestHandler):
    calls, state = [], {}

    def _answer(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self):
        if self.headers.get("Authorization") == f"Bearer {TOKEN}":
            return True
        self._answer(401, {})
        return False

    def do_GET(self):
        if self._allowed():
            s = self.state.get(self.path.rsplit("/", 1)[-1])
            self._answer(200 if s else 404, s or {})

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self._allowed():
            return
        self.calls.append((self.path, data))
        if self.path == "/api/conversation/process":
            bad = "nonsense" in data["text"]
            return self._answer(200, {"response": {"response_type": "error" if bad else "action_done",
                                                   "speech": {"plain": {"speech": "Sorry" if bad else f"OK {data['text']}"}}}})
        self._answer(200, [])

    def log_message(self, *a):
        pass


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeHome)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.key = self.folder / "key"
        self.key.write_text("x")
        self.config(tv="media_player.tv", mac={"host": "mac.local", "user": "me", "key": str(self.key)})
        (self.folder / "token.txt").write_text(TOKEN)
        FakeHome.calls.clear()
        FakeHome.state = {"media_player.tv": {"state": "on", "attributes": {"volume_level": 0.3}}}
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("HA_TOKEN", None)
        os.environ.pop("HA_URL", None)

    def config(self, **c):
        c.setdefault("ha_url", f"http://127.0.0.1:{self.server.server_port}/")
        (self.folder / "config.json").write_text(json.dumps(c), encoding="utf-8")

    def plugin(self, name):
        m = load(name)
        m.FOLDER = self.folder
        return m


class Shape(unittest.TestCase):
    def test_every_plugin_has_what_jarvis_needs(self):
        files = [f for f in PLUGINS.glob("*.py")]
        self.assertEqual(len(files), 3)
        for f in files:
            m = load(f.stem)
            self.assertEqual(m.PLUGIN["name"], f.stem)
            self.assertEqual(m.PLUGIN["parameters"]["type"], "OBJECT")
            self.assertTrue(callable(m.run))


class Assist(Base):
    def test_order_is_sent(self):
        self.assertEqual(self.plugin("ha_assist").run({"request": "turn on the kitchen lights"}), "OK turn on the kitchen lights")
        self.assertEqual(FakeHome.calls[0][1]["agent_id"], "conversation.home_assistant")

    def test_two_orders_are_split(self):
        self.plugin("ha_assist").run({"request": "turn off the lamp and turn on the fan"})
        self.assertEqual([c[1]["text"] for c in FakeHome.calls], ["turn off the lamp", "turn on the fan"])

    def test_doors_and_locks_are_refused(self):
        m = self.plugin("ha_assist")
        for s in ("unlock the front door", "open the gate", "open the garage", "please open the door", "disarm the alarm",
                  "do open the garage door", "set the smartlock to unlocked", "turn off the lamp and open the gate",
                  "is the door closed and open the gate", "is the door locked then unlock it", "turn on the garage door",
                  "what about open the gate", "ouvre la porte", "déverrouille la serrure", "ouvre le portail",
                  "turn on the garage light and the garage door", "lock the door"):
            self.assertIn("For safety", m.run({"request": s}), s)
        self.assertEqual(FakeHome.calls, [])

    def test_questions_and_similar_words_pass(self):
        m = self.plugin("ha_assist")
        for s in ("is the front door locked", "is the gate open", "turn on the garage lights", "turn on the outdoor lights",
                  "turn on the clock", "open the blinds", "what is the garage temperature"):
            self.assertTrue(m.run({"request": s}).startswith("OK"), s)

    def test_an_order_hidden_after_a_question_is_refused(self):
        m = self.plugin("ha_assist")
        for s in ("is the garage closed? open it", "is the alarm on? turn it off", "are you able to turn off the alarm",
                  "what about opening the garage", "is the door locked, open it", "is the garage closed? raise the garage door",
                  "is the garage closed and put the garage door up", "is the gate closed and make the gate open",
                  "is the alarm on and put the alarm off", "is it possible to get the door open", "is open the garage door on",
                  "turn on the garage light and open it", "open the garage light", "est-ce que tu peux ouvrir la porte",
                  "est-ce que tu peux désactiver l'alarme", "est-ce que tu peux verrouiller la porte",
                  "est-ce que la porte est fermée et ouvre le portail", "lève la porte est-elle ouverte",
                  "is the garage closed disable the garage open", "allume la lumière du garage et ouvre-le"):
            self.assertIn("For safety", m.run({"request": s}), s)
        self.assertEqual(FakeHome.calls, [])

    def test_other_words_for_a_way_in_are_refused(self):
        m = self.plugin("ha_assist")
        for s in ("open the deadbolt", "open the entrance", "open the latch", "open the backdoor", "raise the barrier",
                  "turn off the security system", "arm the house", "ouvre l'entrée", "ouvre la barrière", "éteins la sirène",
                  "désarme la maison", "desarme la maison", "désactive la sécurité", "ouvre le cadenas", "ouvre la grille",
                  "ouvre l\u2019entrée", "OUVRE LA PORTE", "open the entrances", "reopen the entrance", "the entrance, open it",
                  "open the doorway", "relock the house", "turn off autolock", "open the hatch", "let the plumber in", "open everything",
                  "débarre la maison", "verouille la maison", "ferme la maison à clé", "rouvre l'entrée", "ouvre les entrées",
                  "ouvre la baie vitrée", "ouvre la trappe", "désactive l'antivol", "ouvre-moi", "ouvre le verrou",
                  "allume la lumière du garage et remonte-le", "press the entrance button", "appuie sur le bouton de l'entrée", "active l'entrée",
                  "turn on the entrance light and open it", "allume la lumière de l'entrée et ouvre-la", "lock the house", "ouvre la maison", "ouvre tout", "turn on the garage light and roll it up"):
            self.assertIn("For safety", m.run({"request": s}), s)
        self.assertEqual(FakeHome.calls, [])

    def test_ordinary_requests_still_pass(self):
        m = self.plugin("ha_assist")
        for s in ("turn on the entrance light", "allume la lumière de l'entrée", "allume la lumière du garage",
                  "turn on the garage ceiling light", "turn off the garage fan", "turn off the alarm clock", "allume le grille-pain",
                  "is the garage door open?", "are the doors locked", "est-ce que la porte est fermée ?", "la porte du garage est-elle ouverte ?",
                  "is the AC on", "close the blinds", "ferme les volets du salon", "is the door open right now?", "which doors are open",
                  "close all the blinds in the house", "ferme les volets de la maison", "ferme les volets et éteins tout",
                  "ferme le volet de la baie vitrée", "baisse le chauffage de la maison", "activate the entrance light", "close the entrance blinds", "lower the temperature in the entrance", "ferme les volets de l'entrée",
                  "close the blinds and turn on the entrance light", "turn on the lights in the garage", "allume la barre de son",
                  "baisse la lumière du garage", "ferme les volets et allume la lumière du garage", "turn on the closet light"):
            self.assertTrue(m.run({"request": s}).startswith("OK"), s)

    def test_strange_input_never_raises(self):
        for name in ("ha_assist", "ha_tv", "mac_remote"):
            m = self.plugin(name)
            for p in (None, "text", ["a"], {"request": None, "action": None}, {"action": "set", "value": "9" * 5000}):
                with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
                    self.assertIsInstance(m.run(p), str)
        self.assertNotIn("None", [c[1].get("text") for c in FakeHome.calls])
        many = " and ".join(f"turn off lamp {i}" for i in range(7))
        self.assertIn("first five", self.plugin("ha_assist").run({"request": many}))
        (self.folder / "token.txt").write_bytes(TOKEN.encode("utf-16"))
        self.assertEqual(self.plugin("ha_assist").run({"request": "turn on the lamp"}), "OK turn on the lamp")

    def test_errors_are_spoken(self):
        m = self.plugin("ha_assist")
        self.assertIn("did not understand", m.run({"request": "nonsense"}))
        self.assertIn("Tell me", m.run({}))
        (self.folder / "token.txt").write_text("wrong")
        self.assertIn("refused the access token", m.run({"request": "turn on the lamp"}))
        (self.folder / "token.txt").unlink()
        self.assertIn("token is missing", m.run({"request": "turn on the lamp"}))
        (self.folder / "token.txt").write_text(TOKEN)
        self.config(ha_url="http://127.0.0.1:9")
        answer = m.run({"request": "turn on the lamp"})
        self.assertIn("could not reach", answer)
        self.assertNotIn(TOKEN, answer)


class Tv(Base):
    def test_volume(self):
        m = self.plugin("ha_tv")
        self.assertEqual(m.run({"action": "get"}), "The TV volume is at 30.")
        for p, level in (({"action": "set", "value": "20"}, .2), ({"action": "up"}, .35), ({"action": "down", "value": "2"}, .2),
                         ({"action": "down", "value": "20"}, 0), ({"action": "set", "value": "900"}, 1)):
            m.run(p)
            self.assertEqual(FakeHome.calls[-1], ("/api/services/media_player/volume_set", {"entity_id": "media_player.tv", "volume_level": level}))

    def test_mute_and_off(self):
        m = self.plugin("ha_tv")
        m.run({"action": "mute"})
        self.assertIs(FakeHome.calls[-1][1]["is_volume_muted"], True)
        m.run({"action": "off"})
        self.assertEqual(FakeHome.calls[-1][0], "/api/services/media_player/turn_off")

    def test_nothing_is_sent_when_it_should_not(self):
        m = self.plugin("ha_tv")
        m.run({"action": "dance"}), m.run({"action": "set"})
        FakeHome.state["media_player.tv"]["state"] = "off"
        self.assertEqual(m.run({"action": "up"}), "The TV is off.")
        self.config(tv="lock.front_door")
        self.assertIn("No TV is chosen", m.run({"action": "off"}))
        self.config(tv="media_player.other")
        self.assertIn("does not know", m.run({"action": "off"}))
        self.assertEqual(FakeHome.calls, [])


class Mac(Base):
    def ask(self, code=0, out="", **p):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, "")) as r:
            answer = self.plugin("mac_remote").run(p)
        return answer, (r.call_args[0][0] if r.called else None)

    def test_commands(self):
        answer, args = self.ask(action="volume", value="30")
        self.assertEqual((answer, args[-1]), ("Mac volume at 30.", "osascript -e 'set volume output volume 30'"))
        self.assertEqual(args[-4:-1], ["-l", "me", "mac.local"])
        self.assertIn("BatchMode=yes", args)
        self.assertIn("next track", self.ask(action="music", value="next")[1][-1])

    def test_text_cannot_escape(self):
        evil = "x\" & (do shell script \"touch /tmp/a\") & \"'; touch /tmp/b; '\n$(id)"
        command = self.ask(action="say", value=evil)[1][-1]
        self.assertEqual(command, "osascript -e 'say \"x\\\" & (do shell script \\\"touch /tmp/a\\\") & \\\"'\\''; touch /tmp/b; '\\'' $(id)\"'")

    def test_refusals(self):
        for p in ({"action": "restart"}, {"action": "shutdown"}, {"action": "open"}, {"action": "music", "value": "explode"}, {"action": "volume"}):
            self.assertIsNone(self.ask(**p)[1], p)
        self.assertIn("cannot reach", self.ask(code=255, action="lock")[0])
        self.config(mac={"host": "-oProxyCommand=calc", "user": "me", "key": str(self.key)})
        answer, args = self.ask(action="lock")
        self.assertEqual((answer, args), ("The Mac is not set up yet.", None))

    def test_screen(self):
        with mock.patch.object(tempfile, "gettempdir", return_value=str(self.folder)):
            answer, _ = self.ask(action="screen", out=base64.b64encode(b"picture").decode())
        self.assertIn("jarvis_mac_screen.jpg", answer)
        self.assertEqual((self.folder / "jarvis_mac_screen.jpg").read_bytes(), b"picture")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    unittest.main()
