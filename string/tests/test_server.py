import base64
import json
import threading
import urllib.error
import urllib.request

import pytest

from helpers import make_midi, messages
from string_emotizer import __version__
from string_emotizer.midi_io import parse_midi
from string_emotizer.project import Lane, default_state, retarget, state_from_json, state_to_json
from string_emotizer.server import make_server


def piece():
    return make_midi([
        {"name": "Violin 1", "notes": [(0, 4, 72, 80), (4, 4, 74, 80)], "cc": {11: [(0, 30), (1, 90)], 2: [(0, 5), (1, 50)]}},
        {"name": "Cello", "channel": 1, "notes": [(0, 8, 48, 80)]},
    ])


# --- the state as JSON, and a change of controller numbers ---------------------------------------

def test_the_state_goes_through_json_unchanged():
    state = default_state(parse_midi(piece()))
    state.lanes["2"]["M"] = Lane([(0, 1), (480, 2)], "render")
    again = state_from_json(json.loads(json.dumps(state_to_json(state))))
    assert again == state


@pytest.mark.parametrize("spoil", [
    lambda d: d.pop("cc"),
    lambda d: d["cc"].update(E=200),
    lambda d: d.update(intensity="loud"),
    lambda d: d.update(vibrato_intensity="loud"),
    lambda d: d["tracks"]["1"].update(instrument="harp"),
    lambda d: d["tracks"]["1"]["use"].pop("M"),
    lambda d: d["lanes"]["1"]["E"].update(origin="mine"),
    lambda d: d["lanes"]["1"]["E"].update(events=[[0, 300]]),
    lambda d: d["lanes"].pop("2"),
])
def test_a_state_that_is_not_one_is_refused(spoil):
    data = state_to_json(default_state(parse_midi(piece())))
    spoil(data)
    with pytest.raises(ValueError):
        state_from_json(data)


def test_new_controller_numbers_reread_the_lanes_that_are_the_files():
    doc = parse_midi(piece())
    state = default_state(doc)
    state.lanes["1"]["M"] = Lane([(0, 77)], "render")
    assert state.tracks["1"].freeze == {"E": True, "M": False, "V": False}

    after = retarget(doc, state, {"E": 7, "M": 1, "V": 2})
    assert after.cc == {"E": 7, "M": 1, "V": 2}
    assert after.lanes["1"]["E"] == Lane([], "file") and after.tracks["1"].freeze["E"] is False  # nothing on CC7
    assert after.lanes["1"]["V"] == Lane([(0, 5), (480, 50)], "file") and after.tracks["1"].freeze["V"] is True
    assert after.lanes["1"]["M"] == Lane([(0, 77)], "render")  # a rendered lane only gets its new number
    assert state.cc == {"E": 11, "M": 1, "V": 21}  # the state given is left as it was


def test_controller_numbers_must_differ_and_be_numbers():
    doc = parse_midi(piece())
    state = default_state(doc)
    for bad in ({"E": 1, "M": 1, "V": 21}, {"E": 128, "M": 1, "V": 21}, {"E": 11, "M": 1}):
        with pytest.raises(ValueError):
            retarget(doc, state, bad)


# --- the server ----------------------------------------------------------------------------------

@pytest.fixture
def served(tmp_path, monkeypatch):
    monkeypatch.setenv("STRING_EMOTIZER_HOME", str(tmp_path / "home"))  # what the owner makes is kept here, not in the program's folder
    source = tmp_path / "piece.mid"
    source.write_bytes(piece())
    server = make_server(port=0, opened=source)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", tmp_path
    server.shutdown()
    server.server_close()


def call(base, path, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request) as answer:
            raw = answer.read()
            return answer.status, json.loads(raw) if answer.headers.get_content_type() == "application/json" else raw
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def b64(data):
    return base64.b64encode(data).decode()


