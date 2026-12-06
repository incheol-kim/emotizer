// Drawing: the ruler, a track row (its notes and the curves in use), an E/M/V view row.
// Every function draws one canvas anew from what it is given; nothing is kept between calls.

import { firstAtOrAfter, tickToX, xToTick } from './geometry.js';

const PAD = 5; // pixels kept free above and below a curve

// The colours the canvases are drawn with are the page's own (style.css has them for the dark
// and the light theme): read from the page, once for each theme.
let read = null;
function colours() {
  const theme = document.documentElement.dataset.theme;
  if (!read || read.theme !== theme) {
    const style = getComputedStyle(document.documentElement);
    const of = (name) => style.getPropertyValue(name).trim();
    read = {
      theme, grid: of('--grid'), gridStrong: of('--grid-strong'), ruler: of('--ruler'), text: of('--ruler-text'),
      aside: of('--note-aside'), ghost: of('--curve-ghost'), noteAlpha: Number(of('--note-alpha')) || 0.55,
      role: Object.fromEntries(['main_melody', 'sub_melody', 'pad', 'bass'].map((role) => [role, of(`--role-${role}`)])),
    };
  }
  return read;
}

// Makes the canvas's pixels fit its box on the screen and returns a context that draws in CSS pixels.
export function fit(canvas) {
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);
  return { ctx, width, height };
}

function barsInView(bars, view, width) {
  const from = xToTick(0, view), to = xToTick(width, view);
  const first = Math.max(0, firstAtOrAfter(bars.map((bar) => [bar.tick]), from) - 1);
  const shown = [];
  for (let i = first; i < bars.length && bars[i].tick <= to; i++) shown.push({ ...bars[i], next: bars[i + 1]?.tick ?? to });
  return shown;
}

function grid(ctx, view, bars, width, height) {
  const { grid: GRID, gridStrong: GRID_STRONG } = colours();
  ctx.lineWidth = 1;
  for (const bar of barsInView(bars, view, width)) {
    if (bar.beat * view.pxPerTick >= 14) { // the beats, when there is room for them
      ctx.strokeStyle = GRID;
      ctx.beginPath();
      for (let tick = bar.tick + bar.beat; tick < bar.next - 1; tick += bar.beat) {
        const x = Math.round(tickToX(tick, view)) + 0.5;
        ctx.moveTo(x, 0); ctx.lineTo(x, height);
      }
      ctx.stroke();
    }
    const x = Math.round(tickToX(bar.tick, view)) + 0.5;
    ctx.strokeStyle = GRID_STRONG;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
  }
}

export function drawRuler(canvas, view, bars) {
  const { ctx, width, height } = fit(canvas);
  const { ruler, gridStrong: GRID_STRONG, text: TEXT } = colours();
  ctx.fillStyle = ruler;
  ctx.fillRect(0, 0, width, height);
  ctx.font = '11px "Segoe UI", sans-serif';
  ctx.textBaseline = 'middle';
  let lastLabel = -100;
  for (const bar of barsInView(bars, view, width)) {
    const x = Math.round(tickToX(bar.tick, view)) + 0.5;
    ctx.strokeStyle = GRID_STRONG;
    ctx.beginPath(); ctx.moveTo(x, height - 9); ctx.lineTo(x, height); ctx.stroke();
    if (x - lastLabel >= 44) { // bar numbers, as many as have room
      ctx.fillStyle = TEXT;
      ctx.fillText(String(bar.number), x + 4, height / 2 - 1);
      lastLabel = x;
    }
  }
}

function valueY(value, height) {
  return height - PAD - (value / 127) * (height - 2 * PAD);
}

const STYLE = {
  E: { width: 2.2, dash: [] },
  M: { width: 1.1, dash: [] },
  V: { width: 1.5, dash: [2, 3] },
};

