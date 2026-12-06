"""Tests of what is measured in URMP (urmp.py). They need no dataset: the curves are made here.

    uv run --with pytest python -m pytest test_urmp.py -q
"""

import numpy as np

import urmp


def test_what_is_taken_from_the_archive():
    assert urmp.wanted("Dataset/01_Jupiter_vn_vc/F0s_1_vn_01_Jupiter.txt") == "01_Jupiter_vn_vc/F0s_1_vn_01_Jupiter.txt"
    assert urmp.wanted("Dataset/01_Jupiter_vn_vc/Notes_2_vc_01_Jupiter.txt") == "01_Jupiter_vn_vc/Notes_2_vc_01_Jupiter.txt"
    assert urmp.wanted("Dataset/01_Jupiter_vn_vc/Sco_01_Jupiter_vn_vc.mid") == "01_Jupiter_vn_vc/Sco_01_Jupiter_vn_vc.mid"
    assert urmp.wanted("Dataset/44_K515_vn_vn_va_va_db/AuSep_5_db_44_K515.wav") == "44_K515_vn_vn_va_va_db/AuSep_5_db_44_K515.wav"
    # the other players' notes are taken (small), their recordings are not
    assert urmp.wanted("Dataset/03_Dance_fl_cl/Notes_1_fl_03_Dance.txt")
    assert urmp.wanted("Dataset/03_Dance_fl_cl/AuSep_1_fl_03_Dance.wav") is None


def test_what_is_left_in_the_archive():
    for name in ("Dataset/01_Jupiter_vn_vc/Vid_01_Jupiter_vn_vc.mp4",
                 "Dataset/01_Jupiter_vn_vc/AuMix_01_Jupiter_vn_vc.wav",
                 "Dataset/01_Jupiter_vn_vc/Sco_01_Jupiter_vn_vc.pdf",
                 "Dataset/01_Jupiter_vn_vc/._F0s_1_vn_01_Jupiter.txt",   # what a Mac leaves beside a file
                 "Dataset/._01_Jupiter_vn_vc",
                 "Dataset/.DS_Store",
                 "Dataset/01_Jupiter_vn_vc/"):
        assert urmp.wanted(name) is None, name


def test_a_name_that_leads_out_of_the_folder_is_not_taken():
    for name in ("Dataset/../01_Jupiter_vn_vc/F0s_1_vn_01_Jupiter.txt",
                 "Dataset/01_Jupiter_vn_vc/../../F0s_1_vn_01_Jupiter.txt",
                 "/Dataset/01_Jupiter_vn_vc/F0s_1_vn_01_Jupiter.txt",
                 "Dataset/01_Jupiter_vn_vc/sub/F0s_1_vn_01_Jupiter.txt",
                 "C:/Dataset/01_Jupiter_vn_vc/F0s_1_vn_01_Jupiter.txt",
                 "Dataset\\01_Jupiter_vn_vc\\F0s_1_vn_01_Jupiter.txt"):
        assert urmp.wanted(name) is None, name


def test_a_file_name_says_which_track_of_which_piece_it_is():
    assert urmp.named("F0s_1_vn_01_Jupiter.txt") == ("F0s", 1, "vn")
    assert urmp.named("AuSep_5_db_44_K515.wav") == ("AuSep", 5, "db")
    assert urmp.named("Sco_01_Jupiter_vn_vc.mid") is None
    assert urmp.FAMILY == {"vn": "violin", "va": "viola", "vc": "cello", "db": "bass"}


# --- the vibrato of a note -------------------------------------------------------------------------

HOP = 0.01  # URMP's pitch curves have a value every 10 ms


def curve(seconds, depth=0.0, rate=6.0, delay=0.0, rise=0.0, drift=0.0, noise=0.0, seed=1):
    """A note's pitch in cents from its own pitch: a vibrato of `depth` cents either way that
    begins after `delay` seconds and grows over `rise`, on a pitch that drifts by `drift` cents."""
    t = np.arange(int(round(seconds / HOP))) * HOP
    grown = np.clip((t - delay) / rise, 0, 1) if rise > 0 else (t >= delay).astype(float)
    cents = depth * grown * np.sin(2 * np.pi * rate * (t - delay)) + drift * t / seconds
    return t, cents + np.random.default_rng(seed).normal(0, noise, len(t))


