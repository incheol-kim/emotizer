"""The server of the page.

It listens on 127.0.0.1 only and keeps nothing between requests: the page holds the MIDI file's
bytes and the state and sends them with every request. A request that comes from another site
(another Host, another Origin) is refused, since the server can write files.

    GET  /api/status          the version, the file the program was started with
    POST /api/open            {path} or {name, midi}          -> the document and its first state
    POST /api/render          {midi, state}                   -> the lanes after a render, and which engine drew them
    POST /api/cc              {midi, state, cc}               -> the state for other controller numbers
    POST /api/save            {midi, state, folder, name, incremental, source} -> the file written
    GET  /api/soundfont       the SoundFont the page can play the piece with (string/soundfonts/)
    GET  /<file>              the page (string/web/)

`midi` is the file's bytes in base64.

What the owner makes with the program is kept on disk (userdata.home()), and these work on it:

    POST /api/libraries       {}                              -> the libraries in use and those put aside
    POST /api/library/add     {name} or {restore: name}       -> the same, after one was added or brought back
    POST /api/library/remove  {name, keep}                    -> the same, after one was put aside (keep) or deleted
    POST /api/library/probe   {name, family, cc}              -> the probe written into the library's folder
    POST /api/library/measure {name}                          -> what the recordings in its folder say
    POST /api/folder          {library: name} or {material: true} -> shows that folder in the file manager
    POST /api/personal        {}                              -> the style of one's own: what was learned, the training
    POST /api/personal/learn  {cc}                            -> the same, after the material was read
    POST /api/personal/train  {cc}                            -> the same, after a training was started
"""

import atexit
import base64
import binascii
import functools
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from . import __version__, libraries, measure, messages, personal
from .libraries import LibraryError
from .midi_io import UnsupportedMidi, doc_to_json, parse_midi, write_midi
from .naming import BadSaveName, default_name, resolve
from .personal import PersonalError
from .project import (GENERIC, STRENGTHS, apply_render, checked_cc, default_state, groups, lanes_to_json, retarget, state_from_json,
                      state_to_json)
from .render import model, render
from .userdata import home

WEB = Path(__file__).resolve().parents[2] / "web"
# The SoundFont the page can play a piece with instead of its own synthesizer (MIT; its licence is beside it).
SOUNDFONT = Path(__file__).resolve().parents[2] / "soundfonts" / "MuseScore_General.sf3"
DEFAULT_PORT = 5858
_LARGEST_REQUEST = 64 * 1024 * 1024
_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8",
          ".woff2": "font/woff2"}