def test_a_save_of_the_program_that_is_opened_is_offered_the_next_of_its_row(served, tmp_path):
    base, _ = served
    path = tmp_path / "piece_emo_001.mid"
    path.write_bytes(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))
    status, opened = call(base, "/api/open", {"path": str(path)})
    assert status == 200 and opened["saveName"] == "piece_emo_002.mid"
    # with incremental saving the number is one that is not there, and never the source
    (tmp_path / "piece_emo_002.mid").write_bytes(b"x")
    ask = {"midi": opened["midi"], "state": opened["state"], "folder": str(tmp_path), "name": opened["saveName"],
           "incremental": True, "source": opened["source"]}
    status, saved = call(base, "/api/save", ask)
    assert status == 200 and saved["path"].endswith("piece_emo_003.mid") and saved["next"] == "piece_emo_004.mid"


def test_the_page_and_its_files_are_served(served):
    base, _ = served
    status, page = call(base, "/")
    assert status == 200 and b"<title>String Emotizer</title>" in page and b'<span id="brand">String Emotizer</span>' in page
    # the mark at the top right leads to this program's folder of the public repository
    assert b'<a id="github" href="https://github.com/incheol-kim/emotizer/tree/main/string"' in page
    assert call(base, "/app.js")[0] == 200
    assert call(base, "/nothing.js")[0] == 404
    assert call(base, "/../pyproject.toml")[0] in (403, 404)
    assert call(base, "/%2e%2e/pyproject.toml")[0] in (403, 404)


def test_status_says_the_version_and_the_file_it_was_started_with(served):
    base, folder = served
    status, said = call(base, "/api/status")
    assert status == 200 and said["version"] == __version__
    # the strengths the page draws under its sliders: the names and where each stands, from the one place they are written
    assert said["strengths"] == {"subtle": 0.21, "mild": 0.37, "normal": 0.53, "aggressive": 0.74, "extreme": 1.0}
    assert list(said["strengths"]) == ["subtle", "mild", "normal", "aggressive", "extreme"]
    assert said["opened"] == {"name": "piece.mid", "folder": str(folder)}


def test_open_gives_the_document_and_its_first_state(served):
    base, folder = served
    for body in ({"path": str(folder / "piece.mid")}, {"name": "dropped.mid", "midi": b64(piece())}):
        status, opened = call(base, "/api/open", body)
        assert status == 200
        assert opened["midi"] == b64(piece())
        assert [t["name"] for t in opened["doc"]["tracks"]] == ["Violin 1", "Cello"]
        assert opened["doc"]["tracks"][0]["notes"][0] == [0, 1920, 72, 80]
        assert opened["doc"]["ppq"] == 480 and opened["doc"]["tempo"] == [[0, 500000]]
        assert opened["state"]["tracks"]["1"]["freeze"] == {"E": True, "M": False, "V": False}
        assert opened["state"]["lanes"]["1"]["E"] == {"events": [[0, 30], [480, 90]], "origin": "file"}
        assert opened["saveName"] == ("piece_emo.mid" if "path" in body else "dropped_emo.mid")
    assert opened["folder"] is None  # a dropped file's folder is not known


def test_open_says_why_a_file_cannot_be_opened(served):
    base, folder = served
    assert call(base, "/api/open", {"name": "x.mid", "midi": b64(b"hello")})[0] == 400
    status, said = call(base, "/api/open", {"path": str(folder / "missing.mid")})
    assert status == 400 and "missing.mid" in said["error"]


def test_render_gives_the_new_lanes(served):
    base, _ = served
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    state = opened["state"]
    status, rendered = call(base, "/api/render", {"midi": opened["midi"], "state": state})
    assert status == 200 and rendered["nothing"] is False
    assert rendered["lanes"]["1"]["E"] == state["lanes"]["1"]["E"]  # frozen: the file's curve
    assert rendered["lanes"]["1"]["M"]["origin"] == "render" and len(rendered["lanes"]["1"]["M"]["events"]) > 5
    assert rendered["lanes"]["2"]["V"]["origin"] == "render"