def test_a_steady_vibrato_is_measured():
    t, cents = curve(2.0, depth=25, rate=6.0, noise=1.5)
    found = urmp.vibrato_of(t, cents)
    assert found.has
    assert abs(found.depth - 25) < 3, found.depth
    assert abs(found.rate - 6.0) < 0.3, found.rate
    assert found.delay < 0.12 and found.covered > 0.8


def test_slow_and_fast_and_shallow_and_deep_vibratos_are_measured():
    for depth, rate in ((12, 5.0), (40, 5.5), (18, 7.0), (60, 6.5)):
        t, cents = curve(1.6, depth=depth, rate=rate, noise=1.0, seed=depth)
        found = urmp.vibrato_of(t, cents)
        assert found.has, (depth, rate)
        assert abs(found.depth - depth) < 0.15 * depth + 1.5, (depth, rate, found.depth)
        assert abs(found.rate - rate) < 0.4, (depth, rate, found.rate)


def test_when_a_vibrato_begins_is_measured():
    for delay in (0.3, 0.6, 1.0):
        t, cents = curve(2.5, depth=30, rate=6.0, delay=delay, rise=0.3, noise=1.5, seed=7)
        found = urmp.vibrato_of(t, cents)
        assert found.has
        # (a vibrato that grows is found once it is deep enough to be told from the unrest of a pitch)
        assert delay - 0.05 < found.delay < delay + 0.2, (delay, found.delay)
        assert abs(found.depth - 30) < 4


def test_a_note_without_vibrato_has_none():
    t, cents = curve(2.0, depth=0, drift=15, noise=2.0)
    found = urmp.vibrato_of(t, cents)
    assert not found.has and found.depth == 0 and found.covered == 0


def test_a_slide_into_a_note_is_no_vibrato():
    t, cents = curve(1.2, noise=1.5)
    cents = cents - 150 * np.clip(1 - t / 0.12, 0, 1)  # from a tone and a half below, over 120 ms
    assert not urmp.vibrato_of(t, cents).has


def test_a_single_wobble_is_no_vibrato():
    t, cents = curve(1.5, noise=1.0)
    cents = cents + 30 * np.exp(-((t - 0.7) / 0.04) ** 2)  # one bump
    assert not urmp.vibrato_of(t, cents).has


def test_a_note_too_short_to_tell_has_none():
    t, cents = curve(0.12, depth=30, rate=6.0)
    assert not urmp.vibrato_of(t, cents).has


def test_frames_without_a_pitch_are_bridged_when_they_are_few():
    t, cents = curve(2.0, depth=25, rate=6.0, noise=1.0)
    cents[80:83] = np.nan  # 30 ms that the tracker did not hear
    found = urmp.vibrato_of(t, cents)
    assert found.has and abs(found.depth - 25) < 3


def test_how_deep_a_vibrato_is_along_the_note():
    t, cents = curve(3.0, depth=30, rate=6.0, delay=0.5, rise=0.5, noise=1.0)
    found = urmp.vibrato_of(t, cents)
    at, deep = found.along  # times in the note and the depth there
    early = deep[(at > 0.1) & (at < 0.4)]
    late = deep[(at > 1.5) & (at < 2.8)]
    assert (len(early) == 0 or early.max() < 8) and abs(np.median(late) - 30) < 4


# --- the notes of a track against the score -------------------------------------------------------

def test_played_notes_are_matched_to_the_score_by_their_pitches():
    score = [60, 62, 64, 65, 67, 69, 71, 72]
    played = [60, 62, 64, 65, 67, 69, 71, 72]
    assert urmp.match(score, played) == [(i, i) for i in range(8)]
    # a note of the score that was not annotated, and one that was annotated twice
    assert urmp.match(score, [60, 62, 65, 67, 69, 71, 72]) == [(0, 0), (1, 1), (3, 2), (4, 3), (5, 4), (6, 5), (7, 6)]
    assert urmp.match(score, [60, 62, 64, 64, 65, 67, 69, 71, 72])[-1] == (7, 8)
    # a note played out of tune is still that note
    assert urmp.match([60, 62, 64], [60, 63, 64]) == [(0, 0), (1, 1), (2, 2)]


def test_hertz_as_a_pitch_number():
    assert urmp.pitch_number(440.0) == 69 and urmp.pitch_number(261.63) == 60
    assert abs(urmp.cents_from(445.0, 440.0) - 19.56) < 0.05


