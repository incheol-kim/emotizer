# emotizer

Programs that draw expression onto MIDI performances, one sub-project for each family of
instruments. The first is the **String Emotizer** (`string/`; the Python package is called
`string-emotizer`): it draws three controller curves onto the string tracks of a MIDI file,
shows them in a browser page like a DAW, plays them, saves the file, and does the same from one
command.

- **E**, expression, CC11: volume.
- **M**, modulation, CC1: which dynamic layer the instrument plays, so the timbre changes with it.
- **V**, vibrato, CC21.

`string/docs/manual.html` (Korean), `manual.en.html` and `manual.ja.html` are the manual, each one
file with its pictures inside, from a quick start to every control. GitHub Pages serves this
repository as it is (`.nojekyll`), so the manual is read at
`https://incheol-kim.github.io/emotizer/`, where `index.html` at the root sends a visitor on to
the manual in the browser's language. The READMEs are in the three languages too (`README.md` is
the Korean one, written first; `README.en.md`, `README.ja.md`); `string/README.md` (Korean) says how the program is used in short; `string/docs/render-research.md` says
what the curves rest on and what was tried; `string/docs/licenses.md` says where everything that
is shipped comes from.

## What the program does, in the terms the code uses

- **One combined dynamics curve for a track**, divided when both E and M are in use: the slow
  movement goes to M (the large flow), the detail (the shape of single notes, opening and closing
  the sound) to E. With only one of them in use the whole curve is written to that one. This is
  one formula, not tuned to any sample library.
- **The tempo can be set otherwise than the file says.** `ProjectState.bpm` (None: the file's
  own) is the beats a minute at the start of the piece; the file's changes of tempo follow in
  proportion (`tempo.py: TempoMap.at_bpm`, whole microseconds, a half up; the page does the same
  sum in `geometry.js: atBpm`, and tests hold the two to the same numbers). The engine draws by
  what a note's length is in seconds, so a render computes with the tempo that is set
  (`project.timed`); the page's clock and playing follow it; a save writes it (every tempo event
  of the file in that proportion, one at the start of a file that names none there). Where notes
  and curves lie in ticks never changes, and with the tempo not set a save writes no tempo.
- **Two strengths**: one for E and M (how far the dynamics move about their middle), one for V
  (how deep the vibrato is), chosen apart: what suits a sample library's dynamics need not suit
  its vibrato. A strength is a number from 0 (not at all) to 1 (extreme), and five of them have
  names (`project.STRENGTHS`: subtle 0.21, mild 0.37, normal 0.53, aggressive 0.74, extreme 1,
  each where its factor is that share of the largest). Both begin as normal
  (`ProjectState.intensity`, `vibrato_intensity`). A name draws exactly what it always drew, a
  number between two names evenly between them (`render/split.py: factor_of`). The page has two
  sliders with the names under them; it is told the names and their places by `/api/status`.
- **Attack and release**: how notes are begun and ended, each 0 (fast) to 1 (slow), 0.5 being
  the curve as the engine draws it (`ProjectState.attack`, `release`; `render/envelope.py`).
  Towards slow a note begins lower and is drawn up over a longer time, and dies away earlier and
  further; towards fast what the curve has of this is taken away. It is not a factor on the
  curve: every note takes as much as its length and what is around it allow (a long note after a
  rest all of it, a short note none), and nothing jumps where notes meet. It is done after the
  strength and before the division; with E and M both in use it goes to E alone.
- **Use and freeze**, for each of E, M and V of each track. A render writes, for a track that is
  on: frozen: untouched; use on: replaced; use off and not frozen: cleared. A track that is off
  or removed is saved as it was imported.
- **A file's own curves** on E's, M's or V's controller number are opened as *use on, freeze on*
  (a single starting value is no curve).
- **Notes that are no music take no part in anything that is computed**: key switches, a low note
  put at 0 seconds to hold the place, notes outside the instrument's range (`notes.py`,
  `Track.aside`; `render/features.py`: `LOWEST`, `HIGHEST`). They are saved as they came, and the
  page draws them grey.
- **Solo and section.** A track is one player or a section (guessed, and a toggle), and the
  piece's `solo_contrast` (0..1; the page calls it "solo emphasis"; 0, the default: no
  difference) says how much a solo is emphasised. Sections among themselves are drawn the same
  whatever it is.
- **A library for each track.** A sample library is measured from a WAV the user bounces of a
  probe MIDI (`measure.py`, `libraries.py`); a render then writes that track's curves through
  the library's tables, so that the library answers evenly. "generic" is no library in particular.