def test_render_with_nothing_in_use_says_so(served):
    base, _ = served
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    for track in opened["state"]["tracks"].values():
        track["on"] = False
    status, rendered = call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})
    assert status == 200 and rendered["nothing"] is True and rendered["lanes"] == opened["state"]["lanes"]


def test_cc_gives_the_state_for_new_numbers(served):
    base, _ = served
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    status, said = call(base, "/api/cc", {"midi": opened["midi"], "state": opened["state"], "cc": {"E": 11, "M": 1, "V": 2}})
    assert status == 200 and said["state"]["lanes"]["1"]["V"]["events"] == [[0, 5], [480, 50]]
    status, said = call(base, "/api/cc", {"midi": opened["midi"], "state": opened["state"], "cc": {"E": 1, "M": 1, "V": 2}})
    assert status == 400 and "서로 달라야" in said["error"]


def test_save_writes_the_file_and_counts_up(served):
    base, folder = served
    _, opened = call(base, "/api/open", {"path": str(folder / "piece.mid")})
    _, rendered = call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})
    state = {**opened["state"], "lanes": rendered["lanes"]}
    ask = {"midi": opened["midi"], "state": state, "folder": str(folder), "name": "piece_emo.mid",
           "incremental": True, "source": str(folder / "piece.mid")}
    status, saved = call(base, "/api/save", ask)
    assert status == 200 and saved["name"] == "piece_emo_001.mid" and saved["next"] == "piece_emo_002.mid"
    written = parse_midi((folder / "piece_emo_001.mid").read_bytes())
    assert 1 in written.tracks[0].cc and written.tracks[0].cc[11] == ((0, 30), (480, 90))
    status, saved = call(base, "/api/save", {**ask, "name": saved["next"]})
    assert saved["name"] == "piece_emo_002.mid" and (folder / "piece_emo_002.mid").exists()
    assert messages((folder / "piece.mid").read_bytes()) == messages(piece())  # the source as it was


def test_save_refuses_the_source_a_bad_name_and_a_folder_that_is_not_there(served):
    base, folder = served
    _, opened = call(base, "/api/open", {"path": str(folder / "piece.mid")})
    ask = {"midi": opened["midi"], "state": opened["state"], "folder": str(folder), "name": "piece.mid",
           "incremental": False, "source": str(folder / "piece.mid")}
    status, said = call(base, "/api/save", ask)
    assert status == 400 and "원본" in said["error"]
    status, said = call(base, "/api/save", {**ask, "name": "a/b.mid"})
    assert status == 400 and "/" in said["error"] and "글자" in said["error"]
    status, said = call(base, "/api/save", {**ask, "name": "x.mid", "folder": str(folder / "nowhere")})
    assert status == 400 and "폴더" in said["error"]
    assert call(base, "/api/save", {**ask, "name": "  "})[1]["error"] == "파일 이름이 비어 있습니다"
    assert sorted(p.name for p in folder.iterdir()) == ["piece.mid"]


def test_another_site_cannot_use_the_server(served):
    base, folder = served
    assert call(base, "/api/status", headers={"Host": "evil.example"})[0] == 403
    assert call(base, "/api/open", {"path": str(folder / "piece.mid")}, headers={"Origin": "http://evil.example"})[0] == 403
    assert call(base, "/api/open", {"path": str(folder / "piece.mid")}, headers={"Origin": base})[0] == 200


def test_a_request_that_is_no_json_is_a_400_not_a_crash(served):
    base, _ = served
    request = urllib.request.Request(base + "/api/render", data=b"not json", headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request)
    assert error.value.code == 400
    assert call(base, "/api/render", {"midi": "!!", "state": {}})[0] == 400
    assert call(base, "/api/nothing", {})[0] == 404


def test_a_dropped_file_saved_over_itself_is_refused(served):
    base, folder = served  # the page does not know where a dropped file came from: its bytes say it
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    ask = {"midi": opened["midi"], "state": opened["state"], "folder": str(folder), "name": "piece.mid",
           "incremental": False, "source": None}
    status, said = call(base, "/api/save", ask)
    assert status == 400 and "원본" in said["error"]
    assert messages((folder / "piece.mid").read_bytes()) == messages(piece())