// A curve as its points joined by lines. After its last point the value stands to `endTick`.
function strokeCurve(ctx, events, attr, color, view, width, height, { alpha = 1, endTick = null, dots = false, thin = 1 } = {}) {
  if (!events.length) return;
  const from = xToTick(0, view), to = xToTick(width, view);
  let i = Math.max(0, firstAtOrAfter(events, from) - 1);
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.strokeStyle = color;
  ctx.lineWidth = STYLE[attr].width * thin;
  ctx.setLineDash(STYLE[attr].dash);
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(tickToX(events[i][0], view), valueY(events[i][1], height));
  const begun = i;
  for (i += 1; i < events.length; i++) {
    ctx.lineTo(tickToX(events[i][0], view), valueY(events[i][1], height));
    if (events[i][0] > to) break;
  }
  if (i >= events.length && endTick !== null && endTick > events[events.length - 1][0]) {
    ctx.lineTo(tickToX(endTick, view), valueY(events[events.length - 1][1], height));
  }
  ctx.stroke();
  const drawn = Math.min(i, events.length - 1) - begun + 1;
  if (dots && drawn > 0 && drawn < width / 7) { // the points themselves, when they stand apart
    ctx.setLineDash([]);
    ctx.fillStyle = color;
    for (let k = begun; k <= Math.min(i, events.length - 1); k++) {
      ctx.beginPath();
      ctx.arc(tickToX(events[k][0], view), valueY(events[k][1], height), 2, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.restore();
}


// A track row: its notes as short lines by pitch, over them the curves that are in use, and along
// the top a band of the roles the last render gave it.
// track: {notes, music, low, high, longest, end}; curves: [{events, attr}]; roles: [[tick, role], ...] or undefined.
// A note that is no music (music[i] false: a key switch, a note that holds the place) is drawn grey
// and thin, at the edge of the row when it lies outside the music's span.
export function drawTrack(canvas, view, bars, track, color, curves, roles) {
  const { ctx, width, height } = fit(canvas);
  grid(ctx, view, bars, width, height);
  if (roles) {
    roles.forEach(([tick, role], place) => {
      const x = Math.max(0, tickToX(tick, view));
      const until = Math.min(width, tickToX(place + 1 < roles.length ? roles[place + 1][0] : track.end, view));
      if (until <= 0 || x >= width || until <= x) return;
      ctx.fillStyle = colours().role[role]; // (the same colours as the legend of the page: style.css)
      ctx.fillRect(x, 0, until - x, 3);
    });
  }
  const from = xToTick(0, view), to = xToTick(width, view);
  const span = track.high - track.low + 1;
  const thick = Math.max(2, Math.min(5, (height - 2 * PAD) / (span + 1)));
  const notes = track.notes;
  for (let i = firstAtOrAfter(notes, from - track.longest); i < notes.length && notes[i][0] <= to; i++) {
    const [tick, length, pitch] = notes[i];
    const music = track.music ? track.music[i] : pitch >= track.low;
    const at = Math.min(Math.max(pitch, track.low), track.high);
    const x = tickToX(tick, view);
    const y = PAD + ((track.high - at) / Math.max(span - 1, 1)) * (height - 2 * PAD - thick);
    ctx.fillStyle = music ? color : colours().aside;
    ctx.globalAlpha = music ? colours().noteAlpha : 0.4; // (a note in a track's colour is paler on white: drawn fuller there)
    ctx.fillRect(x, y, Math.max(1.5, length * view.pxPerTick - 1), music ? thick : Math.max(1.5, thick * 0.6));
  }
  ctx.globalAlpha = 1;
  for (const curve of curves) {
    // thin and faint: in this row the notes are the thing, the curves a reminder of what is in use
    strokeCurve(ctx, curve.events, curve.attr, colours().ghost, view, width, height, { alpha: 0.42, endTick: track.end, thin: 0.55 });
  }
}

// An E/M/V view row. curves: [{events, attr, color, active, endTick}].
export function drawLane(canvas, view, bars, curves) {
  const { ctx, width, height } = fit(canvas);
  grid(ctx, view, bars, width, height);
  ctx.strokeStyle = colours().grid;
  ctx.setLineDash([3, 4]);
  ctx.beginPath();
  for (const value of [0, 64, 127]) {
    const y = Math.round(valueY(value, height)) + 0.5;
    ctx.moveTo(0, y); ctx.lineTo(width, y);
  }
  ctx.stroke();
  ctx.setLineDash([]);
  for (const active of [false, true]) { // what is out of the computation first, pale, under the rest
    for (const curve of curves) {
      if (curve.active !== active) continue;
      strokeCurve(ctx, curve.events, curve.attr, curve.color, view, width, height,
                  { alpha: active ? 1 : 0.28, endTick: curve.endTick, dots: true });
    }
  }
}

export { valueY };
