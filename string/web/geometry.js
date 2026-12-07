// The page's pure part: time, places, which curves a row shows. No document, no canvas, so that
// it is tested with node --test (web-tests/geometry.test.js).

export const ATTRS = ['E', 'M', 'V'];

// Twelve colours for tracks, chosen to stay apart on a dark ground; they come round after twelve.
// On the light ground the same hues in the same order, darker: a thin curve in a pastel is lost on white.
const COLORS = ['#e0a458', '#6fb1e0', '#8fcf7a', '#e07a9a', '#b79cf0', '#5fd0c0',
                '#e6d163', '#f08a5d', '#7f9cf5', '#c5e06a', '#d68fd6', '#9fb3c8'];
const COLORS_ON_LIGHT = ['#b3700f', '#2478b8', '#3a8a2c', '#c23a66', '#7a4fd0', '#0d8a7b',
                         '#8f7d00', '#cc5119', '#3558d6', '#6a8a0c', '#a844a8', '#5a6f86'];

export function trackColor(number, light = false) {
  const colors = light ? COLORS_ON_LIGHT : COLORS;
  return colors[(number - 1) % colors.length];
}

// The tempo map of a file: changes are [tick, microseconds a quarter note], the first at tick 0.
export function tempoMap(changes, ppq) {
  const at = changes.map(([tick]) => tick);
  const perTick = changes.map(([, tempo]) => tempo / 1e6 / ppq);
  const starts = [0];
  for (let i = 1; i < at.length; i++) starts.push(starts[i - 1] + (at[i] - at[i - 1]) * perTick[i - 1]);
  const stretch = (list, value) => {
    let i = list.length - 1;
    while (i > 0 && list[i] > value) i--;
    return i;
  };
  return {
    seconds(tick) { const i = stretch(at, tick); return starts[i] + (tick - at[i]) * perTick[i]; },
    ticks(seconds) { const i = stretch(starts, seconds); return at[i] + (seconds - starts[i]) / perTick[i]; },
  };
}

// The tempo a file begins with, in beats (quarter notes) a minute; `changes` are [tick, microseconds a quarter note].
export function bpmOf(changes) {
  return 60e6 / changes[0][1];
}

// The changes of tempo when the piece begins at `bpm` beats a minute and not at what the file
// says: every change in the same proportion, in whole microseconds a file can hold (a half goes
// up). null, or the file's own tempo to the hundredth it is shown with: the changes themselves.
// The program does the same sum (tempo.py: TempoMap.at_bpm), so that the page plays and counts
// the seconds as a render computes them and a save writes them.
export function atBpm(changes, bpm) {
  if (bpm === null || bpm === undefined || Math.abs(bpm - bpmOf(changes)) < 0.005) return changes;
  const was = changes[0][1];
  const becomes = Math.floor(60e6 / bpm + 0.5);
  return changes.map(([tick, tempo]) => [tick, Math.min(Math.max(Math.floor((2 * tempo * becomes + was) / (2 * was)), 1), 0xFFFFFF)]);
}

// Where the bars begin: [{tick, number, beat}], the last being the bar line at or after the end.
// timeSigs are [tick, numerator, denominator]; `beat` is the length of the bar's beat in ticks.
export function barLines(timeSigs, ppq, length) {
  const bars = [];
  timeSigs.forEach(([tick, numerator, denominator], place) => {
    const last = place + 1 === timeSigs.length;
    const until = last ? length : timeSigs[place + 1][0];
    const beat = (ppq * 4) / denominator;
    const bar = Math.max(1, Math.round(beat * numerator));
    let at = tick;
    for (; at < until; at += bar) bars.push({ tick: at, number: bars.length + 1, beat });
    if (last) bars.push({ tick: at, number: bars.length + 1, beat });
  });
  return bars;
}

export function tickToX(tick, view) {
  return (tick - view.scrollTick) * view.pxPerTick;
}

export function xToTick(x, view) {
  return view.scrollTick + x / view.pxPerTick;
}

// The index of the first of `events` ([tick, ...], in order) at or after a tick.
export function firstAtOrAfter(events, tick) {
  let low = 0, high = events.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (events[middle][0] < tick) low = middle + 1; else high = middle;
  }
  return low;
}

// The value a controller has at a moment (the last event at or before it), or null before the
// first. The events' places may be ticks or seconds.
export function valueAt(events, at) {
  let low = 0, high = events.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (events[middle][0] <= at) low = middle + 1; else high = middle;
  }
  return low === 0 ? null : events[low - 1][1];
}

// The curves an E/M/V view row shows: [{id, attr, active, frozen}] in the tracks' order.
// A removed track is never shown; a curve is `active` when it is part of the computation
// (its track on and the attribute in use), and drawn pale otherwise.
// A view row after a press on one of its track buttons: the row given is left as it was.
// With "all" on, the press turns "all" off: the tracks chosen before show again, and the pressed
// one with them (one that was already chosen stays chosen). With "all" off it switches the track.
export function chooseTrack(row, id) {
  const chosen = row.tracks.includes(id);
  if (row.all) return { ...row, all: false, tracks: chosen ? [...row.tracks] : [...row.tracks, id] };
  return { ...row, tracks: chosen ? row.tracks.filter((other) => other !== id) : [...row.tracks, id] };
}

export function curvesOfRow(row, project, order) {
  const curves = [];
  for (const id of order) {
    const track = project.tracks[id];
    if (!track || track.removed) continue;
    if (!row.all && !row.tracks.includes(id)) continue;
    for (const attr of ATTRS) {
      if (!row.attrs[attr]) continue;
      curves.push({ id, attr, active: track.on && track.use[attr], frozen: track.freeze[attr] });
    }
  }
  return curves;
}

// The file name when incremental saving is switched on: "_001" is added unless a number is there.
export function onIncremental(name) {
  const found = /\.midi?$/i.exec(name);
  const stem = found ? name.slice(0, found.index) : name;
  const extension = found ? found[0] : '';
  return /_\d{3,}$/.test(stem) ? name : `${stem}_001${extension}`;
}

export function formatClock(seconds) {
  const tenths = Math.round(seconds * 10);
  const minutes = Math.floor(tenths / 600);
  const rest = (tenths - minutes * 600) / 10;
  return `${minutes}:${rest < 10 ? '0' : ''}${rest.toFixed(1)}`;
}

// The lowest and highest pitch of notes ([tick, length, pitch, velocity]).
export function pitchSpan(notes) {
  let low = 127, high = 0;
  for (const note of notes) {
    if (note[2] < low) low = note[2];
    if (note[2] > high) high = note[2];
  }
  return [low, high];
}