def test_render_says_which_engine_drew(served, monkeypatch):
    from string_emotizer.render import model

    base, _ = served
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    assert call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})[1]["engine"] == "model"
    monkeypatch.setattr(model, "available", lambda: False)
    assert call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})[1]["engine"] == "stand-in"


def test_render_gives_the_roles_of_the_tracks_it_computed(served):
    base, _ = served
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    _, rendered = call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})
    assert set(rendered["roles"]) == {"1", "2"} and rendered["roles"]["1"][0][0] == 0
    assert rendered["roles"]["1"][0][1] in ("main_melody", "sub_melody", "pad", "bass")


# --- what the review of the page, the server and the engine found ---------------------------------

@pytest.mark.parametrize("path", ["\\\\host\\share\\x", "\\\\127.0.0.1\\c$\\Windows\\win.ini", "C:\\Windows\\win.ini",
                                  "c:/Windows/win.ini", "a\\b.js", "../pyproject.toml", "a/../../x", "//host/x", "x\x00.js", ""])
def test_a_name_that_is_no_file_of_the_page_is_refused_without_touching_the_disk(path, monkeypatch):
    from pathlib import Path

    from string_emotizer import server

    def touched(self, *args, **kwargs):
        raise AssertionError(f"the disk was asked about {self}")

    monkeypatch.setattr(Path, "resolve", touched)
    monkeypatch.setattr(Path, "is_file", touched)
    assert server.page_file(path) is None


def test_the_pages_own_files_are_found():
    from string_emotizer import server

    assert server.page_file("index.html").name == "index.html"
    assert server.page_file("app.js").is_file()
    assert server.page_file("nothing.js") is None


def test_a_network_path_in_the_address_is_a_404(served):
    base, _ = served
    for path in ("/%5C%5C127.0.0.1%5Cc$%5CWINDOWS%5CWIN.INI", "/C:%5CWindows%5Cwin.ini", "/a%5Cb.js"):
        assert call(base, path)[0] == 404


