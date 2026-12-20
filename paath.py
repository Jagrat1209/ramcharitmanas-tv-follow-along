"""Local Paath operator, display, audio rehearsal and advisory live tracking."""

import argparse
import bisect
import errno
import hashlib
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from html import escape
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from copy import copy
from alignment import HindiAlignment, EVENT_MODES
from audio_input import AudioError, WHISPER_PORT, WhisperCpp, LocalWhisper
from rehearsal_player import RECORDING, RecordingMatch, score_for_player
from rehearsal_lab import MAX_CLIP, Rehearsals
from audio_sync import Matcher, SYNC_FORMS
from live_suggest import LiveSuggest, input_devices
from mic_bank import selected_devices
from phone_access import PHONE_PORT, PhoneAccess, PhoneError, make_qr_svg
from windows_host import allow_sleep, disable_quick_edit, keep_awake
from reading_track import build_track, load_boxes


ROOT = Path(__file__).resolve().parent
INK_PATH = ROOT / "book-ink.zip"
HOST = "127.0.0.1"
APP_VERSION = "v3.2"
OPERATOR_PORTS = (8765, 8775, 8815, 8825, 8845, 8865)
REHEARSAL_PORTS = (8786, 8796, 8806, 8836, 8856, 8876)
DEFAULT_STATE = ROOT / f"position-{APP_VERSION}.json"
TV_TIMEOUT = 3
STATIC = {
    "/": ("operator.html", "text/html; charset=utf-8"),
    "/tv": ("tv.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/shared.js": ("shared.js", "text/javascript; charset=utf-8"),
    "/operator.js": ("operator.js", "text/javascript; charset=utf-8"),
    "/suggest.js": ("suggest.js", "text/javascript; charset=utf-8"),
    "/listen": ("listen.html", "text/html; charset=utf-8"),
    "/listen.css": ("listen.css", "text/css; charset=utf-8"),
    "/listen.js": ("listen.js", "text/javascript; charset=utf-8"),
    "/replay": ("replay.html", "text/html; charset=utf-8"),
    "/replay.js": ("replay.js", "text/javascript; charset=utf-8"),
    "/replay.css": ("replay.css", "text/css; charset=utf-8"),
    "/library.js": ("library.js", "text/javascript; charset=utf-8"),
    "/timeline.js": ("timeline.js", "text/javascript; charset=utf-8"),
    "/phone-pairing.js": ("phone-pairing.js", "text/javascript; charset=utf-8"),
    "/tv.js": ("tv.js", "text/javascript; charset=utf-8"),
    "/assets/NotoSansDevanagari.ttf": ("assets/NotoSansDevanagari.ttf", "font/ttf"),
    "/assets/OFL.txt": ("assets/OFL.txt", "text/plain; charset=utf-8"),
}
PHONE_STATIC = {
    "/style.css", "/shared.js", "/operator.js",
    "/assets/NotoSansDevanagari.ttf", "/favicon.ico",
}
PHONE_READ = {"/api/state", "/api/pages", "/api/quick-jump", "/api/passages", "/suggest.js"}
BOOK_PAGE = re.compile(r"/book/\d{4}\.png")


class Recital:
    def __init__(self, state_file, whisper_port=WHISPER_PORT, rehearsal=False):
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        self.sequence = 0
        self.view_revision = 0  # bumps when a TV setting changes
        self.highlight = True   # live word highlight on the TV while listening
        self.highlight_style = "words"  # or "line": the whole line being sung
        self.last_tv_seen = None
        self.last_auto_from = None
        self.recovery_note = None
        source = json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))
        passages = sorted(source["passages"], key=lambda verse: verse["order"])
        if not passages or len({verse["id"] for verse in passages}) != len(passages):
            raise ValueError("Passage data must contain unique IDs and at least one passage.")
        self.steps = [{**passage, "step_id": passage["id"]} for passage in passages]
        self.version = APP_VERSION
        self.coverage = source["coverage"]
        self.state_file = state_file if state_file is not None else DEFAULT_STATE
        self.indices = {step["step_id"]: i for i, step in enumerate(self.steps)}
        self.upcoming_dohas = self.find_upcoming_dohas(self.steps)
        self.doha_indices = [i for i, step in enumerate(self.steps) if step["form"] == "दोहा"]
        self.quick_jumps = self.make_quick_jumps(self.steps)

        self.pages = sorted({page for verse in passages for page in verse["printed_pages"]})
        self.index = 0
        try:
            load_from = self.state_file
            if state_file is None and not load_from.exists():
                previous_positions = (
                    ROOT / f"position-{version}.json"
                    for version in ("v3.1", "v3.0", "v2.6.2", "v2.6.1", "v2.6", "v2.5", "v2.4", "v2.3", "v2.2", "v2.1", "v2.0", "v2.0-pilot.2", "v2.0-pilot.1", "v2.0-pilot", source["version"], source.get("previous_version"))
                    if version
                )
                load_from = next((path for path in previous_positions if path.exists()), load_from)
            saved = json.loads(load_from.read_text(encoding="utf-8"))
            index = self.indices.get(saved["step_id"])
            if index is None and load_from != self.state_file:
                index = next(
                    (i for i, step in enumerate(self.steps)
                     if saved["passage_id"] in step["passage_ids"]), None
                )
            if index is None:
                raise ValueError("The saved passage is missing.")
            if load_from != self.state_file:
                self.save(self.steps[index])
            self.index = index
        except FileNotFoundError:
            if rehearsal and state_file is not None:
                self.index = self.indices["baal-chaupai-p019-01"]
        except (OSError, ValueError, KeyError, TypeError):
            self.recovery_note = "The saved position could not be read. The app opened at the start."
            print(self.recovery_note, file=sys.stderr)

        matcher = Matcher(self.steps)
        self.engines = {"alignment": HindiAlignment(), "whisper": WhisperCpp(whisper_port),
                        "whisper-base": LocalWhisper("base"), "whisper-small": LocalWhisper("small"),
                        **{mode: HindiAlignment(prediction=mode) for mode in EVENT_MODES},
                        "paced": HindiAlignment(prediction="paced"),
                        "alternating": HindiAlignment(prediction="alternating"),
                        "sensitive": HindiAlignment(prediction="sensitive"),
                        "recording": RecordingMatch(matcher)}
        self.suggest = LiveSuggest(
            matcher, self.engines["alignment"], self.lock, self.steps[self.index]["id"],
            self.state_file.with_suffix(".sync.jsonl"),
        )
        self.suggest.practice_enabled = rehearsal
        self.suggest.models = [key for key,engine in self.engines.items()
                               if isinstance(engine,LocalWhisper) and engine.installed()]
        self.suggest.advance = self.auto_advance
        self.suggest.on_change = self.changed.notify_all
        self.word_boxes = load_boxes(ROOT / "word-boxes.json")
        self.tracks = {}
        self.lab = Rehearsals(self.state_file.parent / "rehearsal" / "takes", matcher, self.version) if rehearsal else None

    @staticmethod
    def make_quick_jumps(steps):
        kands = {}
        for step in steps:
            name = step["kand"]
            kand = kands.setdefault(name, {"name": name, "step_id": step["id"], "verses": []})
            if (number := step.get("jump_number")) is not None:
                kand["verses"].append({
                    "step_id": step["id"],
                    "form": step["form"],
                    "label": step["verse_number"],
                    "number": number,
                    "suffix": step.get("suffix"),
                    "page": step["printed_pages"][0],
                })
        return list(kands.values())

    @staticmethod
    def find_upcoming_dohas(steps):
        numbers = [None] * len(steps)
        upcoming = None
        kand = None
        for i in range(len(steps) - 1, -1, -1):
            if kand != steps[i]["kand"]:
                upcoming = None
                kand = steps[i]["kand"]
            numbers[i] = upcoming
            if steps[i]["form"] == "दोहा" and steps[i].get("jump_number") is not None:
                upcoming = steps[i]["verse_number"]
        return numbers

    def save(self, step):
        state = {"passage_id": step["id"], "step_id": step["step_id"]}
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.state_file.parent,
                prefix=f".{self.state_file.name}.", suffix=".tmp", delete=False
            ) as output:
                temporary = Path(output.name)
                json.dump(state, output, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.state_file)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def cursor(self):
        return (f"{self.suggest.instance}-{self.sequence}-{self.view_revision}"
                f"-{self.suggest.reading.revision}")

    def reading_view(self):
        """Live progress through the current passage for the TV, or None."""
        live, step = self.suggest, self.steps[self.index]
        if (not self.highlight or not live.active or live.is_input_test
                or live.reading.passage_id != step["id"]):
            return None
        if step["id"] not in self.tracks:
            self.tracks[step["id"]] = build_track(step, self.word_boxes.get(step["id"]))
        track = self.tracks[step["id"]]
        if not track:
            return None
        return {"step_id": step["id"], "track": track, "style": self.highlight_style, **live.reading.snapshot()}

    def snapshot(self, operator=False):
        steps, i = self.steps, self.index
        return {
            "version": self.version,
            "cursor": self.cursor(),
            "highlight": self.highlight,
            "highlight_style": self.highlight_style,
            "reading": self.reading_view(),
            "book_progress": round(i / max(1, len(steps) - 1), 4),
            "coverage": self.coverage,
            "earlier": steps[i - 2] if i > 1 else None,
            "previous": steps[i - 1] if i > 0 else None,
            "current": steps[i],
            "next": steps[i + 1] if i + 1 < len(steps) else None,
            "later": steps[i + 2] if i + 2 < len(steps) else None,
            "upcoming_doha": self.upcoming_dohas[i],
            "has_previous_doha": bool(self.doha_indices and i > self.doha_indices[0]),
            "has_next_doha": bool(self.doha_indices and i < self.doha_indices[-1]),
            "tv_connected": self.last_tv_seen is not None
            and time.monotonic() - self.last_tv_seen < TV_TIMEOUT,
            "recovery_note": self.recovery_note,
            "tracking_light": self.suggest.tracking_light(),
            **({"suggest": self.suggest.snapshot()} if operator else {}),
        }

    def read(self, tv=False, operator=False, after=None):
        with self.changed:
            if tv:
                self.last_tv_seen = time.monotonic()
                if after:
                    # Release the recital lock between moves. The bounded heartbeat
                    # keeps disconnect detection and restart recovery independent.
                    self.changed.wait_for(lambda: after != self.cursor(), timeout=1.0)
            return self.snapshot(operator)

    def page_entries(self, page):
        steps = self.steps
        return [
            {
                "previous": steps[i - 1] if i > 0 else None,
                "current": step,
                "next": steps[i + 1] if i + 1 < len(steps) else None,
            }
            for i, step in enumerate(steps) if page in step["printed_pages"]
        ]

    def set_position(self, index):
        """Save before publishing a move. Caller holds the recital lock."""
        if index != self.index:
            self.save(self.steps[index])
            self.index = index
            self.recovery_note = None
            self.sequence += 1
            self.changed.notify_all()
        self.suggest.reset(self.steps[index]["id"])

    def auto_advance(self, match):
        """Advance one eligible block through the same path the TV and phone use."""
        here = self.steps[self.index]["id"]
        next_index = self.index + 1
        if (match.from_id != here or self.suggest.matcher.availability(here) != "ready" or
                next_index >= len(self.steps) or match.passage_id != self.steps[next_index]["id"]):
            return False
        self.set_position(next_index)
        self.last_auto_from = here
        return True

    def update(self, command, operator=False):
        with self.lock:
            index = self.index
            action = command.get("action")
            if action in ("previous", "next"):
                delta = -1 if action == "previous" else 1
                index = max(0, min(index + delta, len(self.steps) - 1))
                if action == "next" and self.last_auto_from and command.get("from_step_id") == self.last_auto_from:
                    # Next was pressed while the screen still showed the block
                    # that Auto just left. Accept one move and reset the tracker.
                    index = self.index
            elif action in ("next_doha", "previous_doha"):
                # If Auto advanced while the old screen was visible, navigate
                # from the block the reader actually saw.
                start = self.index
                if self.last_auto_from and command.get("from_step_id") == self.last_auto_from:
                    start = self.indices[self.last_auto_from]
                if action == "next_doha":
                    target = bisect.bisect_right(self.doha_indices, start)
                else:
                    target = bisect.bisect_left(self.doha_indices, start) - 1
                if not 0 <= target < len(self.doha_indices):
                    return self.snapshot(operator)
                index = self.doha_indices[target]
            elif action == "jump":
                index = self.indices.get(command.get("step_id"))
                if index is None:
                    raise ValueError("That passage is unavailable. Select the printed page again.")
            else:
                raise ValueError("Unknown recital command.")

            self.set_position(index)
            self.last_auto_from = None
            return self.snapshot(operator)

    def live_engine(self, key, timed_fallback=None):
        """Reuse an initialized session. An in-flight stream keeps its original policy."""
        engine = self.engines.get(key)
        if isinstance(engine,HindiAlignment) and engine.session is None:
            loaded = next((e for e in self.engines.values() if isinstance(e,HindiAlignment)
                           and e.session is not None and e.directory == engine.directory),None)
            if loaded:
                new = copy(loaded)
                new.name, new.prediction, new.thresholds = engine.name,engine.prediction,engine.thresholds
                new.timed_fallback = False
                self.engines[key] = engine = new
        if key in EVENT_MODES:
            enabled = self.suggest.timed_fallback if timed_fallback is None else timed_fallback
            if engine.timed_fallback != enabled:
                engine = copy(engine)
                engine.timed_fallback = enabled
                self.engines[key] = engine
        return engine

    def refresh_inputs(self):
        """Re-read Windows inputs without holding the recital lock."""
        with self.lock:
            if self.lab and self.lab.status()["status"] in ("running", "stopping"):
                raise ValueError("Finish or cancel the recording test before starting Suggest.")
            if self.suggest.worker and self.suggest.worker.is_alive():
                raise ValueError("Stop listening and wait for the input to close before refreshing.")
        return input_devices(refresh=True)

    def update_suggest(self, command, phone=False):
        action = command.get("action")
        if action == "refresh-inputs":
            return self.refresh_inputs()
        # Resolve the chosen microphones before taking the recital lock, since
        # listing Windows inputs can be slow.
        device = (selected_devices(command, input_devices)
                  if action in ("start", "auto", "test-input") else None)
        with self.lock:
            live = self.suggest
            if phone and (action not in ("start","auto","test-input","stop","refresh-inputs",
                                         "mode","switch","accept","choose","fallback","highlight") or command.get("engine")=="recording"
                          or (live.is_practice and action!="stop")):
                raise ValueError("Use the laptop for recordings.")
            if (command.get("action") != "stop" and self.lab and
                    self.lab.status()["status"] in ("running", "stopping")):
                raise ValueError("Finish or cancel the recording test before starting Suggest.")
            if action == "highlight":
                if type(command.get("enabled")) is not bool:
                    raise ValueError("Choose on or off for the TV highlight.")
                style = command.get("style", self.highlight_style)
                if style not in ("words", "line"):
                    raise ValueError("Choose words or whole line for the TV highlight.")
                self.highlight = command["enabled"]
                self.highlight_style = style
                self.view_revision += 1
                self.changed.notify_all()
            elif action == "fallback":
                enabled = command.get("enabled")
                if (command.get("instance")!=live.instance or type(command.get("revision")) is not int
                        or command["revision"]!=live.revision):
                    raise ValueError("The session changed. Check the current tracking settings.")
                if (type(enabled) is not bool or live.is_input_test or live.is_practice
                        or (live.profile or "balanced") not in EVENT_MODES):
                    raise ValueError("Choose Safe, Balanced, Aggressive or Very Aggressive to use timed fallback.")
                if live.active:
                    if not isinstance(live.recognizer,HindiAlignment) or live.recognizer.session is None:
                        raise ValueError("Wait for Hindi alignment to finish loading.")
                    live.recognizer = self.live_engine(live.profile,enabled)
                live.timed_fallback = enabled
                # Reject in-flight results and discard a pending deadline without moving the TV.
                live.reset(live.passage_id)
            elif action == "choose":
                key = command.get("engine")
                if (live.active or command.get("instance") != live.instance
                        or type(command.get("revision")) is not int or command["revision"] != live.revision):
                    raise ValueError("The session changed. Check the current model.")
                if not isinstance(key,str) or key not in self.engines:
                    raise ValueError("Choose a listed recognition model.")
                if isinstance(self.engines[key],LocalWhisper) and not self.engines[key].installed():
                    raise ValueError("This model is missing on the laptop.")
                live.profile = key
                live.revision += 1
                live.status,live.detail = "manual",""
            elif action in ("mode","switch","accept"):
                if (not live.active or live.is_input_test or type(command.get("revision")) is not int
                        or command["revision"] != live.revision or command.get("instance") != live.instance):
                    raise ValueError("The session changed. Check the current passage.")
                if action == "accept":
                    state = live.snapshot()
                    target = state["proposal"] or state["recovery"]
                    if not target or command.get("target") != target["id"]:
                        raise ValueError("That suggestion expired. Check the current passage.")
                    self.set_position(self.indices[target["id"]])
                    self.last_auto_from = None
                else:
                    if action == "mode":
                        mode = command.get("engine")
                        if (mode not in EVENT_MODES or not isinstance(live.recognizer,HindiAlignment)
                                or live.recognizer.session is None):
                            raise ValueError("Wait for Hindi alignment to finish loading.")
                        live.recognizer = self.live_engine(mode)
                        live.profile = mode
                    else:
                        if type(command.get("auto")) is not bool:
                            raise ValueError("Choose Suggest or Auto.")
                        live.auto = command["auto"]
                    live.reset(live.passage_id)
            elif command.get("action") in ("practice", "practice-auto"):
                source = command.get("source", "known")
                take = None
                if source == "saved" and self.lab:
                    take = (self.lab.audio_path(command.get("key")),
                            self.lab.revision(command.get("key"), command.get("take_revision")))
                elif source == "first":
                    take = (RECORDING, RECORDING.with_suffix(".marks.json"))
                elif source != "known":
                    raise ValueError("Select a practice recording.")
                alignment = command.get("engine")
                if alignment not in ("paced","alternating","sensitive","whisper-base","whisper-small",
                                     "whisper",*EVENT_MODES):
                    alignment = "alignment"
                engine = self.live_engine("recording" if source == "known" else alignment)
                self.suggest.start(None, command.get("revision"), engine, practice=True, take=take,
                                   auto=command["action"] == "practice-auto")
                if source != "known":
                    self.suggest.profile = alignment
            elif command.get("action") in ("start", "auto", "test-input"):
                if live.active or command.get("instance",live.instance) != live.instance:
                    raise ValueError("The session changed. Check the active controls.")
                engine = command.get("engine")
                if engine is not None and (not isinstance(engine, str) or engine not in self.engines):
                    raise ValueError("Choose a local recognizer.")
                self.suggest.start(device, command.get("revision"), self.live_engine(engine),
                                   auto=command["action"] == "auto", test_input=command["action"] == "test-input")
                live.profile = engine
                live.setup = dict(id=live.revision, name=command.get("input_name"),
                                  host=command.get("input_host"), device=device)
            elif command.get("action") == "stop":
                self.suggest.stop()
            else:
                raise ValueError("Unknown Suggest command.")
            return self.snapshot(operator=True)