- **A personal style.** MIDI files the user drew curves into (`<home>/personal/material/`) give
  the numbers a render draws by (`personal.py`, `render/style.py`), and with enough of them a
  model taught further on them (`research/train_personal.py`), kept only when it beats the
  general model on files that were set aside.
- **The preview** plays with a small synthesizer or with MuseScore's SoundFont
  (`soundfonts/MuseScore_General.sf3`), where E, M and V go to the controllers that do the same
  in that SoundFont (CC11, CC2 of its "Expr." presets, CC1). The saved file's controller numbers
  are not changed by it.

## Versions

The version is written in one place, `string/pyproject.toml`. The program reads it from there
(`string-emotizer --version`, the number beside the page's title), the build of the manual fills
it in where the words say `{{version}}`, and the READMEs name it in their link to that version's
zip. A release is the tag `v<version>` of this repository; GitHub hands it out as a zip
(`https://github.com/incheol-kim/emotizer/archive/refs/tags/v<version>.zip`), which is what the
documents lead to, and the releases page says what changed in each.
`uv run python tools/dev/set_version.py 0.0.3` writes a new version into pyproject and the
READMEs; then `uv lock` (in `string/` and in `string/research/`), `uv sync`, the manual's
pictures and its build (the pictures show the version), and the tests, which hold the documents
to the version.

## What nobody has checked yet

Be plain about these when you report, and do not claim more than was run:

- **Nobody has judged the curves by ear.** The division between M and E, the strengths, the
  levels, the solo emphasis and the numbers of the attack and the release are first choices that
  listening must settle. The vibrato rules'
  numbers are fitted to measurements of real players (URMP: solo players, 45 recordings), but
  nobody has heard what they draw either, and sections were not measured.
  The playback was only measured (louder and brighter where the curves are high, no clipping).
- **No real sample library was ever measured**: the measuring was checked on a synthetic one.
- **The personal style was never learned from a person's real set of files.**
- The page was looked at in Edge and Chrome only; `kill.sh` was never run on macOS or Linux; the
  English and Japanese of the page were not read by native speakers.

## Commands

```
cd string
run.bat [file.mid] [port]                 the page in the browser (run.sh on macOS and Linux); the usual port is 5858
kill.bat [list] [port ...]                ends the servers that are running (kill.sh on macOS and Linux)
uv run string-emotizer serve [file.mid] [--port 5858] [--no-open]
uv run string-emotizer list <file.mid>    the tracks: number, name, guessed instrument, solo or section, notes, the file's own curves,
                                          whether it is taken for a string instrument; its first line says the tempo the file begins with
uv run string-emotizer render <file.mid> 1:EV 2:EM 3:V aggressive
                                          renders those attributes of those tracks into <name>_emo.mid
                                          (a strength is a name or a number from 0 to 1, extreme being 1: 0.6, --em 0.9 --v 0.3;
                                          a strength written bare is that of E, M and V together; --em and --v say the two
                                          apart and do not stand beside a bare one; all for any: a file for each strength,
                                          twenty-five with --em all --v all;
                                          --bpm 60: the tempo the render computes with and the file is written at, when not the file's;
                                          all:EMV: every string track; -o, --freeze 2:M,3:E,
                                          --inst 1=vn1, --cc V=2, --solo 1 --section 2 (or all), --emphasis 0.5 (the page's solo
                                          emphasis; --contrast is its older name), --attack 0.8 --release 0.6 (the page's two
                                          sliders: 0 fast, 1 slow, 0.5 as the engine draws), --library "1=Name", --personal rule|neural).
                                          Everything the page sends to a render can be said here: keep it so (string/README.md has the table)
uv run pytest                             the Python tests (about 670, 80 seconds)
node --test "web-tests/*.test.js"         the page's pure parts (Node is used for nothing else)
node tools/dev/page_check.mjs "http://127.0.0.1:5861/?demo=render" --wait=3 --shot=<png> --eval="emotizer.S.doc.tracks.length" --click="#play" --key=Space
                                          the page in a headless Edge or Chrome: a picture, values, what the console complained of
uv run python tools/dev/build_manual.py   the three manuals from docs/manual-source/ and the pictures (the head of the file says the
                                          whole way: two test servers, tools/dev/manual_shots.mjs --lang=ko|en|ja takes the pictures)
uv run python tools/dev/set_version.py 0.0.3   a new version: pyproject.toml and the READMEs' link to its zip (see "Versions")

cd research                               the research environment (its own pyproject; PyTorch; uv makes it on first use)
uv run python fetch_data.py               fetches MID-FiLD (MIT), the data the general model learned from
uv run python train_dynamics.py --name <run> --epochs 36 --hidden 64 --dropout 0.3
                                          trains the general model (runs/dynamics/<run>/: scores, pictures, dynamics.onnx, .json, model.pt)
uv run python look.py ../samples/<piece>.mid --from 0 --to 60 --out <png>
                                          what the engine means for a piece: notes, roles, curves, the arc
uv run python robustness.py [--attack 1 --release 1]   every file of MID-FiLD through read, render, write, read again
                                          (with the two options: attack and release away from the middle)
uv run python train_personal.py --home <user folder>
                                          a personal model from <user folder>/personal/material/ (the page's button runs this)
uv run python urmp.py                     takes what is used out of URMP's archive (fetched by hand: research/README.md) into data/urmp/extracted/
uv run python urmp_vibrato.py             string players' vibrato beside the engine's rules (a picture in runs/urmp/)
uv run python urmp_fit.py                 the vibrato rules' numbers fitted to the players, scored on pieces left out
uv run python urmp_dynamics.py            the recordings' loudness beside the engine's curves
uv run --with pytest python -m pytest test_urmp.py -q    the tests of the URMP code (no dataset needed)
```

A new general model goes into the program by copying a run's `dynamics.onnx` and `dynamics.json`
into `string/models/`, and its `model.pt` there as `dynamics.pt` (the three belong together: a
personal model's training begins from the weights). A model made for another list of features
(`render/features.py: FEATURES`) is not used; a plainer stand-in engine renders then.

**Look at the page without touching the user's own data or server**: start a server on another
port with `STRING_EMOTIZER_HOME=<a scratch folder>` (the tests do the same), for example
`STRING_EMOTIZER_HOME=/tmp/emo uv run string-emotizer samples/grieg-aases-death.mid 5861 --no-open`.
A server reads its Python code once: restart it after changing Python; the page's files are read
anew at every reload.

## Layout

```
string/
  pyproject.toml, uv.lock   the environment: Python 3.12, mido, numpy, onnxruntime; pytest
  src/string_emotizer/
    midi_io.py        bytes <-> Document: parse_midi, write_midi (untouched chunks byte for byte), doc_to_json
    notes.py          which notes of a track are no music whatever the instrument
    tempo.py, meter.py    ticks <-> seconds, and the map at another tempo than the file's; where the bars begin
    instruments.py    which of the five instruments a track is; one player or a section
    project.py        ProjectState and its rules: default_state, groups, apply_render, retarget, JSON
    curves.py         a computed curve as controller events
    naming.py         save names and incremental numbers
    userdata.py       where what the user makes is kept (string/user/, or STRING_EMOTIZER_HOME)
    measure.py        a library measured: the probe MIDI, a WAV read, what each controller did, the tables
    libraries.py      the libraries on disk: add, put aside, bring back, delete, write a probe, measure
    personal.py       a personal style: the material read, the numbers measured, the examples for a model
    messages.py       what the server says to the page, in Korean, English and Japanese
    render/__init__.py    render(): groups -> engine -> events, each track's through its library's tables
    render/engine.py      model shape + role level and width + the piece's arc; vibrato rules; solo against section
    render/analysis.py    the lines of a group, their roles for every moment, the arc of the whole
    render/features.py    the rows the model is given (the training uses the same function)
    render/model.py       the ONNX model (the general one, or one in a folder) and where its curve stands
    render/style.py       Style: the numbers a render draws by (the general ones, or a person's own)
    render/split.py       the strength of a render; the combined curve divided between M and E
    render/envelope.py    the attack and the release: how each note is begun and ended, by what the note is
    render/standin.py     the simple engine that renders when the model file is missing
    server.py         the page's server: 127.0.0.1 only, refuses other sites, keeps nothing between requests
    cli.py            serve, list, render
  web/                the page, plain ES modules, no build step: index.html, style.css, app.js (state, controls),
                      draw.js (canvases), geometry.js (pure), sound.js (playback), soundfont.js (pure),
                      i18n.js (every sentence, three languages), tips.js (help balloons), api.js, theme.js
  models/             dynamics.onnx, dynamics.json, dynamics.pt
  soundfonts/         MuseScore_General.sf3 with its licence
  samples/            twelve public string pieces; SOURCES.md says from where
  tests/, web-tests/  pytest; node --test
  tools/dev/page_check.mjs   the page in a headless browser
  tools/dev/set_version.py   a new version, written where it is named
  docs/               render-research.md, licenses.md
  research/           datasets (data/, not in git), training and looking (runs/, not in git)
  user/               what a user made: measured libraries, a personal style (not in git)
  run.bat, run.sh, kill.bat, kill.sh
```

## Rules

- **One runtime: Python**, managed by uv. The page is plain JavaScript without a build step or npm
  packages; Node is used only to test the page's pure parts and to drive a headless browser.
- **A performance goes nowhere.** The server listens on 127.0.0.1 only; rendering and saving use
  no network. The network is used when packages are fetched at setup (and the research
  environment, the first time a personal model is trained). Recordings of a library and a
  user's own files stay in `string/user/`, which is not in git: never commit anything from it.
- **The source MIDI file is never written over.**
- **Rendering has no randomness**: the same file and settings give the same curves.
- **Licences.** The project itself (code, documents, the models trained here) is under the MIT
  licence (`LICENSE`). What is shipped or fetched allows commercial use and redistribution (MIT, BSD,
  Apache-2.0, CC0, CC BY); where each thing comes from goes into `string/docs/licenses.md`.
  Material under other terms is read for ideas only, and code without a licence is not copied.
- **The server deletes only a library's own folder**, and shows only the program's own folders in
  the file manager. It answers its own page only (Host, Origin, Sec-Fetch-Site are checked).
- **The page speaks Korean, English and Japanese.** No sentence is written into the page's
  scripts or HTML: it goes into `web/i18n.js` under a key in all three languages and is said with
  `t('key', {…})` (in HTML: `data-i18n`, and `data-tip` for a help balloon). What the server says
  to the page goes into `messages.py` the same way. Tests hold both lists complete and in step
  with the page. No `title` attributes: a control's help is its balloon. The command line speaks English.
- **Every colour is a token** at the top of `web/style.css`, once for the dark and once for the
  light theme; the canvases are drawn with the same tokens, and a track's colour is
  `trackColor(number, light)` in `geometry.js`.
- What a module that has nothing to do with strings knows (MIDI in and out, the page's frame)
  stays free of string knowledge, so that it can be shared when a second emotizer comes.
- Comments say what a thing is and why, in plain English.
- **The manual and the READMEs are kept in step with the program, in Korean, English and
  Japanese.** The manuals are made from `docs/manual-source/` (`shell.html`, and the words in
  `ko.html`, `en.html`, `ja.html`) and pictures taken from the page itself in each language;
  when a control, a command or a behaviour changes, change the words in all three, take the
  pictures anew and build. Tests fail when a built file is not what its source says, when the
  three languages do not have the same blocks in the same order, when a manual calls a control
  otherwise than the page does, and when the READMEs' outlines differ.

## How to work here

- Write the test first, see it fail, then the code; run `uv run pytest` and the node tests after
  every change. Look at a change to the page in a headless browser (`page_check.mjs`) and say
  what you saw.
- The person you work for judges a render by ear and eye, in a DAW. Say which bars changed and
  what was decided without being asked; expect corrections by bar number. You cannot hear: say
  so, and say what you measured instead.
- When a number is a choice (a strength, a level, a threshold), put it where it can be found and
  changed (a named constant with a comment that says where it is from), and say that it is one.
- Ask before pushing, publishing or deleting; never commit a user's own material or recordings.
  Changes come into `main` by a pull request.

## Improving it

- **The general model**: `research/train_dynamics.py` (the features are `render/features.py`,
  shared by training and rendering, so the two cannot drift apart). The data is the bottleneck:
  the model beats the "mean shape" baseline only by a little. More, and more varied, curves
  drawn by people are what would help most.
- **The engine's numbers**: `render/engine.py` (levels, widths, the arc, vibrato, solo and
  section), `render/split.py` (strengths, the division of M and E), `render/envelope.py` (the
  attack and the release), `notes.py`. The vibrato's
  numbers are fitted to URMP by `research/urmp_fit.py`: change the rules there and in the engine
  together (the script checks that its copy draws what the engine draws) and fit again.
- **A library**: measure it in the page (the dialog says how); what was measured lies in
  `string/user/libraries/<name>/library.json`. The measuring itself is `measure.py`.
- **A person's style**: put their files into `string/user/personal/material/`, learn the rules,
  and with enough material train the model; `personal.py` says what is measured and how.