# --- a piece as the engine sees it: the score, in the time it was played in -----------------------

def a_piece(folder, tempo_played=100.0, lead=1.2):
    """A piece of two tracks (a violin and a flute) written at 120 beats a minute and played at
    `tempo_played`, beginning `lead` seconds into the recording. Returns the piece."""
    import mido
    at = folder / "01_Test_vn_fl"
    at.mkdir(parents=True)
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    head = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000, time=0),
                           mido.MetaMessage("time_signature", numerator=3, denominator=4, time=0)])
    midi.tracks.append(head)
    rows = {}
    for number, (name, instrument, program, pitches) in enumerate(
            (("Violin", "vn", 40, [67, 69, 71, 72, 74, 76, 78, 79, 81, 83, 84, 86]),
             ("Flute", "fl", 73, [79, 81, 83, 84, 86, 88, 90, 91, 93, 95, 96, 98])), 1):
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=name, time=0),
                                mido.Message("program_change", program=program, channel=number - 1, time=0)])
        for pitch in pitches:  # a beat each, sounding three quarters of it
            track.append(mido.Message("note_on", note=pitch, velocity=80, channel=number - 1, time=0))
            track.append(mido.Message("note_off", note=pitch, velocity=0, channel=number - 1, time=360))
            track.append(mido.Message("note_off", note=pitch, velocity=0, channel=number - 1, time=120))
        midi.tracks.append(track)
        beat = 60 / tempo_played
        onsets = lead + np.arange(len(pitches)) * beat
        onsets[6:] += np.cumsum(np.full(len(pitches) - 6, 0.05))  # slowing down towards the end
        hertz = 440 * 2 ** ((np.array(pitches) - 69) / 12)
        np.savetxt(at / f"Notes_{number}_{instrument}_01_Test.txt", np.column_stack([onsets, hertz, np.full(len(pitches), 0.7 * beat)]), fmt="%.3f")
        frames = np.arange(0, onsets[-1] + 1, 0.01)
        np.savetxt(at / f"F0s_{number}_{instrument}_01_Test.txt", np.column_stack([frames, np.zeros(len(frames))]), fmt="%.3f")
        rows[number] = onsets
    midi.save(at / "Sco_01_Test_vn_fl.mid")
    (piece,) = urmp.pieces(folder)
    return piece, rows


def test_the_score_is_put_into_the_time_it_was_played_in(tmp_path):
    piece, onsets = a_piece(tmp_path)
    seen = urmp.aligned(piece)
    violin = seen.doc.tracks[0]
    assert seen.ids == {1: violin.id, 2: seen.doc.tracks[1].id}
    assert [(i, i) for i in range(12)] == seen.pairs[1]
    # every note of the score begins where it was played (the document's time and the recording's differ by `offset`)
    ticks = np.array([note.tick for note in sorted(violin.notes, key=lambda note: note.tick)])
    assert np.abs(seen.doc.tempo.seconds(ticks) + seen.offset - onsets[1]).max() < 0.03
    # the bars are the score's
    assert seen.doc.time_sigs[0][1:] == (3, 4) and seen.doc.ppq == 480


def test_the_strings_of_a_piece_are_computed_and_the_others_are_not(tmp_path):
    piece, _ = a_piece(tmp_path)
    seen = urmp.aligned(piece)
    violin, flute = (seen.state.tracks[seen.ids[number]] for number in (1, 2))
    assert violin.on and violin.instrument == "vn1" and violin.solo
    assert all(violin.use.values()) and not any(violin.freeze.values())
    assert not flute.on


def test_a_recording_that_is_used_in_two_pieces_counts_once(tmp_path):
    import shutil
    piece, _ = a_piece(tmp_path)
    again = tmp_path / "02_Test_vn_fl"  # the same violin, with another flute
    shutil.copytree(tmp_path / "01_Test_vn_fl", again)
    for path in list(again.iterdir()):
        path.rename(again / path.name.replace("01_Test", "02_Test"))
    notes = again / "Notes_2_fl_02_Test.txt"
    np.savetxt(notes, np.loadtxt(notes) + [0.01, 0, 0], fmt="%.3f")
    found = urmp.pieces(tmp_path)
    assert [len(each.strings) for each in found] == [1, 1]
    different = urmp.different(found)
    assert [(index, track.number) for index, _, track in different] == [(0, 1)]