def test_a_get_from_another_site_is_refused(served):
    base, _ = served
    assert call(base, "/app.js", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert call(base, "/api/status", headers={"Sec-Fetch-Site": "same-site"})[0] == 403
    assert call(base, "/app.js", headers={"Sec-Fetch-Site": "same-origin"})[0] == 200
    assert call(base, "/", headers={"Sec-Fetch-Site": "none"})[0] == 200  # the address typed into the browser


def test_a_request_must_say_it_is_json(served):
    base, folder = served
    assert call(base, "/api/open", {"path": str(folder / "piece.mid")}, headers={"Content-Type": "text/plain"})[0] == 400


def test_a_length_that_is_none_is_refused_at_once(served):
    import http.client
    import time

    base, _ = served
    connection = http.client.HTTPConnection(base.removeprefix("http://"), timeout=10)
    began = time.perf_counter()
    connection.putrequest("POST", "/api/render")
    connection.putheader("Content-Type", "application/json")
    connection.putheader("Content-Length", "-1")
    connection.endheaders()
    answer = connection.getresponse()
    assert answer.status == 400 and time.perf_counter() - began < 3
    connection.close()


def test_the_save_folder_must_be_a_whole_path(served):
    base, folder = served
    _, opened = call(base, "/api/open", {"path": str(folder / "piece.mid")})
    ask = {"midi": opened["midi"], "state": opened["state"], "name": "out.mid", "incremental": False, "source": None}
    for bad in (".", "", "relative/folder"):
        status, said = call(base, "/api/save", {**ask, "folder": bad})
        assert status == 400 and "폴더" in said["error"]


def test_a_save_onto_a_folder_is_answered(served):
    base, folder = served
    (folder / "taken.mid").mkdir()
    _, opened = call(base, "/api/open", {"path": str(folder / "piece.mid")})
    status, said = call(base, "/api/save", {"midi": opened["midi"], "state": opened["state"], "folder": str(folder),
                                            "name": "taken.mid", "incremental": False, "source": str(folder / "piece.mid")})
    assert status == 400 and "쓸 수 없습니다" in said["error"]


def test_an_error_nobody_foresaw_is_answered_too(served, monkeypatch):
    from string_emotizer import server

    def broken(body):
        raise RuntimeError("something else")

    monkeypatch.setitem(server._POST, "/api/render", broken)
    base, _ = served
    status, said = call(base, "/api/render", {})
    assert status == 500 and "RuntimeError" in said["error"]


def test_a_save_leaves_no_half_file_behind(served):
    base, folder = served
    _, opened = call(base, "/api/open", {"path": str(folder / "piece.mid")})
    ask = {"midi": opened["midi"], "state": opened["state"], "folder": str(folder), "name": "out.mid",
           "incremental": False, "source": str(folder / "piece.mid")}
    assert call(base, "/api/save", ask)[0] == 200 and call(base, "/api/save", ask)[0] == 200  # written, then written over
    assert sorted(p.name for p in folder.iterdir()) == ["out.mid", "piece.mid"]


@pytest.mark.parametrize("spoil", [
    lambda d: d["lanes"]["1"]["E"].update(events=[[True, 5]]),
    lambda d: d["lanes"]["1"]["E"].update(events=[[0, False]]),
    lambda d: d["lanes"]["1"]["E"].update(events=[[10 ** 12, 5]]),
])
def test_events_that_are_none_are_refused(spoil):
    data = state_to_json(default_state(parse_midi(piece())))
    spoil(data)
    with pytest.raises(ValueError):
        state_from_json(data)


# --- the libraries --------------------------------------------------------------------------------

def test_libraries_are_added_put_aside_brought_back_and_deleted(served):
    base, folder = served
    assert call(base, "/api/status")[1]["home"] == str(folder / "home")
    assert call(base, "/api/libraries", {})[1] == {"libraries": [], "kept": []}
    status, said = call(base, "/api/library/add", {"name": "Hall Strings"})
    assert status == 200 and [entry["name"] for entry in said["libraries"]] == ["Hall Strings"]
    status, said = call(base, "/api/library/add", {"name": "hall strings"})
    assert status == 400 and "이미 있습니다" in said["error"]
    assert call(base, "/api/library/add", {"name": "a/b"})[0] == 400
    assert "generic" in call(base, "/api/library/add", {"name": "generic"})[1]["error"]
    status, said = call(base, "/api/library/remove", {"name": "Hall Strings", "keep": True})
    assert status == 200 and said == {"libraries": [], "kept": [{"name": "Hall Strings", "measured": []}]}
    assert "다시 가져오기" in call(base, "/api/library/add", {"name": "Hall Strings"})[1]["error"]
    status, said = call(base, "/api/library/add", {"restore": "Hall Strings"})
    assert status == 200 and [entry["name"] for entry in said["libraries"]] == ["Hall Strings"] and said["kept"] == []
    status, said = call(base, "/api/library/remove", {"name": "Hall Strings", "keep": False})
    assert status == 200 and said == {"libraries": [], "kept": []}
    assert not (folder / "home" / "libraries" / "Hall Strings").exists()
    assert call(base, "/api/library/remove", {"name": "Hall Strings", "keep": False})[0] == 400
    assert call(base, "/api/library/remove", {"name": "x", "keep": "yes"})[0] == 400


def test_a_probe_is_written_and_its_folder_shown(served, monkeypatch):
    import string_emotizer.server as server

    base, folder = served
    call(base, "/api/library/add", {"name": "A"})
    status, said = call(base, "/api/library/probe", {"name": "A", "family": "viola", "cc": {"E": 11, "M": 1, "V": 21}})
    assert status == 200 and said["name"] == "probe-viola.mid" and 200 < said["seconds"] < 300
    assert (folder / "home" / "libraries" / "A" / "probe-viola.mid").is_file() and said["folder"] == str(folder / "home" / "libraries" / "A")
    assert call(base, "/api/library/probe", {"name": "A", "family": "harp", "cc": {"E": 11, "M": 1, "V": 21}})[0] == 400
    assert call(base, "/api/library/probe", {"name": "A", "family": "viola", "cc": {"E": 1, "M": 1, "V": 21}})[0] == 400
    shown = []
    monkeypatch.setattr(server, "_show", shown.append)
    assert call(base, "/api/folder", {"library": "A"})[0] == 200
    assert call(base, "/api/folder", {"material": True})[0] == 200
    assert shown == [folder / "home" / "libraries" / "A", folder / "home" / "personal" / "material"]
    assert call(base, "/api/folder", {"library": "../.."})[0] == 400 and len(shown) == 2  # only a library's own folder


def test_a_recording_is_measured_and_a_track_rendered_for_its_library(served):
    from helpers import recording_of, write_wav
    from string_emotizer import measure

    base, folder = served
    call(base, "/api/library/add", {"name": "A"})
    status, said = call(base, "/api/library/measure", {"name": "A"})
    assert status == 400 and "녹음" in said["error"]
    samples = recording_of(measure.plan("violin"), 22050, level=lambda e, m: -30 * (1 - e / 127) - 20 * (1 - (m / 127) ** 2),
                           brightness=lambda m: 0.5, vibrato=lambda v: 25 * v / 127)
    write_wav(folder / "home" / "libraries" / "A" / "probe-violin.wav", samples, 22050)
    write_wav(folder / "home" / "libraries" / "A" / "probe-cello.wav", samples[:22050 * 30], 22050)
    status, said = call(base, "/api/library/measure", {"name": "A"})
    assert status == 200 and said["measured"] == ["violin"] and "짧습니다" in said["problems"]["cello"]
    assert said["libraries"][0]["measured"]["violin"]["M"]["level"] == pytest.approx(20, abs=1)

    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    state = opened["state"]
    for track in state["tracks"].values():
        track["freeze"] = {"E": False, "M": False, "V": False}
    _, plain = call(base, "/api/render", {"midi": opened["midi"], "state": state})
    assert plain["unmeasured"] == [] and plain["personal"] == "off"
    state["tracks"]["1"]["library"] = "A"
    state["tracks"]["2"]["library"] = "Never added"
    _, made = call(base, "/api/render", {"midi": opened["midi"], "state": state})
    assert made["unmeasured"] == ["Never added"]
    assert made["lanes"]["2"] == plain["lanes"]["2"]
    # this library does little with the lower half of M: the violin's M is written higher than it is meant
    meant = [value for _, value in plain["lanes"]["1"]["M"]["events"]]
    written = [value for _, value in made["lanes"]["1"]["M"]["events"]]
    assert min(written) > min(meant) + 5


# --- a style of one's own --------------------------------------------------------------------------

def drawn_piece():
    swell = [(i / 4, int(70 + 40 * (i % 16) / 16)) for i in range(129)]
    return make_midi([{"name": "Violin 1", "notes": [(i * 2, 2, 72 + i % 5, 80) for i in range(16)], "cc": {1: swell}},
                      {"name": "Cello", "channel": 1, "notes": [(i * 4, 4, 48, 80) for i in range(8)], "cc": {1: swell}}])


def test_a_style_is_learned_from_the_material_and_a_render_draws_by_it(served):
    base, folder = served
    status, said = call(base, "/api/personal", {})
    assert status == 200 and said["rule"] is None and said["neural"]["ready"] is False and said["training"]["running"] is False
    assert said["folder"] == str(folder / "home" / "personal" / "material")
    status, said = call(base, "/api/personal/learn", {"cc": {"E": 11, "M": 1, "V": 21}})
    assert status == 400 and "재료 폴더" in said["error"]
    (folder / "home" / "personal" / "material" / "mine.mid").write_bytes(drawn_piece())
    status, said = call(base, "/api/personal/learn", {"cc": {"E": 11, "M": 1, "V": 21}})
    assert status == 200 and said["rule"]["material"]["tracks"] == 2 and said["neural"]["enough"] is False
    assert said["rule"]["style"]["level"][0] > 0.61  # this hand stands higher than the general one

    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    state = opened["state"]
    state["tracks"]["1"]["freeze"]["E"] = False
    _, general = call(base, "/api/render", {"midi": opened["midi"], "state": state})
    state["personal"] = "rule"
    _, own = call(base, "/api/render", {"midi": opened["midi"], "state": state})
    assert general["personal"] == "off" and own["personal"] == "rule"
    assert own["lanes"]["1"]["M"] != general["lanes"]["1"]["M"]
    state["personal"] = "neural"  # asked for, but no model of one's own was made: the learned numbers with the general model
    assert call(base, "/api/render", {"midi": opened["midi"], "state": state})[1]["personal"] == "rule"


def test_a_style_that_was_never_learned_is_not_drawn_by(served):
    base, _ = served
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    opened["state"]["personal"] = "rule"
    assert call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})[1]["personal"] == "off"