class PaathServer(ThreadingHTTPServer):
    request_queue_size = 32
    pairing = None

    def server_bind(self):
        if sys.platform == "win32":
            # Reserve the port for one writer on Windows.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.allow_reuse_address = False
        super().server_bind()


class PaathHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Regular polling would otherwise flood the launch window.
        pass

    def reply(self, status, body, content_type, cache="no-store", headers=()):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def json_reply(self, value, status=200, headers=()):
        self.reply(status, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", headers=headers)

    def check_host(self):
        address, port = self.server.server_address
        permitted = {f"{address}:{port}"}
        if self.server.pairing is None:
            permitted.add(f"localhost:{port}")
        values = self.headers.get_all("Host", [])
        if len(values) == 1 and values[0].lower() in permitted:
            return True
        self.json_reply({"error": "Open the address shown by Paath."}, 403)
        return False

    def phone_authenticated(self):
        return self.server.pairing.accepts(self.headers.get("Cookie", ""))

    def serve_file(self, filename, content_type):
        self.reply(200, (ROOT / "web" / filename).read_bytes(), content_type)

    def render_phone_login(self, message="", status=200):
        page = (ROOT / "web" / "phone-login.html").read_text(encoding="utf-8")
        notice = f'<p class="error" role="alert">{escape(message)}</p>' if message else ""
        page = page.replace("{{PAIRING_KEY}}", self.server.pairing.form_key).replace("{{PAIRING_ERROR}}", notice)
        self.reply(status, page.encode("utf-8"), "text/html; charset=utf-8")

    def phone_get(self, url):
        """Handle phone-only pages and reject everything outside the phone routes."""
        path = url.path
        if path == "/":
            self.reply(303, b"", "text/plain", headers=(("Location", "/phone"),))
            return True
        if path == "/phone":
            if self.phone_authenticated():
                page = (ROOT / "web" / "operator.html").read_bytes()
                key = self.server.pairing.control_key
                tag = f'<meta name="paath-control-key" content="{key}">'.encode("ascii")
                self.reply(200, page.replace(b"<!-- phone-control-key -->", tag), "text/html; charset=utf-8")
            else:
                message = ""
                if parse_qs(url.query).get("paired") == ["1"]:
                    message = "The browser didn’t keep the Paath session. Open the link in Safari or Chrome and allow site cookies."
                self.render_phone_login(message)
            return True
        if path in PHONE_STATIC:
            return False
        if path not in PHONE_READ and not BOOK_PAGE.fullmatch(path):
            self.json_reply({"error": "Page not found."}, 404)
            return True
        if not self.phone_authenticated():
            self.json_reply({"error": "Enter the session PIN from the laptop."}, 401)
            return True
        return False

    def do_GET(self):
        if not self.check_host():
            return
        url = urlsplit(self.path)
        if self.server.pairing and self.phone_get(url):
            return
        recital = self.server.recital
        if url.path in STATIC:
            self.serve_file(*STATIC[url.path])
        elif url.path == "/api/health":
            self.json_reply({"app": self.server.app_id})
        elif url.path in ("/api/listen", "/listen.wav"):
            try:
                if url.path == "/listen.wav":
                    self.reply(200, RECORDING.read_bytes(), "audio/wav",
                               headers=(("Cross-Origin-Resource-Policy", "same-origin"),))
                else:
                    self.json_reply(score_for_player(recital.suggest.matcher))
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                self.json_reply({"error": "Check first-doha.wav and its matching cue file in rehearsal/reader-a. Live controls are still available."}, 404)
        elif url.path == "/api/replay/passages":
            self.json_reply([{**step, "audio_supported": step["form"] in SYNC_FORMS}
                             for step in recital.suggest.matcher.steps.values()])
        elif url.path == "/api/rehearsals":
            self.json_reply({"enabled": bool(recital.lab), "models": recital.suggest.models,
                             "takes": recital.lab.library() if recital.lab else [],
                             "first_doha": RECORDING.is_file() and RECORDING.with_suffix(".marks.json").is_file()})
        elif recital.lab and url.path == "/api/rehearsals/job":
            self.json_reply(recital.lab.status())
        elif recital.lab and url.path == "/api/rehearsals/results":
            try:
                self.json_reply(recital.lab.comparison())
            except (OSError, ValueError, TypeError, KeyError):
                self.json_reply({"error": "A saved score could not be read. Check the rehearsal folder."}, 400)
        elif recital.lab and url.path == "/api/rehearsals/audio":
            try:
                key = parse_qs(url.query).get("key", [""])[0]
                self.reply(200, recital.lab.audio_path(key).read_bytes(), "audio/wav",
                           headers=(("Cross-Origin-Resource-Policy", "same-origin"),))
            except (ValueError, OSError):
                self.json_reply({"error": "The selected rehearsal is unavailable."}, 404)
        elif url.path == "/api/suggest/inputs":
            try:
                self.json_reply(input_devices())
            except AudioError as error:
                self.json_reply({"error": str(error)}, 503)
        elif url.path == "/api/phone":
            self.json_reply(self.server.phone_access.status())
        elif url.path == "/api/phone/qr":
            status = self.server.phone_access.status()
            if status["enabled"]:
                self.reply(200, make_qr_svg(status["url"]), "image/svg+xml")
            else:
                self.json_reply({"error": "Enable phone access on the laptop first."}, 404)
        elif url.path in ("/api/state", "/api/tv"):
            self.json_reply(self.phone_view(recital.read(tv=url.path == "/api/tv",
                                         after=parse_qs(url.query).get("after", [None])[0],
                                         operator=url.path == "/api/state" and (not self.server.pairing or
                                             parse_qs(url.query).get("live")==["1"]))))
        elif url.path == "/api/pages":
            self.json_reply(recital.pages)
        elif url.path == "/api/quick-jump":
            self.json_reply(recital.quick_jumps)
        elif BOOK_PAGE.fullmatch(url.path):
            try:
                tile = self.server.ink.read(url.path[len("/book/"):])
            except KeyError:
                self.json_reply({"error": "Printed page asset not found."}, 404)
            else:
                self.reply(200, tile, "image/png", "private, max-age=3600")
        elif url.path == "/api/passages":
            params = parse_qs(url.query)
            try:
                page = int(params.get("page", [""])[0])
                if page not in recital.pages:
                    raise ValueError
            except ValueError:
                self.json_reply({"error": "Select a printed page in the loaded range."}, 400)
            else:
                self.json_reply(recital.page_entries(page))
        elif url.path == "/favicon.ico":
            self.reply(204, b"", "image/x-icon")
        else:
            self.json_reply({"error": "Page not found."}, 404)

    def rehearsal_post(self, lab):
        if self.headers.get("Origin") != f"http://{self.headers['Host'].lower()}":
            self.json_reply({"error": "Open the local rehearsal page on the laptop."}, 403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            content = self.headers.get_content_type()
            if self.path == "/api/rehearsals/audio":
                if content != "audio/wav" or not 0 < size <= MAX_CLIP:
                    raise ValueError("Choose a shorter PCM recording (maximum 64 MiB).")
                self.json_reply(lab.add(self.rfile.read(size)))
                return
            if content != "application/json" or not 0 < size <= 131072:
                raise ValueError("Expected a rehearsal command.")
            cmd = json.loads(self.rfile.read(size))
            if not isinstance(cmd, dict):
                raise ValueError("Invalid rehearsal command.")
            action = cmd.get("action")
            if action == "save":
                result = lab.save(cmd)
            elif action == "open":
                result = lab.details(cmd.get("key"), cmd.get("revision"))
            elif action in ("draft", "score"):
                with self.server.recital.lock:
                    if self.server.recital.suggest.active:
                        raise ValueError("Switch live controls to Manual before running a recording test.")
                    result = lab.begin(cmd)
            elif action == "cancel":
                result = lab.stop(cmd.get("id"))
            else:
                raise ValueError("Unknown rehearsal action.")
            self.json_reply(result)
        except (TypeError, KeyError, ValueError) as error:
            self.json_reply({"error": str(error)}, 400)
        except OSError:
            self.json_reply({"error": "Could not access the local rehearsal folder. Check the saved WAV and marks."}, 500)

    def phone_view(self, result):
        if self.server.pairing and isinstance(result,dict) and "suggest" in result:
            result["suggest"].update(practice_enabled=False,practice_reader=None,practice_s=None)
        return result

    def do_POST(self):
        if not self.check_host():
            return
        pairing = self.server.pairing
        if not pairing and self.server.recital.lab and self.path in ("/api/rehearsals", "/api/rehearsals/audio"):
            self.rehearsal_post(self.server.recital.lab)
            return
        if pairing and self.path == "/api/pair":
            self.pair_phone(pairing)
            return
        allowed = {"/api/state","/api/suggest"} if pairing else {"/api/state", "/api/phone", "/api/suggest"}
        if self.path not in allowed:
            # Windows can abort the socket before a 404 arrives if a small
            # separately sent POST body is still queued when we close it.
            self.close_connection = True
            try:
                size = int(self.headers.get("Content-Length","0"))
                if 0 < size <= 4096 and not self.headers.get("Transfer-Encoding"):
                    self.connection.settimeout(.5)
                    self.rfile.read(size)
            except (ValueError,OSError):
                pass
            self.json_reply({"error": "Page not found."}, 404)
            return
        origin = self.headers.get("Origin")
        expected_origin = f"http://{self.headers['Host'].lower()}"
        valid_origins = (None, "null", expected_origin) if pairing else (None, expected_origin)
        if origin not in valid_origins or (not pairing and self.path in ("/api/phone", "/api/suggest") and origin is None):
            self.json_reply({"error": "Use the pairing address shown by Paath."}, 403)
            return
        if pairing and not self.phone_authenticated():
            self.json_reply({"error": "Enter the session PIN from the laptop."}, 401)
            return
        if pairing and not pairing.check_key(self.headers.get("X-Paath-Control-Key"), pairing.control_key):
            self.json_reply({"error": "Reload the Paath phone controls and try again."}, 403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 4096:
                raise ValueError("Expected a recital command.")
            command = json.loads(self.rfile.read(size))
            if not isinstance(command, dict):
                raise ValueError("Expected a recital command.")
            if self.path == "/api/phone":
                if command.get("action") == "start":
                    self.server.phone_access.start(command.get("address"))
                elif command.get("action") == "stop":
                    self.server.phone_access.stop()
                else:
                    raise ValueError("Unknown phone access command.")
                self.json_reply(self.server.phone_access.status())
            elif self.path == "/api/suggest":
                self.json_reply(self.phone_view(self.server.recital.update_suggest(command,phone=bool(pairing))))
            else:
                self.json_reply(self.server.recital.update(command, operator=not pairing))
        except PhoneError as error:
            self.json_reply({"error": str(error)}, error.status)
        except AudioError as error:
            self.json_reply({"error": str(error)}, 503)
        except (TypeError, ValueError) as error:
            self.json_reply({"error": str(error)}, 400)
        except OSError as error:
            print(f"Could not save position: {error}", file=sys.stderr)
            self.json_reply({"error": "Position could not be saved. The passage stayed in place."}, 500)

    def pair_phone(self, pairing):
        """Use a browser form and a secret from its page in place of relying on Origin."""
        expected_origin = f"http://{self.headers['Host'].lower()}"
        if self.headers.get("Origin") not in (None, "null", expected_origin):
            self.render_phone_login("Open the pairing address shown by Paath.", 403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/x-www-form-urlencoded" or not 0 < size <= 4096:
                raise ValueError
            fields = parse_qs(self.rfile.read(size).decode("utf-8"), max_num_fields=4)
            key, pin = fields.get("key", [""])[0], fields.get("pin", [""])[0]
            if not pairing.check_key(key, pairing.form_key):
                raise PhoneError("This pairing page is out of date. Scan the QR code again.", 403)
            cookie = pairing.unlock(pin, self.client_address[0])
        except PhoneError as error:
            self.render_phone_login(str(error), error.status)
        except (UnicodeError, ValueError):
            self.render_phone_login("Open the latest phone link and enter the PIN again.", 400)
        else:
            self.reply(303, b"", "text/plain", headers=(
                ("Set-Cookie", cookie), ("Location", "/phone?paired=1"),
            ))


def open_operator(url):
    try:
        if sys.platform == "win32":
            os.startfile(url)
            return
        if webbrowser.open(url):
            return
    except OSError:
        pass
    print(f"Open the operator page in your browser at {url}.", flush=True)


def running_copy(port, app_id):
    """Check only the local listener. Never follow a redirect or use a proxy."""
    connection = HTTPConnection(HOST, port, timeout=2)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        return response.status == 200 and json.loads(response.read(1024)) == {"app": app_id}
    except (OSError, HTTPException, ValueError):
        return False
    finally:
        connection.close()


def local_server(ports, app_id):
    """Prefer an existing copy, even if its original preferred port is free again."""
    reserved = None
    try:
        for port in ports:
            try:
                candidate = PaathServer((HOST, port), PaathHandler)
            except OSError as error:
                if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) not in (10048, 10013):
                    raise
                if running_copy(port, app_id):
                    return None, port
                continue
            # Hold the first free port while checking for an already running
            # fallback. Never run two operators against one rehearsal save.
            if reserved is None:
                reserved = candidate
            else:
                candidate.server_close()
        if reserved is None:
            raise OSError("Local ports " + ", ".join(map(str, ports)) + " are in use by other sessions.")
        selected, reserved = reserved, None
        return selected, selected.server_port
    finally:
        if reserved is not None:
            reserved.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, help="require a specific local port")
    parser.add_argument("--phone-port", type=int)
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--whisper-port", type=int, default=WHISPER_PORT)
    parser.add_argument("--marker", action="store_true", help="open the replay marker instead of the operator")
    parser.add_argument("--listen", action="store_true", help="open the first-doha rehearsal player")
    parser.add_argument("--open", dest="open_browser", action="store_true")
    parser.add_argument("--no-browser", dest="open_browser", action="store_false")
    parser.set_defaults(open_browser=False)
    args = parser.parse_args()
    if any(port is not None and not 1 <= port <= 65535 for port in (args.port, args.whisper_port, args.phone_port)):
        parser.error("Ports must be between 1 and 65535.")
    ports = (args.port,) if args.port is not None else REHEARSAL_PORTS if args.listen else OPERATOR_PORTS
    if args.listen and args.state_file is None:
        args.state_file = ROOT / f"position-{APP_VERSION}-rehearsal.json"
    identity = (ROOT, APP_VERSION, (args.state_file or DEFAULT_STATE).resolve(), args.whisper_port, args.listen)
    app_id = hashlib.sha256(os.fsencode(str(identity))).hexdigest()
    try:
        server, port = local_server(ports, app_id)
    except OSError as error:
        print(f"Could not start Paath. {error}", file=sys.stderr)
        return 1
    url = f"http://{HOST}:{port}/"
    open_url = url + ("replay" if args.marker else "listen" if args.listen else "")
    if server is None:
        print(f"Paath is already running at {url}", flush=True)
        if args.open_browser:
            open_operator(open_url)
        return 0

    with server, ZipFile(INK_PATH) as ink:
        server.ink = ink
        server.app_id = app_id
        server.recital = Recital(args.state_file, args.whisper_port, rehearsal=args.listen)
        if args.listen:
            default_phone = port + 2 if port in REHEARSAL_PORTS else 8788
        else:
            default_phone = port + 1 if port in OPERATOR_PORTS else PHONE_PORT
        phone_port = args.phone_port or default_phone
        server.phone_access = PhoneAccess(server, phone_port)
        if port != ports[0]:
            print(f"Port {ports[0]} is occupied. Paath is opening on port {port}.", flush=True)
        print(f"Paath {server.recital.version} operator: {url}", flush=True)
        print(f"TV display:     {url}tv", flush=True)
        print(f"Replay marker:  {url}replay", flush=True)
        print(f"First doha:     {url}listen", flush=True)
        print("Leave this window open during the Paath. Press Ctrl+C to stop.", flush=True)
        if disable_quick_edit():
            print("Clicking in this window no longer pauses Paath.", flush=True)
        if keep_awake():
            print("This PC will stay awake with the screen on while Paath runs.", flush=True)
        if args.open_browser:
            open_operator(open_url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nPaath stopped. The last position is saved.")
        finally:
            allow_sleep()
            server.phone_access.stop()
            if server.recital.lab:
                server.recital.lab.cancel.set()
            with server.recital.lock:
                server.recital.suggest.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