# What a file of the page is called: letters, digits, dots, dashes and underscores, in folders by "/".
_PAGE_NAME = re.compile(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*")


def page_file(name: str) -> Path | None:
    """The file of the page with that name, or None. A name that is not plainly one of the page's
    (a backslash, a colon, "..", a leading slash) is refused before the disk is asked anything:
    on Windows "\\\\host\\share" would have the server open a network path, and with it offer the
    user's credentials to that host."""
    if not _PAGE_NAME.fullmatch(name) or any(part in (".", "..") for part in name.split("/")):
        return None
    file = WEB / name
    return file if file.is_file() else None


class _Bad(ValueError):
    """A request that cannot be done; the message is for the person at the page, in the page's language."""


# The language of the page whose request is being answered (each request has a thread of its own):
# the page says it with every request (X-Language); Korean when nothing is said.
_request = threading.local()


def _t(key: str, **values) -> str:
    """A sentence for the person at the page (messages.py), in the page's language."""
    return messages.say(key, getattr(_request, "language", "ko"), **values)




def _name_said(error: BadSaveName) -> str:
    if error.kind == "characters":
        return _t("save.characters", characters=" ".join(error.characters))
    return _t({"empty": "save.empty", "extension": "save.extension", "source": "save.source"}[error.kind])


def _midi(body: dict) -> bytes:
    try:
        return base64.b64decode(body["midi"], validate=True)
    except (binascii.Error, TypeError, ValueError) as error:
        raise _Bad(_t("midi.broken")) from error


def _document(data: bytes, name: str = "the file"):
    try:
        return parse_midi(data)
    except UnsupportedMidi as error:
        raise _Bad(_t("midi.unsupported", name=name, why=error)) from error


def _open(body: dict) -> dict:
    if "path" in body:
        path = Path(body["path"])
        try:
            data = path.read_bytes()
        except OSError as error:
            raise _Bad(_t("midi.unreadable", name=path.name, why=error.strerror or error)) from error
        name, folder, source = path.name, str(path.resolve().parent), str(path.resolve())
    else:
        name, data, folder, source = str(body["name"]), _midi(body), None, None
    doc = _document(data, name)
    if not doc.tracks:
        raise _Bad(_t("midi.no.notes", name=name))
    return {"name": name, "folder": folder, "source": source, "midi": base64.b64encode(data).decode(),
            "doc": doc_to_json(doc), "state": state_to_json(default_state(doc)), "saveName": default_name(name)}


def _render(body: dict) -> dict:
    doc, state = _document(_midi(body)), state_from_json(body["state"])
    dynamics, vibrato = groups(state)
    # The owner's style when it is asked for (and was learned), and how each library that a
    # computed track names answers: both are read from the disk for this render.
    style = personal.style_for(home(), state.personal)
    named = {state.tracks[id].library for id in {*dynamics, *vibrato}} - {GENERIC}
    responses = {name: found for name in named if (found := libraries.response(home(), name)) is not None}
    report: dict = {}
    lanes = apply_render(state, render(doc, state, report, style=style, responses=responses))
    return {"lanes": lanes_to_json(lanes), "nothing": not dynamics and not vibrato,
            "engine": "model" if model.available() else "stand-in", "roles": report.get("roles", {}),
            # which style drew: "off" also when one was asked for that was never learned;
            # "rule" when the model of one's own was asked for and is not there
            "personal": ("off" if state.personal == "off" or not personal.has_style(home())
                         else "neural" if report.get("model") == "personal" else "rule"),
            "unmeasured": report.get("unmeasured", [])}


def _cc(body: dict) -> dict:
    doc, state = _document(_midi(body)), state_from_json(body["state"])
    try:
        return {"state": state_to_json(retarget(doc, state, body["cc"]))}
    except ValueError as error:
        raise _Bad(_t("cc.bad")) from error


def _save(body: dict) -> dict:
    data, state = _midi(body), state_from_json(body["state"])
    folder = Path(str(body["folder"]).strip())
    if not str(body["folder"]).strip() or not folder.is_absolute():
        raise _Bad(_t("save.folder.whole"))
    if not folder.is_dir():
        raise _Bad(_t("save.folder.none", folder=body["folder"]))
    source = Path(body["source"]) if body.get("source") else None
    name = resolve(folder, str(body["name"]), bool(body["incremental"]), source)
    target = folder / name.final
    # A file that was dropped onto the page has no path to compare: its bytes say whether the
    # target is the source itself.
    if target.is_dir():
        raise _Bad(_t("save.is.folder", target=target))
    if source is None and target.is_file() and target.read_bytes() == data:
        raise _Bad(_t("save.source"))
    written = write_midi(data, state)
    # Written beside the target and put in its place whole, so that a save that fails half-way
    # leaves the file that was there.
    part = target.with_name(target.name + ".part")
    try:
        part.write_bytes(written)
        os.replace(part, target)
    except OSError as error:
        part.unlink(missing_ok=True)
        raise _Bad(_t("save.failed", target=target, why=error.strerror or error)) from error
    return {"path": str(target), "name": name.final, "next": name.next}


# --- the libraries -----------------------------------------------------------------------------------

def _library_said(error: LibraryError) -> str:
    if error.kind == "not_measured":
        why = "; ".join(f"{_t('family.' + family)}: {_measure_said(kind)}" for family, kind in error.detail.items())
        return _t("library.not_measured", why=why)
    key = f"library.{error.kind}"
    return _t(key, name=error.name) if key in messages.TEXT else str(error)


def _measure_said(kind: str) -> str:
    """Why a recording could not be measured."""
    key = f"measure.{kind}"
    return _t(key) if key in messages.TEXT else kind


# What is on the disk is worked on by one request at a time: the server answers several at once,
# and a library put aside or deleted while its recordings are measured must wait for that.
_DISK = threading.Lock()


def _one_at_a_time(handler):
    @functools.wraps(handler)
    def waited(body: dict) -> dict:
        with _DISK:
            return handler(body)
    return waited


@_one_at_a_time
def _libraries(body: dict) -> dict:
    return libraries.listing(home())


@_one_at_a_time
def _library_add(body: dict) -> dict:
    if "restore" in body:
        libraries.restore(home(), body["restore"])
    else:
        libraries.add(home(), body["name"])
    return libraries.listing(home())


@_one_at_a_time
def _library_remove(body: dict) -> dict:
    if not isinstance(body["keep"], bool):
        raise _Bad(_t("request.keep"))
    libraries.remove(home(), body["name"], keep_data=body["keep"])
    return libraries.listing(home())


@_one_at_a_time
def _library_probe(body: dict) -> dict:
    try:
        cc = checked_cc(body["cc"])
    except ValueError as error:
        raise _Bad(_t("cc.bad")) from error
    path = libraries.write_probe(home(), body["name"], body["family"], cc)
    return {"path": str(path), "folder": str(path.parent), "name": path.name,
            "seconds": round(measure.plan(body["family"])[-1].end + measure.GAP)}


@_one_at_a_time
def _library_measure(body: dict) -> dict:
    said = libraries.measure_recordings(home(), body["name"])
    said["problems"] = {family: _measure_said(kind) for family, kind in said["problems"].items()}
    return {**said, **libraries.listing(home())}


def _show(folder: Path) -> None:
    """Shows a folder in the computer's file manager."""
    if sys.platform == "win32":
        os.startfile(folder)  # noqa: S606 (a folder of the program's own, never a name from the page)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])


def _folder(body: dict) -> dict:
    """Only the program's own folders are shown: a library's (by its name) or the material's."""
    folder = personal.material_folder(home()) if body.get("material") is True else libraries.folder_of(home(), body["library"])
    try:
        _show(folder)
    except OSError as error:
        raise _Bad(_t("folder.failed", folder=folder, why=error.strerror or error)) from error
    return {"folder": str(folder)}


# --- a style of one's own ------------------------------------------------------------------------------

class _Training:
    """The training of a model of one's own: a process of its own (research/train_personal.py),
    one at a time, whose lines are read as they come."""

    def __init__(self):
        self._lock = threading.Lock()
        self._process = None
        self._said = {"running": False, "progress": None, "result": None, "code": None, "log": []}
        atexit.register(self.stop)  # a training does not go on when the program has ended

    def stop(self) -> None:
        """Ends a training that is running, with whatever it started (uv starts Python as a
        process of its own, which ending uv alone would leave running)."""
        with self._lock:
            process = self._process
        if process is None or process.poll() is not None:
            return
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
            else:
                os.killpg(process.pid, 15)
        except OSError:
            process.kill()

    def start(self, command: list[str], cwd: Path) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                raise _Bad(_t("train.running"))
            env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}  # the training has its own environment
            env["PYTHONIOENCODING"] = "utf-8"
            try:
                self._process = subprocess.Popen(
                    command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", start_new_session=sys.platform != "win32",
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
            except OSError as error:
                raise _Bad(_t("train.cannot.start", why=error.strerror or error)) from error
            self._said = {"running": True, "progress": None, "result": None, "code": None, "log": []}
            threading.Thread(target=self._read, args=(self._process, self._said), daemon=True).start()

    def _read(self, process, said: dict) -> None:
        for line in process.stdout:
            line = line.rstrip()
            with self._lock:
                if line.startswith("PROGRESS "):
                    numbers = line.split()[1:]
                    if len(numbers) == 4 and all(number.isdecimal() for number in numbers):
                        said["progress"] = dict(zip(("member", "members", "epoch", "epochs"), map(int, numbers)))
                elif line.startswith("RESULT "):
                    try:
                        said["result"] = json.loads(line[len("RESULT "):])
                    except ValueError:
                        pass
                elif line:
                    said["log"] = [*said["log"], line][-12:]
        code = process.wait()
        model.forget()  # a model that was just made is read at the next render
        with self._lock:
            said.update(running=False, code=code)

    def state(self) -> dict:
        with self._lock:
            said = dict(self._said)
        # What the training said of itself counts, not how its process ended: a model that was
        # written is there even when the process fell over while it was being taken down.
        said["made"] = not said["running"] and (said["result"] or {}).get("why") == "made"
        said["message"] = _training_said(said)
        return said


def _training_said(said: dict) -> str | None:
    """What a training that has ended came to, for the page."""
    if said["running"] or said["code"] is None:
        return None
    result = said["result"] or {}
    errors = (_t("train.errors", general=f"{result['general']['error']:.3f}", personal=f"{result['personal']['error']:.3f}")
              if "general" in result and "personal" in result else "")
    if result.get("why") == "made":
        return _t("train.made", errors=errors)
    if result.get("why") == "not_better":
        return _t("train.not_better", errors=errors)
    key = f"train.{result.get('why')}"
    why = _t(key) if key in messages.TEXT and result.get("why") else " / ".join(said["log"][-3:]) or _t("train.code", code=said["code"])
    return _t("train.failed", why=why)


_TRAINING = _Training()


def _personal(body: dict) -> dict:
    return {**personal.status(home()), "training": _TRAINING.state()}


def _cc_of(body: dict) -> dict:
    try:
        return checked_cc(body["cc"])
    except ValueError as error:
        raise _Bad(_t("cc.bad")) from error


def _personal_learn(body: dict) -> dict:
    try:
        personal.learn(home(), _cc_of(body))
    except PersonalError as error:
        raise _Bad(_t("learn.nothing", folder=personal.material_folder(home()))) from error
    return _personal(body)


def _personal_train(body: dict) -> dict:
    cc = _cc_of(body)
    status = personal.status(home())
    if not status["neural"]["enough"]:
        raise _Bad(_t("train.not.enough"))
    if not status["neural"]["can_train"]:
        raise _Bad(_t("train.no.files"))
    command = personal.train_command(home(), cc)
    if command is None:
        raise _Bad(_t("train.no.uv"))
    _TRAINING.start(command, personal.RESEARCH)
    return _personal(body)


_POST = {"/api/open": _open, "/api/render": _render, "/api/cc": _cc, "/api/save": _save,
         "/api/libraries": _libraries, "/api/library/add": _library_add, "/api/library/remove": _library_remove,
         "/api/library/probe": _library_probe, "/api/library/measure": _library_measure, "/api/folder": _folder,
         "/api/personal": _personal, "/api/personal/learn": _personal_learn, "/api/personal/train": _personal_train}


class _Handler(BaseHTTPRequestHandler):
    server_version = f"string-emotizer/{__version__}"

    def log_message(self, format, *args):  # the terminal is for what the program says, not for every request
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, value) -> None:
        try:  # what is sent is JSON: a number that is none (NaN) would leave the page unable to read the answer
            body = json.dumps(value, allow_nan=False)
        except ValueError:
            status, body = 500, json.dumps({"error": _t("server.not.json")})
        self._send(status, body.encode(), "application/json")

    def _from_here(self) -> bool:
        """Whether the request comes from the page this server serves, not from another site."""
        port = self.server.server_address[1]
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return False
        # A browser says where a request comes from: one from a page of another site is refused,
        # also a GET (an image address on some site must not make this server do anything).
        return self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")

    def _language(self) -> None:
        """Notes the language of the page that asks (for what is said to it in this request)."""
        said = self.headers.get("X-Language", "")
        _request.language = said if said in messages.LANGUAGES else "ko"

    def do_GET(self):
        self._language()
        if not self._from_here():
            return self._json(403, {"error": "this server answers its own page only"})
        path = unquote(self.path.split("?", 1)[0].split("#", 1)[0])
        if path == "/api/status":
            opened = self.server.opened
            return self._json(200, {
                "version": __version__,
                "strengths": STRENGTHS,  # the names under the page's two sliders, and where each stands
                "opened": {"name": opened.name, "folder": str(opened.resolve().parent)} if opened else None,
                "path": str(opened.resolve()) if opened else None,
                "downloads": str(Path.home() / "Downloads") if (Path.home() / "Downloads").is_dir() else str(Path.home()),
                "home": str(home()),
            })
        if path == "/api/soundfont":
            if not SOUNDFONT.is_file():
                return self._json(404, {"error": "the SoundFont is not there"})
            return self._send(200, SOUNDFONT.read_bytes(), "application/octet-stream")
        file = page_file(path[1:] or "index.html") if path.startswith("/") else None
        if file is None:
            return self._json(404, {"error": "there is no such file"})
        self._send(200, file.read_bytes(), _TYPES.get(file.suffix, "application/octet-stream"))

    def do_POST(self):
        self._language()
        if not self._from_here():
            return self._json(403, {"error": "this server answers its own page only"})
        handler = _POST.get(self.path.split("?", 1)[0])
        if handler is None:
            return self._json(404, {"error": "there is no such request"})
        try:
            # Only JSON is taken: a page of another site cannot send that without asking first.
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                raise _Bad(_t("request.not.json"))
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal():
                raise _Bad(_t("request.no.length"))
            length = int(length)
            if length > _LARGEST_REQUEST:
                raise _Bad(_t("request.too.large"))
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise _Bad(_t("request.bad"))
            self._json(200, handler(body))
        except BadSaveName as error:
            self._json(400, {"error": _name_said(error)})
        except LibraryError as error:
            self._json(400, {"error": _library_said(error)})
        except _Bad as error:
            self._json(400, {"error": str(error)})
        except (ValueError, KeyError, TypeError) as error:  # JSON that is none, a field that is missing, a state that is none
            self._json(400, {"error": _t("request.bad.why", why=f"{type(error).__name__}: {error}")})
        except Exception as error:  # whatever nobody foresaw is answered too, so that the page can say it
            self._json(500, {"error": _t("server.error", why=f"{type(error).__name__}: {error}")})


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # A port that is taken is refused. (With the usual setting a second server on Windows would
    # take the same port and the two would answer by turns.)
    allow_reuse_address = False


def make_server(port: int = DEFAULT_PORT, opened: Path | None = None) -> ThreadingHTTPServer:
    """The server, not yet serving. `opened` is the file the page opens by itself when it loads."""
    server = _Server(("127.0.0.1", port), _Handler)
    server.opened = opened
    return server