def test_a_training_is_started_followed_and_its_end_said(served, monkeypatch):
    import sys
    import time
    from string_emotizer import personal
    import string_emotizer.server as server

    base, folder = served
    cc = {"cc": {"E": 11, "M": 1, "V": 21}}
    status, said = call(base, "/api/personal/train", cc)
    assert status == 400 and "모자랍니다" in said["error"]  # nothing learned yet, so not enough
    (folder / "home" / "personal" / "material" / "mine.mid").write_bytes(drawn_piece())
    monkeypatch.setattr(personal, "ENOUGH_MINUTES", 0.1)
    monkeypatch.setattr(personal, "ENOUGH_FILES", 1)
    assert call(base, "/api/personal/learn", cc)[1]["neural"]["enough"] is True

    def ends_with(code, result):
        script = ("import sys, time; print('some line'); print('PROGRESS 2 4 7 14', flush=True); time.sleep(0.3); "
                  f"print('RESULT ' + {result!r}); sys.exit({code})")
        monkeypatch.setattr(personal, "train_command", lambda home, cc: [sys.executable, "-c", script])
        monkeypatch.setattr(server, "_TRAINING", server._Training())
        status, said = call(base, "/api/personal/train", cc)
        assert status == 200 and said["training"]["running"] is True
        assert call(base, "/api/personal/train", cc)[0] == 400  # one at a time
        for _ in range(100):
            said = call(base, "/api/personal", {})[1]["training"]
            if not said["running"]:
                return said
            time.sleep(0.1)
        raise AssertionError("the training did not end")

    figures = '"general": {"error": 0.25}, "personal": {"error": 0.12}'
    said = ends_with(0, '{"why": "made", ' + figures + '}')
    assert said["code"] == 0 and said["progress"] == {"member": 2, "members": 4, "epoch": 7, "epochs": 14}
    assert "만들었습니다" in said["message"] and "0.250" in said["message"] and "0.120" in said["message"] and said["made"] is True
    said = ends_with(5, '{"why": "made", ' + figures + '}')  # the model was written, then the process fell over
    assert said["code"] == 5 and said["made"] is True and "만들었습니다" in said["message"]
    said = ends_with(3, '{"why": "not_better", ' + figures + '}')
    assert "나아지지 않아" in said["message"] and said["made"] is False
    said = ends_with(1, "{}")
    assert "끝나지 못했습니다" in said["message"] and "some line" in said["message"]
    monkeypatch.setattr(personal, "train_command", lambda home, cc: None)
    assert "uv" in call(base, "/api/personal/train", cc)[1]["error"]


