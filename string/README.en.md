[한국어](README.md) · **English** · [日本語](README.ja.md)

# String Emotizer

A program that draws three controller curves onto every string track of a MIDI file.

- **E** (expression, CC11): volume
- **M** (modulation, CC1): the dynamic layer that is played. The timbre changes with it
- **V** (vibrato, CC21)

**Manual: <https://incheol-kim.github.io/emotizer/string/docs/manual.en.html>** — from a quick start to every part of the page, with pictures. The same manual is in the repository as one file, [`docs/manual.en.html`](docs/manual.en.html), so it can be downloaded and opened in a browser without a network.

It is still being made, and refining it by ear remains to be done.

Fitting the curves to a library's response, and the personal style, have not been tested yet.

## Getting started

**Getting it.** If you do not use git, download the [zip file of String Emotizer 0.0.4](https://github.com/incheol-kim/emotizer/archive/refs/tags/v0.0.4.zip) (about 45 MB) and unpack it. Run the program in the `string` folder of what you unpacked, as below (a double click on `run.bat` will do). The other versions, and what changed in each, are under [Releases](https://github.com/incheol-kim/emotizer/releases). The version you are running stands beside the title at the top right of the page; on the command line it is `uv run string-emotizer --version`. For a newer version, download and unpack again, and move what you made (the folder `string/user/`) into the new folder. With git it is `git clone https://github.com/incheol-kim/emotizer.git`.

```
run.bat                 the page opens in the browser (port 5858)
run.bat 5860            on another port
run.bat song.mid        with that file open at once (and a port: run.bat song.mid 5860)

kill.bat                finds and ends every server that is running, whatever its port
kill.bat list           only says which servers are running (ends none)
kill.bat 5860           ends the server on that port alone
```

On macOS and Linux, `./run.sh` and `./kill.sh` are used the same way (`./run.sh 5860`, `./kill.sh list` …).

uv fetches Python and the packages the first time only. After that no network is used, and your MIDI files do not leave this computer (the server listens on 127.0.0.1 alone). To end, press Ctrl+C in the window, or run `kill.bat` if the window cannot be found. `kill.bat` asks the programs that listen on this computer who they are and ends only those that answer "String Emotizer" (no other program is touched). A training of a personal style that the server was running ends with it. After the program has changed, end the server and start it again for the change to take effect.

## The page

The MIDI tracks are in the upper part, the E/M/V view in the lower.

1. **Open.** Press [Open] or drop a MIDI file onto the window. A curve the file already has on the number of E, M or V is opened with its freeze switched on (switch freeze off to draw it anew).
2. **Track rows.** The instrument (read from the name; one in slanted letters was guessed: check it), solo/section, the track on/off, use and freeze for each attribute, and the library the track uses ("Solo and section" and "Libraries" below). A track named as another instrument (flute, corni, piano …) and a drum track are opened switched off. Switch off any other track that is no string instrument, or take it out with [Tracks].
   - **Notes shown thin and grey** are notes that are no music (key switches, a low note put at 0 seconds to hold the place, notes outside the instrument's range). They are left out of the computation and the playing, and stay in the saved file as they came. They are left out in the same way when the material of a personal style is read.
   - **use**: whether the next render computes it. With both E and M on, the large flow is drawn on M, and the detail inside it and the opening and closing of the sound on E. With one of them on, the one combined curve is drawn there.
   - **freeze**: switched on, a render does not change that value. The computation is done as ever.
   - The **All tracks** line above the track rows changes use and freeze of every track that is on at once (press M, for instance, to make every track "E alone").
   - Changing a toggle does not change the curves at once: they change when you press [Render]. An attribute taken out of use is cleared by the next render (what is frozen stays).
3. **Render.** The **BPM** field at the top shows the tempo of the file and can be changed. The engine draws by how long a note is in seconds, so when the file's tempo is not the real one, set it here and then render (the tempo you set is also what the preview plays at and what the saved file is written at; empty the field to go back to the file's). Choose the strengths and press [Render]. There are two strengths: that of **E·M** (the dynamics curve) and that of **V** (the vibrato). Each is a slider from 0 to 1, and a press on one of the names under it (subtle, mild, normal, aggressive, extreme) sets that strength (normal is 0.53, extreme is 1). They are apart because on some instruments the vibrato alone can sound too much (then lower V alone). The attributes in use of the tracks that are on are looked at together and computed. After a render, a coloured band at the top of each track row shows the role the track has at each moment (melody, second voice, pad, bass). A long piece (20 minutes and more) takes a few seconds. The **Attack** and **Release** sliders (0 to 1; the middle, 0.5, is as the engine draws) say how notes begin and end. Attack towards 1 (slow): a long note begins lower and comes up to its level slowly (for slow legato); towards 0 (fast): it begins nearer its level from the start. Release towards 1: a note dies away earlier, more gently and further down; towards 0: it holds its level longer and ends less low. How much each note takes depends on its length and on what is around it: a long note after a rest most, a note that follows another less, a short note none. With E and M both in use it goes to E alone.
4. **The E/M/V view.** [+ Add row] and [−] add and remove rows. For each row, choose the tracks ([All] or numbers) and the attributes (E, M, V) to show. Pressing a number while [All] is on switches [All] off and shows the tracks you had chosen before and the one pressed (the tracks chosen before keep a coloured border). With [All] off, each press of a number switches that track on or off. E is a thick line, M a thin line, V a dotted line, in the colour of the track. What takes no part in the computation (a track that is off, an attribute out of use) is drawn faint. Hold the mouse over a curve to see which track and attribute it is, and its value.
5. **Listening.** ▶ (Space) plays; press the ruler to move. Switching [with CC] off gives the sound without the curves (also while playing). The [Volume] slider is the volume of the preview (it has nothing to do with the saved file). Only tracks that are on sound. Choose one of two under [Sound]:
   - **Built-in synth**: a sawtooth sound the program makes. E is heard as volume, M as brightness and a little volume, V as the depth of the wavering.
   - **MuseScore**: the string samples of MuseScore's SoundFont (MuseScore_General, which comes with the program). A solo track sounds as a solo violin, viola, cello or contrabass, a section track as that instrument's ensemble (Violins, Violins2, Violas, Celli, Basses). Choosing it for the first time reads 40 MB, and the first playing waits a moment while the samples it needs are unpacked.
     - The three curves are not sent on the controller numbers they are saved with, but to **the controls that do the same in this SoundFont** (the saved numbers are for sample libraries, and in the SoundFont CC1 is the vibrato).

       | Curve (saved number) | The SoundFont's control | What it does |
       |---|---|---|
       | E (CC11) | CC11 | Volume. The same in the SoundFont |
       | M (CC1) | CC2 | The dynamics of the "Expr." sounds: it moves volume and brightness together while a note sounds (volume alone for the solo viola and contrabass). The value of M at the moment a note begins is also used as that note's velocity, which chooses the sample layer (cello: soft, medium, loud) and how fast the attack is |
       | V (CC21) | CC1 | The depth of the vibrato (±50 cents at most). Its rate is as the sound has it (8.2 Hz, the cello 5 Hz) |

     - The page plays the samples itself, so no controller is sent anywhere: what each control does is read from the SoundFont file and done.
     - The controller numbers of the saved file are not changed. So a saved MIDI file played in MuseScore as it is lets CC1 (M) be heard as vibrato, unlike the preview.
6. **Saving.** Check the name and the folder and press [Save]. With incremental on, every save makes a new file, `_001`, `_002` …; with it off, the file of the name written is written over. Nothing is saved under the name of the source file. A file the program itself saved (`song_emo.mid`, `song_emo_001.mid`), opened again, does not get a second `_emo` but goes on in its row of numbers (open `song_emo_001.mid` and it is `song_emo_002.mid`). With incremental on, numbers that are already in the folder are passed over (if 002 is there, 003). Every track is in the saved file; tracks that are off or taken out are as they came.

**Language.** Choose Korean, English or Japanese at the top right. Your choice is kept; if you never chose, the page follows the language of your browser (English if it is none of the three). What the server says of an error is in the same language. The command line (`list`, `render`) speaks English.

**Tips.** Hold the mouse over a button or a field for a moment (or reach it with Tab) and a balloon says what it is. Uncheck [Tips] at the top right and they stay away.

**The light and the dark page.** The [Light]/[Dark] button at the top right switches. Your choice is kept; if you never chose, the page follows the setting of Windows (or macOS). On the light page the tracks have darker colours of the same order.

Besides: Ctrl+wheel zooms sideways, Shift+wheel moves sideways, the line between the two parts is dragged to change their heights, and the controller numbers of E/M/V are changed in their fields.

## Solo and section

The **solo/section** button of a track row says whether one player plays the track (solo) or several (section). It begins as a guess from the names and the ensemble (Solo, Quartet → solo. Violins, Celli, Strings → section. With a contrabass or many other instruments: sections).

The **Solo emphasis** slider at the top (0 to 1) says how much more a solo is emphasised than a section. It is apart from the strength.

- **0 (where it begins)**: solo and section are drawn alike. The buttons make no difference.
- **The higher it is**: a solo moves more, the shape of each of its notes is clearer, and its vibrato deeper. A solo among sections also steps forward, and the sections give way a little while it plays. A piece of solo players only (a quartet) is expressed more as a whole.
- **Where only sections play**, nothing changes however high the slider is.

Choose the value by ear. It is remembered the next time you open the page.

## Libraries (track by track)

Sample libraries answer controllers differently (in one, half of M changes the sound only a little; in another, E is gentle …). **Measure** a product and a render writes the controller values so that they sound even on it. Every track can have a library of its own.

1. Under [Libraries…] at the top, write a name and **add** it. At first there is only `generic` (no product in particular).
2. **Measuring**: choose an instrument (violin, viola, cello, contrabass) and press [Make the probe MIDI]. A file of 3 minutes 46 seconds (`probe-violin.mid`) is written into that library's folder.
3. In your DAW, set the tempo to 120, play that file with the product's patch for that instrument (a sustain or a legato), and bounce it from the beginning to the end as a WAV file.
4. Put the WAV file into the same folder as `probe-violin.wav` (a name that begins with `probe-violin` will do) and press [Measure]. 44.1 kHz or 48 kHz is enough. A recording of another instrument's probe is refused, since its pitches differ. A table shows how far E moves the volume, how far M changes the volume and the brightness, and how deep V goes. A controller marked "No response" is one the patch does not listen to; its values are written as they were computed.
5. Choose the library **in the track row** (or in the "All tracks" line). It is used from the next render on.

- When **removing**, choose one of two: keep the measurements (to be brought back later under "Bring back" when adding), or delete the data too.
- A track whose library was not measured is written as generic, and the render says so.
- A measurement is of the one patch that was measured. An instrument that was not measured gets the mean of those that were.
- The playback on the page sounds as generic. Check the real sound of a track with a library in your DAW.

## Personal style

The program learns your habits from MIDI files in which you drew E/M/V curves yourself, and renders by them. (The page calls it "My style".)

1. Press [Material folder] and put your MIDI files into the folder that opens (folders inside it are read too). The string tracks must have curves on the numbers the page has for E/M/V. Put in only work you like.
2. **[Learn style (rules)]**: the files are read and your settings made. It measures how high the curve stands and how far it moves for each role, how lively the curves are, how E and M are divided, how deep the vibrato is and how soon it comes. With little material it stays near the general values.
3. Switch **My style** on and it is used from the next render on. Off, the general style draws.
4. With enough material (60 minutes of curves and 5 files, or more) **[Learn style (neural)]** becomes available. It makes a model of your own by teaching the general model further on your curves (the general model stays as it is). It takes about a minute on this computer, and much longer the first time, when the training environment (PyTorch) is fetched. The model is saved only if it does better than the general model on curves of yours that were set aside from the training; otherwise none is made, and you are told so. Ending the program ends the training.
5. Once there is a model of your own, **Neural** can be chosen as the kind. Rules uses only the numbers of step 2; Neural also uses the shape your model draws.

Your curves were drawn for the product you used then, so the style that is learned holds something of that product too.

## Where what you made is kept

In the folder `user/` (it is not in the repository): `user/libraries/<name>/` (the probe MIDI, the recordings, the measurements), `user/personal/material/` (the material), `user/personal/style.json` (your settings), `user/personal/dynamics.onnx` (your model). To keep them elsewhere, name a folder in the environment variable `STRING_EMOTIZER_HOME`.

## The command line

The same work in one command, without the page. First look at the tracks, then render.

### 1. Look at the tracks

```
uv run string-emotizer list song.mid
```

```
song.mid: 5 tracks with notes, 6:33.5, 120 bpm
# name     instrument player notes E (CC11) M (CC1) V (CC21) string?
1 clarinet Viola ?    solo     843 -        -       -        no
2 violinI  1st Violin solo     874 -        -       -        yes
3 violinII 2nd Violin solo     727 -        -       -        yes
4 viola    Viola      solo     613 -        -       -        yes
5 cello    Cello      solo     584 -        -       -        yes
```

This is **what the program takes each track for**. The result depends on it, so put right in the render whatever is wrong here.

- **`#`**: the track's number. A render names tracks by it.
- **`instrument`**: the instrument it is taken for. A `?` means it could not be read from the name and was guessed from the program number or the range. Put it right with `--inst`.
- **`player`**: solo (one player) or section (several), guessed from the names and the ensemble. Put it right with `--solo`, `--section`.
- **`notes`**: how many notes. `32 +4` is 32 notes of music and 4 that are left out of the computation (key switches and the like).
- **`E`, `M`, `V`**: a curve the file has (`curve`), a single starting value (`value`), nothing (`-`).
- **`string?`**: whether it is taken for a string track. A track that says `no` (named as another instrument, or on the drum channel) is not part of `all`.

### 2. Render

```
uv run string-emotizer render song.mid all:EMV
    draws E, M and V of every string track and writes song_emo.mid beside the source. The source is not touched

uv run string-emotizer render song.mid 1:EV 2:EM 3:V aggressive
    draws only E and V of track 1, E and M of track 2, V of track 3, at the strength aggressive (E, M and V all aggressive)

uv run string-emotizer render song.mid all:EMV --em aggressive --v subtle
    E and M at aggressive, the vibrato at subtle: the two said apart

uv run string-emotizer render song.mid all:EMV --inst 5=vc --solo 2 --section 3,4,5 --emphasis 0.5 aggressive
    names the instrument and who is solo and section, and draws with a solo emphasis of 0.5 at the strength aggressive
```

When it is done, it says what it drew with (the strengths, attack and release, the solo emphasis, and for each track its instrument, solo or section, and library).

```
wrote song_emo.mid  (E and M aggressive, V aggressive; attack 0.5, release 0.5; solo emphasis 0.5)
  2  violinI, 1st Violin, solo, generic:  E (CC11): 6519 events, M (CC1): 2798 events, V (CC21): 7956 events
  …
```

### What changes the result

Everything that can be set on the page can be set in the command.

| What | In the command | When left out |
|---|---|---|
| The tracks and attributes to draw (use on the page) | A track number and its attributes, as `1:EV 2:EM`. `all:EMV` is every string track. Written together, a track named by its number is as it is named (`all:EMV 3:V`) | Only the tracks named are computed; the others stay as they came |
| Instrument | `--inst 1=vn1,3=va`. `vn1` 1st violin, `vn2` 2nd violin, `va` viola, `vc` cello, `cb` contrabass | Read from the name, else guessed from the program number and the range (see `list`) |
| Solo / section | `--solo 1,2`, `--section 3,4`. `--solo all` is every track that is rendered | Guessed from the names and the ensemble (see `list`) |
| Tempo | `--bpm 60`. The render computes with that tempo and the file is written at it. In a piece whose tempo changes, every change follows in proportion | The tempo the file says (the first line of `list` shows it) |
| Solo emphasis (0 to 1) | `--emphasis 0.5` | 0: solo and section are drawn alike, and which a track is makes no difference |
| Strength (E, M and V together) | One of `subtle`, `mild`, `normal`, `aggressive`, `extreme`, or a number from 0 to 1 (`0.6`; 1 is extreme, normal is 0.53), written bare. E·M and V both get that strength. `all` makes a file for each of the five strengths (`song_emo_subtle.mid` …) in one go | `normal` |
| Strength (E·M and V apart) | `--em aggressive --v subtle`. Numbers work too (`--em 0.9 --v 0.3`). With one of them given, the other is `normal`. `all` works too: `--v all` makes five files (`song_emo_v-subtle.mid` …), `--em all` five too (`song_emo_em-subtle.mid` …), `--em all --v all` twenty-five (`song_emo_em-subtle_v-mild.mid` …). **It cannot stand beside a strength written bare** (`aggressive --v subtle` would say two things of the vibrato and is refused) | Both `normal` |
| Attack and release (0 to 1) | `--attack 0.8 --release 0.6`. 0 is fast, 1 is slow. Either may be given alone | Both 0.5: as the engine draws |
| freeze | `--freeze 2:M,3:E`: takes part in the computation but keeps what the file had. `--freeze all:M` is every track that is rendered | None |
| Controller numbers | `--cc E=11,M=1,V=21` | E 11, M 1, V 21 |
| Library (track by track) | `--library "Hall Strings"`: every track that is rendered. `--library "1=Hall Strings,3=Other"`: track by track. It must have been added and measured on the page | `generic` |
| Personal style | `--personal rule` or `--personal neural` (one that was learned on the page) | Not used |
| The file to write | `-o out.mid` | `song_emo.mid` beside the source |

- **The instrument** decides the range and the roles of the parts (melody, second voice, pad, bass), and the depth of the vibrato differs by instrument too.
- **A higher solo emphasis** makes a solo track move more and its vibrato deeper. See "Solo and section" above.
- A track that is not named stays as it came and takes no part in the computation (it is not looked at when the other tracks' roles are decided either). Name the string tracks that play together together, to get what the page gives.
- Of a named track, an attribute that is not named is left out of the computation, and what the file had for it is kept. An attribute that is named is drawn anew even where the file has a curve.
- `--contrast` is the older name of `--emphasis` and still works.
- Libraries are added and measured, and a personal style is learned, on the page.
- Written after `run.bat` it is the same, as `run.bat list song.mid`.

## How the curves are drawn

- **Dynamics**: a small neural network, taught on 2,228 string controller curves drawn by composers (MID-FiLD, MIT), draws the shape of each part's curve; an analysis of the ensemble gives each part its role (melody, second voice, pad, bass) and the piece its rise and fall, and with them the height and the width of the curve.
- **Vibrato**: drawn by rules, whose numbers are fitted to what was measured in real string playing (URMP: 45 recordings, each of one player alone): none on very short notes; it comes soon, deepens slowly and eases at the note's end; wider high on the instrument, shallow on the double bass, none on the lowest string played open.
- The grounds, the sources and the licences are in `docs/render-research.md` (in Korean).

## Development

```
uv run pytest                              the Python tests
node --test "web-tests/*.test.js"          the tests of the page's pure parts (with Node)
node tools/dev/page_check.mjs <address> --shot=picture.png --eval="…"    the page in a headless browser
```

The manuals (`docs/manual.html`, `manual.en.html`, `manual.ja.html`) are made from `docs/manual-source/`. Change the words in `ko.html`, `en.html` and `ja.html` there (all three together), and take the pictures anew from the page in each language (the head of `tools/dev/build_manual.py` says the whole way).

```
uv run python tools/dev/build_manual.py files ../temp/manual-work                        the small MIDI files two of the pictures need
node tools/dev/manual_shots.mjs <a server> <a server started without a file> --lang=en   takes the pictures from the page (ko and ja the same way; two test servers)
uv run python tools/dev/build_manual.py                                                  puts the pictures in and makes the three manuals
```

`research/` is the environment for looking at the data and training the models. It is not needed to use the program, only when a personal style's model is trained (uv prepares it then).

## What is needed

- **uv** (https://docs.astral.sh/uv/, Apache-2.0 / MIT), and nothing else. uv fetches Python and the packages the first time the program runs. Without uv, `run.bat` says how to install it.

## Test pieces

`samples/` holds twelve public string pieces as MIDI (public domain or CC0). `samples/SOURCES.md` says where each is from.

## Credits

Directed by incheol-kim, coded with Claude Code.

© 2026 incheol-kim. MIT License (`../LICENSE`). What comes with it from others keeps its own licence, listed in `docs/licenses.md`.
