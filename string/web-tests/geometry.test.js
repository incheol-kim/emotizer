// The page's pure part: node --test web-tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { atBpm, barLines, bpmOf, chooseTrack, curvesOfRow, firstAtOrAfter, formatClock, onIncremental, pitchSpan, tempoMap, tickToX, trackColor,
         valueAt, xToTick } from '../web/geometry.js';

test('seconds across a tempo change, and back', () => {
  const tempo = tempoMap([[0, 500000], [960, 1000000]], 480); // 120, then 60 at beat 2
  assert.equal(tempo.seconds(0), 0);
  assert.equal(tempo.seconds(960), 1);
  assert.equal(tempo.seconds(1440), 2);
  assert.equal(tempo.ticks(2), 1440);
  assert.equal(tempo.ticks(0.5), 480);
  assert.equal(tempo.seconds(2400), 4); // beyond the last change
});

test('bar lines follow the time signatures', () => {
  const bars = barLines([[0, 4, 4], [3840, 3, 4]], 480, 6720);
  assert.deepEqual(bars.map((bar) => bar.tick), [0, 1920, 3840, 5280, 6720]);
  assert.deepEqual(bars.map((bar) => bar.number), [1, 2, 3, 4, 5]);
  assert.deepEqual(bars[2].beat, 480); // a beat of 3/4 is a quarter
  assert.deepEqual(barLines([[0, 6, 8]], 480, 2880).map((bar) => bar.tick), [0, 1440, 2880]);
});

test('a tick is a place across, and a place is a tick', () => {
  const view = { scrollTick: 960, pxPerTick: 0.05 };
  assert.equal(tickToX(960, view), 0);
  assert.equal(tickToX(2960, view), 100);
  assert.equal(xToTick(100, view), 2960);
});

test('the first event at or after a tick', () => {
  const events = [[0, 1], [10, 2], [20, 3], [30, 4]];
  assert.equal(firstAtOrAfter(events, -5), 0);
  assert.equal(firstAtOrAfter(events, 10), 1);
  assert.equal(firstAtOrAfter(events, 11), 2);
  assert.equal(firstAtOrAfter(events, 99), 4);
  assert.equal(firstAtOrAfter([], 5), 0);
});

test('the value a controller has at a tick: the last event at or before it', () => {
  const events = [[10, 20], [30, 40]];
  assert.equal(valueAt(events, 5), null); // nothing said yet
  assert.equal(valueAt(events, 10), 20);
  assert.equal(valueAt(events, 29), 20);
  assert.equal(valueAt(events, 500), 40);
});

const project = {
  tracks: {
    1: { removed: false, on: true, use: { E: true, M: false, V: true }, freeze: { E: false, M: false, V: true } },
    2: { removed: false, on: false, use: { E: true, M: true, V: true }, freeze: { E: false, M: false, V: false } },
    3: { removed: true, on: true, use: { E: true, M: true, V: true }, freeze: { E: false, M: false, V: false } },
  },
};

test('a row of all tracks shows every track that is not removed, pale where it is out of the computation', () => {
  const row = { all: true, tracks: [], attrs: { E: true, M: true, V: false } };
  assert.deepEqual(curvesOfRow(row, project, ['1', '2', '3']), [
    { id: '1', attr: 'E', active: true, frozen: false },
    { id: '1', attr: 'M', active: false, frozen: false }, // M is not in use on track 1
    { id: '2', attr: 'E', active: false, frozen: false }, // track 2 is off
    { id: '2', attr: 'M', active: false, frozen: false },
  ]);
});

test('a row of chosen tracks shows those, and says what is frozen', () => {
  const row = { all: false, tracks: ['1', '3'], attrs: { E: false, M: false, V: true } };
  assert.deepEqual(curvesOfRow(row, project, ['1', '2', '3']), [{ id: '1', attr: 'V', active: true, frozen: true }]);
});

test('incremental saving adds _001 once', () => {
  assert.equal(onIncremental('song_emo.mid'), 'song_emo_001.mid');
  assert.equal(onIncremental('song_emo_003.mid'), 'song_emo_003.mid');
  assert.equal(onIncremental('song_12.MID'), 'song_12_001.MID');
  assert.equal(onIncremental('take'), 'take_001');
});

test('a clock', () => {
  assert.equal(formatClock(0), '0:00.0');
  assert.equal(formatClock(75.34), '1:15.3');
  assert.equal(formatClock(599.96), '10:00.0');
});

test('the span of a track\'s pitches, never empty', () => {
  assert.deepEqual(pitchSpan([[0, 10, 60, 80], [0, 10, 72, 80]]), [60, 72]);
  assert.deepEqual(pitchSpan([[0, 10, 60, 80]]), [60, 60]);
});