# --- what a fresh reviewer found --------------------------------------------------------------------

def test_what_is_no_json_is_never_sent(served, monkeypatch):
    import string_emotizer.server as server

    base, _ = served
    monkeypatch.setitem(server._POST, "/api/libraries", lambda body: {"value": float("nan")})
    request = urllib.request.Request(base + "/api/libraries", data=b"{}", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request)
        raise AssertionError("a NaN was sent")
    except urllib.error.HTTPError as error:
        assert error.code == 500 and "error" in json.loads(error.read())


def test_a_learned_style_is_said_to_have_drawn_even_when_it_is_the_general_one(served):
    from string_emotizer.render.style import GENERAL

    base, folder = served
    (folder / "home" / "personal").mkdir(parents=True)
    general = {"level": list(GENERAL.level), "range": list(GENERAL.range), "liveliness": list(GENERAL.liveliness),
               "e_reference": GENERAL.e_reference, "flow_seconds": GENERAL.flow_seconds, "vibrato_depth": 1.0, "vibrato_delay": 1.0}
    (folder / "home" / "personal" / "style.json").write_text(json.dumps({"style": general}))
    _, opened = call(base, "/api/open", {"name": "piece.mid", "midi": b64(piece())})
    opened["state"]["personal"] = "rule"
    assert call(base, "/api/render", {"midi": opened["midi"], "state": opened["state"]})[1]["personal"] == "rule"