test('every track has a colour, and neighbours differ', () => {
  assert.match(trackColor(1), /^#[0-9a-f]{6}$/);
  assert.notEqual(trackColor(1), trackColor(2));
  assert.equal(trackColor(1), trackColor(13)); // they come round
});

test('a press on a track in a view row: with "all" on it shows the chosen tracks and that one; else it switches the one', () => {
  const attrs = { E: true, M: false, V: false };
  // "all" is on and nothing was chosen before: only the pressed track is shown
  assert.deepEqual(chooseTrack({ all: true, tracks: [], attrs }, '2'), { all: false, tracks: ['2'], attrs });
  // "all" is on over an earlier choice: the earlier choice comes back, with the pressed track added
  assert.deepEqual(chooseTrack({ all: true, tracks: ['1', '3'], attrs }, '2'), { all: false, tracks: ['1', '3', '2'], attrs });
  // ... and a track that was already among them is not switched off by the press
  assert.deepEqual(chooseTrack({ all: true, tracks: ['1', '3'], attrs }, '3'), { all: false, tracks: ['1', '3'], attrs });
  // with "all" off a press switches the track on and off, as ever
  assert.deepEqual(chooseTrack({ all: false, tracks: ['1'], attrs }, '2'), { all: false, tracks: ['1', '2'], attrs });
  assert.deepEqual(chooseTrack({ all: false, tracks: ['1', '2'], attrs }, '1'), { all: false, tracks: ['2'], attrs });
  // the row that was given is left as it was
  const row = { all: true, tracks: ['1'], attrs };
  chooseTrack(row, '2');
  assert.deepEqual(row, { all: true, tracks: ['1'], attrs });
});

// How far two colours stand apart (the contrast ratio of WCAG, 1 to 21).
function contrast(a, b) {
  const light = (hex) => {
    const [r, g, bl] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [high, low] = [light(a), light(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

test('a track has a colour for the dark ground and one for the light, each seen well on its ground', () => {
  const dark = Array.from({ length: 12 }, (_, i) => trackColor(i + 1));
  const light = Array.from({ length: 12 }, (_, i) => trackColor(i + 1, true));
  assert.equal(new Set(dark).size, 12);
  assert.equal(new Set(light).size, 12);
  assert.equal(trackColor(13), dark[0]); // they come round after twelve
  assert.equal(trackColor(13, true), light[0]);
  assert.equal(trackColor(1, false), dark[0]);
  for (const colour of dark) assert.ok(contrast(colour, '#14161a') >= 4.5, `${colour} on the dark ground`);
  // a thin curve on white needs a colour well darker than the ground (3 to 1 is what a drawn line is asked for)
  for (const colour of light) assert.ok(contrast(colour, '#fbfcfe') >= 3.2, `${colour} on the light ground: ${contrast(colour, '#fbfcfe').toFixed(2)}`);
  for (const colour of light) assert.ok(contrast('#ffffff', colour) >= 3.2, `white on ${colour}`); // the number on a track's badge
});

// The same numbers as tests/test_tempo.py: the page and the program must scale a tempo alike.
test('the tempo a file begins with, in beats a minute', () => {
  assert.equal(bpmOf([[0, 500000]]), 120);
  assert.equal(bpmOf([[0, 1000000], [960, 500000]]), 60);
});

test('another tempo scales every change in proportion, in whole microseconds a file can hold', () => {
  assert.deepEqual(atBpm([[0, 500000], [960, 1000000]], 60), [[0, 1000000], [960, 2000000]]);
  assert.deepEqual(atBpm([[0, 500000], [960, 1000000]], 240), [[0, 250000], [960, 500000]]);
  assert.deepEqual(atBpm([[0, 500000]], 97), [[0, 618557]]);
  assert.deepEqual(atBpm([[0, 500000], [480, 5]], 240), [[0, 250000], [480, 3]]); // (a half goes up)
  assert.deepEqual(atBpm([[0, 500000], [480, 16000000]], 60), [[0, 1000000], [480, 16777215]]);
  assert.deepEqual(atBpm([[0, 500000], [480, 1]], 900)[1], [480, 1]);
});

test("the file's own tempo is the file as it is", () => {
  const changes = [[0, 500000], [960, 1000000]];
  assert.equal(atBpm(changes, null), changes);
  assert.equal(atBpm(changes, 120), changes);
  const odd = [[0, 899999]]; // shown as 66.67
  assert.equal(atBpm(odd, 66.67), odd);
});