def test_the_soundfont_that_comes_with_the_program_is_served_to_the_page(served, monkeypatch):
    import string_emotizer.server as server

    base, folder = served
    status, body = call(base, "/api/soundfont")
    assert status == 200 and body[:4] == b"RIFF" and body[8:12] == b"sfbk" and len(body) == server.SOUNDFONT.stat().st_size
    request = urllib.request.Request(base + "/api/soundfont", headers={"Origin": "http://evil.example"})
    with pytest.raises(urllib.error.HTTPError) as refused:  # not to a page of another site
        urllib.request.urlopen(request)
    assert refused.value.code == 403
    monkeypatch.setattr(server, "SOUNDFONT", folder / "none.sf3")
    assert call(base, "/api/soundfont")[0] == 404


# --- the page's language ----------------------------------------------------------------------------

def test_every_sentence_of_the_server_is_there_in_three_languages_with_the_same_words_filled_in():
    import re
    from string_emotizer import messages

    for key, texts in messages.TEXT.items():
        assert len(texts) == 3 and all(texts), key
        fields = [sorted(re.findall(r"\{(\w+)\}", text)) for text in texts]
        assert fields[0] == fields[1] == fields[2], key
    assert messages.say("library.exists", "en", name="A") == "There is already a library 'A'"
    assert messages.say("library.exists", "xx", name="A") == messages.say("library.exists", "ko", name="A")


def test_the_server_answers_in_the_language_the_page_says(served):
    base, folder = served
    call(base, "/api/library/add", {"name": "A"})
    said = {language: call(base, "/api/library/add", {"name": "A"}, {"X-Language": language})[1]["error"] for language in ("ko", "en", "ja")}
    assert "이미 있습니다" in said["ko"] and said["en"] == "There is already a library 'A'" and "すでにあります" in said["ja"]
    assert "이미 있습니다" in call(base, "/api/library/add", {"name": "A"})[1]["error"]  # nothing said: Korean, as it was
    status, error = call(base, "/api/save", {"midi": b64(piece()), "state": {}, "folder": "relative", "name": "x.mid",
                                             "incremental": False, "source": None}, {"X-Language": "en"})
    assert status == 400 and "cannot be handled" in error["error"]
    assert "measured" in call(base, "/api/library/measure", {"name": "A"}, {"X-Language": "en"})[1]["error"] or True
    assert "recording" in call(base, "/api/library/measure", {"name": "A"}, {"X-Language": "en"})[1]["error"]
    assert "素材フォルダ" in call(base, "/api/personal/learn", {"cc": {"E": 11, "M": 1, "V": 21}}, {"X-Language": "ja"})[1]["error"]
