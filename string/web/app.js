// The page: its state, its controls, and when what is drawn anew.
//
// The page holds the MIDI file (base64), the document the server read from it, and the project
// state (which tracks and attributes are in use, frozen, off, removed; the lanes). Toggles change
// the state here; rendering, a change of controller numbers and saving are asked of the server,
// which holds the rules. The server also keeps what the owner made with the program: the
// libraries that were added and measured, and the style of one's own.

import { api, toBase64 } from './api.js';
import { drawLane, drawRuler, drawTrack, valueY } from './draw.js';
import { ATTRS, atBpm, barLines, bpmOf, chooseTrack, curvesOfRow, formatClock, onIncremental, pitchSpan, tempoMap, tickToX, trackColor, valueAt,
         xToTick } from './geometry.js';
import { LANGUAGES, firstLanguage, getLanguage, setLanguage, t } from './i18n.js';
import { Player, USUAL_VOLUME } from './sound.js';
import { initTips, setTip, setTips } from './tips.js';

const $ = (id) => document.getElementById(id);
const light = () => document.documentElement.dataset.theme === 'light'; // the theme of the page: dark or light
const LABELS = { vn1: '1st Violin', vn2: '2nd Violin', va: 'Viola', vc: 'Cello', cb: 'Contrabass' };
// What each instrument plays, lowest and highest (as render/features.py has them): a note outside
// is a key switch, not music.
const LOWEST = { vn1: 55, vn2: 55, va: 48, vc: 36, cb: 23 };
const HIGHEST = { vn1: 108, vn2: 108, va: 100, vc: 96, cb: 86 };
const familyName = (family) => t(`family.${family}`); // 'violin' as the page's language says it
const GENERIC = 'generic';

const S = {
  file: null, // {name, folder, source, midi}
  doc: null,
  project: null,
  tempo: null,
  bars: [],
  shapes: {}, // per track id: what drawing needs of its notes
  roles: {}, // per track id: the roles the last render gave it, [[tick, role], ...]
  view: { pxPerTick: 0.05, scrollTick: 0 },
  rows: [], // the E/M/V view rows: {all, tracks: [ids], attrs: {E, M, V}}
  playTick: 0,
  busy: false,
  downloads: '',
  libraries: { libraries: [], kept: [] }, // the libraries the owner added, and those put aside with their data
  personal: null, // the style of one's own, as the server says it stands
};
const player = new Player();
// For looking at the page from outside (tools/dev/page_check): the state, the player, and opening
// a file of this computer by its path.
window.emotizer = { S, player, api, openPath: async (path) => take(await api.open({ path })) };

// --- saying things ---------------------------------------------------------------------------------

function say(text, kind = '') {
  const box = $('message');
  box.textContent = text;
  box.className = kind;
}

function fail(error) {
  say(error.message || String(error), 'bad');
}

async function busy(what, work) {
  if (S.busy) return;
  S.busy = true;
  for (const id of ['render', 'save', 'open']) $(id).disabled = true;
  say(what);
  try {
    await work();
  } catch (error) {
    fail(error);
  } finally {
    S.busy = false;
    for (const id of ['render', 'save', 'open']) $(id).disabled = false;
  }
}

// --- opening ---------------------------------------------------------------------------------------

function take(opened) {
  pausePlaying();
  S.file = { name: opened.name, folder: opened.folder, source: opened.source, midi: opened.midi };
  S.doc = opened.doc;
  S.project = opened.state;
  // What is set in the page stays as it is when another file is opened.
  S.project.solo_contrast = Number($('solo-contrast').value);
  for (const name of ENVELOPE) S.project[name] = Number($(name).value);
  for (const id of Object.keys(STRENGTH)) S.project[STRENGTH[id]] = Number($(id).value);
  S.project.personal = personalChoice();
  S.tempo = tempoMap(atBpm(S.doc.tempo, S.project.bpm), S.doc.ppq);
  showBpm();
  S.bars = barLines(S.doc.timeSigs, S.doc.ppq, S.doc.length);
  S.shapes = {};
  for (const track of S.doc.tracks) S.shapes[track.id] = shapeOf(track);
  S.rows = ATTRS.map((attr) => ({ all: true, tracks: [], attrs: { E: attr === 'E', M: attr === 'M', V: attr === 'V' } }));
  S.roles = {};
  $('role-legend').hidden = true;
  S.playTick = 0;
  delete $('file-name').dataset.i18n; // (from now on it shows the file's name, in no language)
  $('file-name').textContent = opened.name;
  $('file-name').classList.remove('dim');
  $('save-name').value = $('incremental').checked ? onIncremental(opened.saveName) : opened.saveName;
  $('save-folder').value = opened.folder || localStorage.getItem('string-emotizer.folder') || S.downloads;
  document.title = `${opened.name} · String Emotizer`;
  refreshNumbers();
  build();
  zoomFit();
  const frozen = Object.values(S.project.tracks).some((track) => ATTRS.some((a) => track.freeze[a]));
  const noMusic = Object.values(S.shapes).reduce((count, shape) => count + shape.music.filter((is) => !is).length, 0);
  say(t('opened', { name: opened.name, tracks: S.doc.tracks.length, clock: formatClock(S.doc.seconds) })
      + (noMusic ? t('opened.aside', { count: noMusic }) : '') + (frozen ? t('opened.frozen') : ''), 'good');
}

// Whether each note of a track is music for its instrument: not one the server set aside (a key
// switch far from the music, a note that holds the place at the beginning: string_emotizer/notes.py),
// not outside the instrument's range, not without length. What is no music is in the file and is
// saved, but nothing is computed from it, it is not played, and it is drawn grey.
function musicOf(track) {
  const instrument = S.project.tracks[track.id].instrument;
  const aside = new Set(track.aside);
  return track.notes.map((note, place) => !aside.has(place) && note[1] > 0
    && note[2] >= LOWEST[instrument] && note[2] <= HIGHEST[instrument]);
}

// What drawing needs of a track's notes: which are music, the span of pitches of those, the
// longest note and where the music ends.
function shapeOf(track) {
  const music = musicOf(track);
  const played = track.notes.filter((note, place) => music[place]);
  const [low, high] = pitchSpan(played.length ? played : track.notes);
  return {
    notes: track.notes, music, low, high,
    longest: track.notes.reduce((most, note) => Math.max(most, note[1]), 0),
    end: (played.length ? played : track.notes).reduce((most, note) => Math.max(most, note[0] + note[1]), 0),
  };
}

// A change the playing must hear at once (a track switched, an instrument chosen): it begins again where it is.
function replay() {
  if (player.playing) startPlaying(player.tick());
}

async function openFile(file) {
  await busy(t('opening', { name: file.name }), async () => {
    take(await api.open({ name: file.name, midi: toBase64(await file.arrayBuffer()) }));
  });
}

// --- building the rows ------------------------------------------------------------------------------

function element(tag, className, text) {
  const made = document.createElement(tag);
  if (className) made.className = className;
  if (text !== undefined) made.textContent = text;
  return made;
}

function shownTracks() {
  return S.doc.tracks.filter((track) => !S.project.tracks[track.id].removed);
}

function build() {
  buildTracks();
  buildLanes();
  drawAll();
}

function buildTracks() {
  const box = $('tracks');
  box.replaceChildren();
  for (const track of shownTracks()) {
    const state = S.project.tracks[track.id];
    const row = element('div', 'track row');
    row.dataset.id = track.id;
    const left = element('div', 'left');
    const title = element('div', 'title');
    const number = element('span', 'number', String(track.number));
    number.style.background = trackColor(track.number, light());
    const name = element('span', 'name', track.name || t('noname'));
    setTip(name, track.name);
    const select = element('select');
    for (const [value, label] of Object.entries(LABELS)) {
      const option = element('option', '', label);
      option.value = value;
      select.append(option);
    }
    select.value = state.instrument;
    setTip(select, t('tip.instrument'));
    select.addEventListener('change', () => {
      state.instrument = select.value;
      state.guessed = false;
      S.shapes[track.id] = shapeOf(track);
      refreshTrack(row, track);
      replay();
    });
    const solo = element('button', 'pill solo');
    solo.addEventListener('click', () => {
      state.solo = !state.solo;
      refreshTrack(row, track);
      if (player.sound === 'soundfont') replay(); // with the SoundFont a player and a section are other samples
    });
    title.append(number, name, select, solo);

    const toggles = element('div', 'toggles');
    const on = element('button', 'pill onoff', 'on');
    setTip(on, t('tip.on'));
    on.addEventListener('click', () => { state.on = !state.on; refreshTrack(row, track); drawLanes(); replay(); });
    toggles.append(on, element('span', 'label', 'use'));
    for (const a of ATTRS) {
      const use = element('button', 'pill use', a);
      use.dataset.a = a;
      setTip(use, t('tip.use', { a }));
      use.addEventListener('click', () => { state.use[a] = !state.use[a]; refreshTrack(row, track); drawLanes(); });
      toggles.append(use);
    }
    toggles.append(element('span', 'label', 'freeze'));
    for (const a of ATTRS) {
      const freeze = element('button', 'pill freeze', a);
      freeze.dataset.a = a;
      setTip(freeze, t('tip.freeze', { a }));
      freeze.addEventListener('click', () => { state.freeze[a] = !state.freeze[a]; refreshTrack(row, track); drawLanes(); });
      toggles.append(freeze);
    }
    const library = element('select', 'library');
    fillLibraries(library, state.library);
    library.addEventListener('change', () => { state.library = library.value; refreshTrack(row, track); });
    toggles.append(library);
    left.append(title, toggles);
    const right = element('div', 'right');
    right.append(element('canvas'));
    row.append(left, right);
    box.append(row);
    refreshTrack(row, track);
  }
}

// The pills above the track rows: an attribute's use or freeze for every track that is on, at once.
// A pill is lit when all of them have it; a press sets all of them to the other.
function everyTrackOn() {
  return S.project ? Object.values(S.project.tracks).filter((track) => track.on && !track.removed) : [];
}

function refreshAllTracks() {
  const tracks = everyTrackOn();
  for (const pill of $('all-tracks').querySelectorAll('.pill')) {
    const kind = pill.classList.contains('use') ? 'use' : 'freeze';
    pill.classList.toggle('on', tracks.length > 0 && tracks.every((track) => track[kind][pill.dataset.a]));
    pill.disabled = tracks.length === 0;
  }
  // The library of all of them, when it is one; else "several".
  const named = new Set(tracks.map((track) => track.library));
  fillLibraries($('all-library'), named.size === 1 ? [...named][0] : '', named.size > 1 ? t('library.several') : t('library.word'));
  $('all-library').disabled = tracks.length === 0;
}

// The libraries to choose from, in a select: generic and those the owner added. `none` is the
// text of a first choice that is no library (the select for all tracks, when they differ).
function fillLibraries(select, chosen, none) {
  select.replaceChildren();
  const add = (value, label) => {
    const option = element('option', '', label);
    option.value = value;
    select.append(option);
    return option;
  };
  if (none !== undefined && chosen === '') add('', none).hidden = true;
  add(GENERIC, GENERIC);
  for (const library of S.libraries.libraries) {
    add(library.name, Object.keys(library.measured).length ? library.name : t('library.unmeasured', { name: library.name }));
  }
  select.value = chosen;
  select.classList.toggle('other', chosen !== GENERIC && chosen !== '');
}

$('all-library').addEventListener('change', () => {
  if (!$('all-library').value) return;
  for (const track of everyTrackOn()) track.library = $('all-library').value;
  for (const row of $('tracks').querySelectorAll('.track.row')) {
    refreshTrack(row, S.doc.tracks.find((track) => track.id === row.dataset.id));
  }
});

for (const pill of $('all-tracks').querySelectorAll('.pill')) {
  pill.addEventListener('click', () => {
    const kind = pill.classList.contains('use') ? 'use' : 'freeze';
    const tracks = everyTrackOn();
    const to = !tracks.every((track) => track[kind][pill.dataset.a]);
    for (const track of tracks) track[kind][pill.dataset.a] = to;
    for (const row of $('tracks').querySelectorAll('.track.row')) {
      refreshTrack(row, S.doc.tracks.find((track) => track.id === row.dataset.id));
    }
    drawLanes();
  });
}

function refreshTrack(row, track) {
  const state = S.project.tracks[track.id];
  row.classList.toggle('off', !state.on);
  row.querySelector('.onoff').classList.toggle('on', state.on);
  const select = row.querySelector('select');
  select.classList.toggle('guessed', state.guessed);
  setTip(select, state.guessed ? t('tip.instrument.guessed') : t('tip.instrument'));
  for (const pill of row.querySelectorAll('.use')) pill.classList.toggle('on', state.use[pill.dataset.a]);
  for (const pill of row.querySelectorAll('.freeze')) pill.classList.toggle('on', state.freeze[pill.dataset.a]);
  const solo = row.querySelector('.solo');
  solo.textContent = state.solo ? t('solo') : t('section');
  solo.classList.toggle('on', state.solo);
  setTip(solo, state.solo ? t('tip.solo') : t('tip.section'));
  const library = row.querySelector('select.library');
  library.value = state.library;
  library.classList.toggle('other', state.library !== GENERIC);
  setTip(library, t('tip.track.library'));
  refreshAllTracks();
  drawTrackRow(row, track);
}

function buildLanes() {
  const box = $('lanes');
  box.replaceChildren();
  S.rows.forEach((spec, place) => {
    const row = element('div', 'lane row');
    const left = element('div', 'left');
    const tracks = element('div', 'line');
    const all = element('button', 'chip all', t('all'));
    setTip(all, t('tip.all'));
    all.addEventListener('click', () => { spec.all = !spec.all; buildLanes(); drawLanes(); });
    all.classList.toggle('on', spec.all);
    tracks.append(all);
    for (const track of shownTracks()) {
      const chip = element('button', 'chip track', String(track.number));
      const chosen = spec.tracks.includes(track.id);
      setTip(chip, spec.all ? t('tip.chip.all', { name: track.name || t('noname') }) : track.name);
      chip.classList.toggle('on', chosen && !spec.all);
      chip.classList.toggle('kept', chosen && spec.all); // chosen before "all" was switched on: it comes back with a press
      if (chosen && !spec.all) chip.style.background = trackColor(track.number, light());
      else if (chosen) chip.style.borderColor = trackColor(track.number, light());
      chip.addEventListener('click', () => {
        Object.assign(spec, chooseTrack(spec, track.id));
        buildLanes();
        drawLanes();
      });
      tracks.append(chip);
    }
    const remove = element('button', 'remove', '−');
    setTip(remove, t('tip.lane.remove'));
    remove.addEventListener('click', () => { S.rows.splice(place, 1); buildLanes(); drawLanes(); });
    tracks.append(remove);
    const attrs = element('div', 'line');
    for (const a of ATTRS) {
      const chip = element('button', 'chip attr', a);
      chip.classList.toggle('on', spec.attrs[a]);
      chip.addEventListener('click', () => { spec.attrs[a] = !spec.attrs[a]; buildLanes(); drawLanes(); });
      attrs.append(chip);
    }
    attrs.append(element('span', 'dim', t('lane.legend')));
    left.append(tracks, attrs);
    const right = element('div', 'right');
    const canvas = element('canvas');
    canvas.addEventListener('mousemove', (event) => tip(event, canvas, spec));
    canvas.addEventListener('mouseleave', () => { $('tip').hidden = true; });
    right.append(canvas);
    row.append(left, right);
    box.append(row);
  });
}

// --- drawing ---------------------------------------------------------------------------------------

function drawTrackRow(row, track) {
  const state = S.project.tracks[track.id];
  const curves = ATTRS.filter((a) => state.use[a])
    .map((a) => ({ attr: a, events: S.project.lanes[track.id][a].events }));
  drawTrack(row.querySelector('canvas'), S.view, S.bars, S.shapes[track.id], trackColor(track.number, light()), curves,
            state.on ? S.roles[track.id] : undefined);
}

function curvesFor(spec) {
  const order = S.doc.tracks.map((track) => track.id);
  const number = Object.fromEntries(S.doc.tracks.map((track) => [track.id, track]));
  return curvesOfRow(spec, S.project, order).map((curve) => ({
    ...curve,
    events: S.project.lanes[curve.id][curve.attr].events,
    color: trackColor(number[curve.id].number, light()),
    endTick: S.shapes[curve.id].end,
    track: number[curve.id],
  }));
}

function drawLanes() {
  if (!S.doc) return;
  const rows = $('lanes').querySelectorAll('.lane.row');
  S.rows.forEach((spec, place) => drawLane(rows[place].querySelector('canvas'), S.view, S.bars, curvesFor(spec)));
}

function drawAll() {
  drawRuler($('ruler'), S.view, S.bars);
  if (!S.doc) return;
  for (const row of $('tracks').querySelectorAll('.track.row')) {
    drawTrackRow(row, S.doc.tracks.find((track) => track.id === row.dataset.id));
  }
  drawLanes();
  placePlayhead();
}

function tip(event, canvas, spec) {
  // Which curve is under the pointer: the nearest within a few pixels.
  const box = canvas.getBoundingClientRect();
  const tick = xToTick(event.clientX - box.left, S.view);
  let best = null;
  for (const curve of curvesFor(spec)) {
    const value = valueAt(curve.events, tick);
    if (value === null) continue;
    const distance = Math.abs(valueY(value, box.height) - (event.clientY - box.top));
    if (distance < 9 && (!best || distance < best.distance)) best = { distance, curve, value };
  }
  const box2 = $('tip');
  box2.hidden = !best;
  if (!best) return;
  const { curve, value } = best;
  box2.textContent = `${curve.track.number} · ${curve.track.name || t('noname')} · ${curve.attr} = ${value}`
    + (curve.frozen ? ' · freeze' : '') + (curve.active ? '' : t('readout.out'));
  box2.style.left = `${event.clientX + 12}px`;
  box2.style.top = `${event.clientY + 12}px`;
}

// --- across: scrolling and zooming ------------------------------------------------------------------

function rightWidth() {
  return $('ruler').clientWidth;
}

function lengthTicks() {
  return S.doc ? S.doc.length + S.doc.ppq * 2 : 1920 * 8;
}

function syncScroll() {
  $('hscroll-inner').style.width = `${Math.round(lengthTicks() * S.view.pxPerTick)}px`;
  $('hscroll').scrollLeft = S.view.scrollTick * S.view.pxPerTick;
}

function zoomTo(pxPerTick, aroundX = rightWidth() / 2) {
  const fit = rightWidth() / lengthTicks();
  const tick = xToTick(aroundX, S.view);
  S.view.pxPerTick = Math.min(Math.max(pxPerTick, fit / 2), 0.9);
  S.view.scrollTick = Math.max(0, tick - aroundX / S.view.pxPerTick);
  syncScroll();
  drawAll();
}

function zoomFit() {
  S.view.scrollTick = 0;
  S.view.pxPerTick = rightWidth() / lengthTicks();
  syncScroll();
  drawAll();
}

$('hscroll').addEventListener('scroll', () => {
  S.view.scrollTick = $('hscroll').scrollLeft / S.view.pxPerTick;
  drawAll();
});

$('stage').addEventListener('wheel', (event) => {
  if (event.ctrlKey) { // zoom about the pointer
    event.preventDefault();
    const x = event.clientX - $('ruler').getBoundingClientRect().left;
    zoomTo(S.view.pxPerTick * (event.deltaY < 0 ? 1.25 : 0.8), Math.max(0, x));
  } else if (event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
    event.preventDefault();
    $('hscroll').scrollLeft += event.shiftKey ? event.deltaY : event.deltaX;
  }
}, { passive: false });

$('zoom-in').addEventListener('click', () => zoomTo(S.view.pxPerTick * 1.5));
$('zoom-out').addEventListener('click', () => zoomTo(S.view.pxPerTick / 1.5));
$('zoom-fit').addEventListener('click', zoomFit);
new ResizeObserver(() => { syncScroll(); drawAll(); }).observe($('stage'));

// The line between the track rows and the view rows is dragged to give one more room.
$('divider').addEventListener('pointerdown', (down) => {
  const tracks = $('tracks');
  const start = tracks.getBoundingClientRect().height;
  const move = (event) => {
    tracks.style.maxHeight = 'none';
    tracks.style.flex = `0 0 ${Math.max(40, start + event.clientY - down.clientY)}px`;
  };
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', up);
});

// --- the controls -----------------------------------------------------------------------------------

function refreshNumbers() {
  for (const a of ATTRS) {
    $(`cc-${a}`).value = S.project.cc[a];
    $(`cc-${a}`).classList.remove('bad');
  }
}

for (const a of ATTRS) {
  $(`cc-${a}`).addEventListener('change', () => {
    if (!S.project) return;
    if (S.busy) { refreshNumbers(); return; } // a render or a save is on its way: the number stays as it was
    const cc = Object.fromEntries(ATTRS.map((b) => [b, Number($(`cc-${b}`).value)]));
    busy(t('cc.changing'), async () => {
      try {
        if (ATTRS.some((b) => !Number.isInteger(cc[b]))) throw new Error(t('cc.integer'));
        const { state } = await api.cc(S.file.midi, S.project, cc);
        S.project = state;
        refreshNumbers();
        build();
        replay();
        const special = [7, 10, 64, 0, 32, 6].includes(cc[a]) ? t(`cc.use.${cc[a]}`) : null; // numbers that have a use of their own
        say(special ? t('cc.special', { number: cc[a], use: special }) : t('cc.saved', { a, number: cc[a] }), special ? 'bad' : '');
      } catch (error) {
        $(`cc-${a}`).classList.add('bad');
        throw error;
      }
    });
  });
}

// A strength: a number from 0 to 1 (extreme). Five of them have names, which stand under the
// slider where each is; the server says which they are (/api/status), so that they are written
// in one place. A slider that stands at a name is that strength.
const STRENGTH = { intensity: 'intensity', 'intensity-v': 'vibrato_intensity' }; // the control, and what it sets in the project
let strengths = {}; // name -> number
function strengthSaid(value) {
  const name = Object.keys(strengths).find((one) => Math.abs(strengths[one] - value) < 1e-9);
  return name || String(value);
}
function showStrength(id) {
  const value = Number($(id).value);
  $(`${id}-value`).textContent = value.toFixed(2);
  for (const point of $(`${id}-points`).children) point.classList.toggle('on', Math.abs(Number(point.dataset.value) - value) < 1e-9);
  if (S.project) S.project[STRENGTH[id]] = value;
}
function setStrength(id, value) {
  $(id).value = String(value);
  showStrength(id);
}
// (the browser remembers a strength that was set, as it does the other sliders)
const keepStrength = (id) => localStorage.setItem(`string-emotizer.${id}`, $(id).value);
function buildStrengths(named) {
  strengths = named;
  const names = Object.keys(named);
  for (const id of Object.keys(STRENGTH)) {
    $(`${id}-points`).replaceChildren(...names.map((name, place) => {
      const point = document.createElement('button');
      point.type = 'button';
      point.className = place === names.length - 1 ? 'point last' : 'point';
      point.textContent = name;
      point.dataset.name = name;
      point.dataset.value = String(named[name]);
      point.style.setProperty('--at', String(named[name]));
      point.addEventListener('click', (event) => {
        event.preventDefault(); // (it stands inside the control's label: the press is its own)
        setStrength(id, named[name]);
        keepStrength(id);
      });
      return point;
    }));
    showStrength(id);
  }
}
for (const id of Object.keys(STRENGTH)) {
  $(id).addEventListener('input', () => {
    showStrength(id);
    keepStrength(id);
  });
}

// How differently a solo player is drawn from a section: 0 (no difference) to 1.
function showContrast() {
  const value = Number($('solo-contrast').value);
  $('solo-contrast-value').textContent = value ? value.toFixed(2) : '0';
  if (S.project) S.project.solo_contrast = value;
}
$('solo-contrast').addEventListener('input', () => {
  showContrast();
  localStorage.setItem('string-emotizer.contrast', $('solo-contrast').value);
});

// The tempo, in beats a minute at the start of the piece: the file's own until it is changed in
// the field (S.project.bpm; null: the file's own). The file's changes of tempo follow in
// proportion. The page's clock and its playing go by it at once; the curves are drawn for it at
// the next render (the engine draws by what a note's length is in seconds), and a save writes it.
const BPM = [5, 999];
const bpmSaid = (bpm) => String(Math.round(bpm * 100) / 100);
function showBpm() {
  $('bpm').disabled = false;
  $('bpm').value = bpmSaid(S.project.bpm ?? bpmOf(S.doc.tempo));
  $('bpm').classList.toggle('changed', S.project.bpm !== null);
}
function setBpm(bpm) {
  const own = bpmOf(S.doc.tempo);
  S.project.bpm = bpm !== null && Math.abs(bpm - own) >= 0.005 ? bpm : null; // (the file's own, as it is shown: the file as it is)
  S.tempo = tempoMap(atBpm(S.doc.tempo, S.project.bpm), S.doc.ppq);
  showBpm();
  placePlayhead();
  replay();
  const clock = formatClock(S.tempo.seconds(S.doc.length));
  say(S.project.bpm === null ? t('bpm.file', { bpm: bpmSaid(own), clock })
    : t('bpm.set', { bpm: bpmSaid(S.project.bpm), file: bpmSaid(own), clock }), 'good');
}
$('bpm').addEventListener('change', () => {
  if (!S.project) return;
  const written = $('bpm').value.trim();
  if (written === '') return setBpm(null); // (emptied: back to what the file says)
  const bpm = Number(written);
  if (!(bpm >= BPM[0] && bpm <= BPM[1])) {
    showBpm();
    return say(t('bpm.range', { low: BPM[0], high: BPM[1] }), 'bad');
  }
  setBpm(bpm);
});

// How the notes are begun and ended: 0 (fast) to 1 (slow); in the middle as the engine draws them.
const ENVELOPE = ['attack', 'release'];
const MIDDLE = 0.5;
function showEnvelope() {
  for (const name of ENVELOPE) {
    const value = Number($(name).value);
    $(`${name}-value`).textContent = String(value);
    $(`${name}-value`).classList.toggle('middle', value === MIDDLE);
    if (S.project) S.project[name] = value;
  }
}
for (const name of ENVELOPE) {
  $(name).addEventListener('input', () => {
    showEnvelope();
    localStorage.setItem(`string-emotizer.${name}`, $(name).value);
  });
  // (the middle is where nothing is changed: a double click goes back to it)
  $(name).addEventListener('dblclick', () => {
    $(name).value = String(MIDDLE);
    $(name).dispatchEvent(new Event('input'));
  });
}

function ccNow() {
  return S.project ? S.project.cc : Object.fromEntries(ATTRS.map((a) => [a, Number($(`cc-${a}`).value)]));
}

$('render').addEventListener('click', () => {
  if (!S.project) return say(t('open.first'), 'bad');
  busy(t('rendering'), async () => {
    const began = performance.now();
    const { lanes, nothing, engine, roles, personal, unmeasured } = await api.render(S.file.midi, S.project);
    S.project.lanes = lanes;
    S.roles = roles;
    $('role-legend').hidden = Object.keys(roles).length === 0;
    drawAll();
    replay();
    const frozen = Object.values(S.project.tracks)
      .filter((track) => track.on && !track.removed).reduce((n, track) => n + ATTRS.filter((a) => track.freeze[a]).length, 0);
    say(nothing ? t('render.nothing')
      : t('render.done', { intensity: strengthSaid(S.project.intensity), vibrato: strengthSaid(S.project.vibrato_intensity), seconds: ((performance.now() - began) / 1000).toFixed(1),
                           bpm: S.project.bpm === null ? '' : t('render.bpm', { bpm: bpmSaid(S.project.bpm) }),
                           envelope: ENVELOPE.some((name) => S.project[name] !== MIDDLE)
                             ? t('render.envelope', { attack: S.project.attack, release: S.project.release }) : '',
                           contrast: S.project.solo_contrast ? t('render.contrast', { value: S.project.solo_contrast }) : '' })
        + (personal === 'off' ? '' : t(`render.personal.${personal}`))
        + (S.project.personal !== 'off' && personal === 'off' ? t('render.personal.none') : '')
        + (S.project.personal === 'neural' && personal === 'rule' ? t('render.personal.nomodel') : '')
        + (unmeasured.length ? t('render.unmeasured', { names: unmeasured.join(', ') }) : '')
        + (frozen ? t('render.frozen', { count: frozen }) : '')
        + (engine === 'stand-in' ? t('render.standin') : ''), nothing ? 'bad' : 'good');
  });
});

$('incremental').addEventListener('change', () => {
  if ($('incremental').checked && $('save-name').value.trim()) $('save-name').value = onIncremental($('save-name').value.trim());
});

$('save').addEventListener('click', () => {
  if (!S.project) return say(t('open.first'), 'bad');
  busy(t('saving'), async () => {
    const saved = await api.save({
      midi: S.file.midi, state: S.project, folder: $('save-folder').value, name: $('save-name').value,
      incremental: $('incremental').checked, source: S.file.source,
    });
    $('save-name').value = saved.next;
    localStorage.setItem('string-emotizer.folder', $('save-folder').value);
    say(t('saved', { path: saved.path }), 'good');
  });
});

$('open').addEventListener('click', () => $('file').click());
$('file').addEventListener('change', () => { if ($('file').files[0]) openFile($('file').files[0]); $('file').value = ''; });
window.addEventListener('dragover', (event) => { event.preventDefault(); $('drop-hint').hidden = false; });
window.addEventListener('dragleave', (event) => { if (!event.relatedTarget) $('drop-hint').hidden = true; });
window.addEventListener('drop', (event) => {
  event.preventDefault();
  $('drop-hint').hidden = true;
  const file = event.dataTransfer.files[0];
  if (file) openFile(file);
});

// Tracks taken out of the work and brought back.
$('manage').addEventListener('click', () => {
  const panel = $('manage-panel');
  if (!panel.hidden || !S.doc) { panel.hidden = true; return; }
  const at = $('manage').getBoundingClientRect();
  panel.style.left = `${at.left}px`;
  panel.style.top = `${at.bottom + 4}px`;
  panel.replaceChildren(element('p', '', t('manage.intro')));
  for (const track of S.doc.tracks) {
    const state = S.project.tracks[track.id];
    const item = element('label', `item${state.removed ? ' removed' : ''}`);
    const box = element('input');
    box.type = 'checkbox';
    box.checked = !state.removed;
    box.addEventListener('change', () => {
      state.removed = !box.checked;
      item.classList.toggle('removed', state.removed);
      for (const row of S.rows) row.tracks = row.tracks.filter((id) => !S.project.tracks[id].removed);
      build();
      replay();
    });
    const number = element('span', 'number', String(track.number));
    number.style.background = trackColor(track.number, light());
    item.append(box, number, element('span', 'name', track.name || t('noname')), element('span', 'dim', LABELS[state.instrument]));
    panel.append(item);
  }
  panel.hidden = false;
});
window.addEventListener('pointerdown', (event) => {
  if (!$('manage-panel').hidden && !$('manage-panel').contains(event.target) && event.target !== $('manage')) $('manage-panel').hidden = true;
});

$('add-lane').addEventListener('click', () => {
  if (!S.doc) return;
  S.rows.push({ all: true, tracks: [], attrs: { E: true, M: true, V: true } });
  buildLanes();
  drawLanes();
  $('lanes').scrollTop = $('lanes').scrollHeight;
});

// --- playing ----------------------------------------------------------------------------------------

function placePlayhead() {
  const line = $('playhead');
  const x = tickToX(S.playTick, S.view);
  const shown = S.doc && x >= 0 && x <= rightWidth();
  line.style.display = shown ? 'block' : 'none';
  if (shown) line.style.left = `${$('ruler').getBoundingClientRect().left - $('stage').getBoundingClientRect().left + x}px`;
  $('clock').textContent = formatClock(S.tempo ? S.tempo.seconds(S.playTick) : 0);
}

let animating = false; // one loop moves the playhead, however often the playing begins again

function frame() {
  if (!player.playing) { animating = false; return; }
  S.playTick = player.tick();
  const x = tickToX(S.playTick, S.view);
  if (x > rightWidth() - 20 || x < 0) { // the view follows the playing, as far as there is piece to show
    const most = Math.max(0, lengthTicks() - rightWidth() / S.view.pxPerTick);
    const to = Math.min(most, Math.max(0, S.playTick - 40 / S.view.pxPerTick));
    if (Math.abs(to - S.view.scrollTick) > 1) {
      S.view.scrollTick = to;
      syncScroll();
      drawAll();
    }
  }
  placePlayhead();
  requestAnimationFrame(frame);
}

let starts = 0; // counts the starts and the pauses: a start that had to wait knows by it whether it is still wanted

// Begins to play. With the SoundFont the samples the tracks need are made ready first (the first
// time takes a moment); a pause or another start meanwhile takes this one back.
async function startPlaying(fromTick) {
  player.withCC = $('with-cc').checked;
  const piece = { doc: S.doc, tempo: S.tempo, project: S.project, music: (track) => S.shapes[track.id].music };
  const mine = ++starts;
  $('play').textContent = '⏸';
  let waited = false;
  try {
    await player.prepare(piece, (done, of) => { waited = true; say(t('sf.preparing', { done, of })); });
  } catch (error) {
    if (mine === starts) {
      $('play').textContent = '▶';
      say(t('sf.failed', { why: error.message || error }), 'bad');
    }
    return;
  }
  if (mine !== starts) return;
  if (waited) say(t('sf.playing'));
  player.play(piece, fromTick);
  if (!animating) {
    animating = true;
    requestAnimationFrame(frame);
  }
}

function pausePlaying() {
  starts += 1;
  if (player.playing) S.playTick = player.tick();
  player.stop();
  $('play').textContent = '▶';
  placePlayhead();
}

function togglePlaying() {
  if (!S.doc) return;
  if (player.playing) pausePlaying();
  else startPlaying(S.playTick >= S.doc.length ? 0 : S.playTick);
}

player.onEnd = () => { S.playTick = 0; $('play').textContent = '▶'; placePlayhead(); };
$('play').addEventListener('click', togglePlaying);
$('stop').addEventListener('click', () => { pausePlaying(); S.playTick = 0; placePlayhead(); });
$('with-cc').addEventListener('change', () => player.setWithCC($('with-cc').checked));

// The volume of the preview (the file that is saved has nothing to do with it).
$('volume').addEventListener('input', () => {
  player.setVolume(Number($('volume').value));
  localStorage.setItem('string-emotizer.volume', $('volume').value);
});

// The sound of the preview: the page's own synthesizer, or the SoundFont that comes with the
// program (fetched from the server the first time it is chosen). `keep`: remembered for the next visit.
async function chooseSound(sound, keep) {
  if (sound === 'soundfont' && !player.font) {
    say(t('sf.loading'));
    try {
      player.loadFont(await api.soundfont());
      say(t('sf.loaded'), 'good');
    } catch (error) {
      sound = 'synth';
      fail(error);
    }
  }
  player.sound = sound;
  $('sound').value = sound;
  if (keep) localStorage.setItem('string-emotizer.sound', sound);
  replay();
}
$('sound').addEventListener('change', () => chooseSound($('sound').value, true));
$('ruler').addEventListener('pointerdown', (event) => {
  if (!S.doc) return;
  S.playTick = Math.max(0, Math.min(S.doc.length, xToTick(event.clientX - $('ruler').getBoundingClientRect().left, S.view)));
  if (player.playing) startPlaying(S.playTick);
  placePlayhead();
});
window.addEventListener('keydown', (event) => {
  if (event.code !== 'Space' || /^(INPUT|SELECT|TEXTAREA)$/.test(event.target.tagName) || $('library-dialog').open) return;
  event.preventDefault();
  togglePlaying();
});

// --- the page's language, and its help balloons ------------------------------------------------------

// The roles a render gives, with their colours (style.css), beside "tracks".
function buildLegend() {
  $('role-legend').replaceChildren();
  for (const role of ['main_melody', 'sub_melody', 'pad', 'bass']) $('role-legend').append(element('i', role), t(`role.${role}`));
}

// Everything the page shows, said in the language that is set: what the HTML names by key, and
// what is made here (the rows, the dialog, the balloons that have a text of their own).
function applyLanguage() {
  document.documentElement.lang = getLanguage();
  $('language').value = getLanguage();
  for (const item of document.querySelectorAll('[data-i18n]')) item.textContent = t(item.dataset.i18n);
  for (const item of document.querySelectorAll('[data-i18n-html]')) item.innerHTML = t(item.dataset.i18nHtml); // (the page's own words; their only markup is <code>)
  for (const item of document.querySelectorAll('[data-i18n-placeholder]')) item.placeholder = t(item.dataset.i18nPlaceholder);
  showTheme();
  buildLegend();
  refreshPersonal();
  buildLibraryDialog();
  if (S.doc) build();
  else refreshAllTracks();
}

$('language').addEventListener('change', () => {
  setLanguage($('language').value in LANGUAGES ? $('language').value : 'en');
  localStorage.setItem('string-emotizer.language', getLanguage());
  applyLanguage();
  say(''); // (what was said last was said in the other language)
});

$('tips').addEventListener('change', () => {
  setTips($('tips').checked);
  localStorage.setItem('string-emotizer.tips', $('tips').checked ? 'on' : 'off');
});

// --- dark or light -----------------------------------------------------------------------------------

function showTheme() {
  $('theme').textContent = t(`theme.to.${light() ? 'dark' : 'light'}`); // (it says what a press changes to)
  setTip($('theme'), t(`tip.theme.to.${light() ? 'dark' : 'light'}`));
}

// The page in the other theme: the rows are made anew, since a track's colour is another on the
// other ground, and everything is drawn again. `keep`: remembered for the next visit.
function setTheme(theme, keep) {
  document.documentElement.dataset.theme = theme;
  if (keep) localStorage.setItem('string-emotizer.theme', theme);
  showTheme();
  $('manage-panel').hidden = true;
  if (S.doc) build();
  else drawAll();
}

$('theme').addEventListener('click', () => setTheme(light() ? 'dark' : 'light', true));
// Until a theme is chosen here the page goes with the system, also when the system changes.
window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', (event) => {
  if (!['light', 'dark'].includes(localStorage.getItem('string-emotizer.theme'))) setTheme(event.matches ? 'light' : 'dark', false);
});

// --- the libraries -----------------------------------------------------------------------------------

let measuring = null; // the name of the library whose measuring is shown in the dialog
let deleting = null; // and of the one that is about to be removed

function librarySay(text, kind = '') {
  const box = $('library-message');
  box.textContent = text;
  box.className = kind;
}

// What the server says the libraries are, taken over: the selects are filled anew, and a track
// whose library is gone is written for generic again. The number of such tracks.
function adoptLibraries(listing) {
  S.libraries = { libraries: listing.libraries, kept: listing.kept };
  const names = new Set(S.libraries.libraries.map((library) => library.name));
  let gone = 0;
  if (S.project) {
    for (const track of Object.values(S.project.tracks)) {
      if (track.library !== GENERIC && !names.has(track.library)) {
        track.library = GENERIC;
        gone += 1;
      }
    }
  }
  if (S.doc) build();
  else refreshAllTracks();
  if (measuring && !names.has(measuring)) measuring = null;
  if (deleting && !names.has(deleting)) deleting = null;
  buildLibraryDialog();
  return gone;
}

function measuredText(library) {
  const families = Object.keys(library.measured);
  return families.length ? t('lib.measured', { families: families.map(familyName).join(', ') }) : t('lib.unmeasured');
}

function buildLibraryDialog() {
  const list = $('library-list');
  list.replaceChildren();
  const generic = element('div', 'library-row');
  generic.append(element('span', 'name', GENERIC), element('span', 'measured', t('lib.generic')));
  list.append(generic);
  for (const library of S.libraries.libraries) {
    const row = element('div', 'library-row');
    const measure = element('button', '', t('lib.measure.button'));
    measure.addEventListener('click', () => { measuring = library.name; deleting = null; librarySay(''); buildLibraryDialog(); });
    const remove = element('button', '', t('lib.delete.button'));
    remove.addEventListener('click', () => { deleting = library.name; measuring = null; librarySay(''); buildLibraryDialog(); });
    row.append(element('span', 'name', library.name), element('span', 'measured', measuredText(library)), measure, remove);
    list.append(row);
  }
  const kept = $('library-kept');
  kept.replaceChildren();
  for (const library of S.libraries.kept) {
    const option = element('option', '', library.measured.length
      ? t('lib.kept.measured', { name: library.name, families: library.measured.map(familyName).join(', ') }) : t('library.unmeasured', { name: library.name }));
    option.value = library.name;
    kept.append(option);
  }
  const restore = document.querySelector('input[name=add-kind][value=restore]');
  restore.disabled = kept.disabled = S.libraries.kept.length === 0;
  if (restore.disabled) document.querySelector('input[name=add-kind][value=new]').checked = true;
  $('library-restore').classList.toggle('dim', restore.disabled);

  $('library-measure').hidden = measuring === null;
  $('library-delete').hidden = deleting === null;
  if (measuring !== null) {
    $('measure-name').textContent = measuring;
    showMeasured(S.libraries.libraries.find((library) => library.name === measuring));
  }
  if (deleting !== null) $('delete-name').textContent = deleting;
}

// What was measured of a library, a row for each instrument.
function showMeasured(library) {
  const box = $('measure-result');
  box.replaceChildren();
  const families = Object.keys(library.measured);
  if (!families.length) return;
  const table = element('table');
  const head = element('tr');
  for (const key of ['instrument', 'E', 'M', 'V', 'recording']) head.append(element('th', '', t(`table.${key}`)));
  table.append(head);
  for (const family of families) {
    const said = library.measured[family];
    const row = element('tr');
    const cell = (text, works = true) => row.append(element('td', works ? '' : 'none', text));
    cell(familyName(family));
    cell(said.E.works ? t('table.E.value', { range: said.E.range }) : t('table.none'), said.E.works);
    cell(said.M.works ? t('table.M.value', { level: said.M.level, brightness: said.M.brightness }) : t('table.none'), said.M.works);
    cell(said.V.works ? (said.V.by === 'pitch' ? t('table.V.pitch', { depth: said.V.depth }) : t('table.V.tremor', { tremor: said.V.tremor }))
      : t('table.none'), said.V.works);
    cell(said.recording);
    table.append(row);
  }
  box.append(table, element('p', 'dim', t('table.note')));
}

async function inDialog(work) {
  try {
    await work();
  } catch (error) {
    librarySay(error.message || String(error), 'bad');
  }
}

$('libraries').addEventListener('click', async () => {
  try {
    adoptLibraries(await api.libraries());
  } catch (error) {
    return fail(error);
  }
  librarySay('');
  $('library-dialog').showModal();
});
$('library-close').addEventListener('click', () => $('library-dialog').close());

$('library-name').addEventListener('focus', () => { document.querySelector('input[name=add-kind][value=new]').checked = true; });
$('library-add').addEventListener('click', () => inDialog(async () => {
  const bringBack = document.querySelector('input[name=add-kind]:checked').value === 'restore';
  const name = bringBack ? $('library-kept').value : $('library-name').value.trim();
  if (!name) return librarySay(t('lib.name.needed'), 'bad');
  adoptLibraries(await api.addLibrary(bringBack ? { restore: name } : { name }));
  measuring = name;
  deleting = null;
  $('library-name').value = '';
  buildLibraryDialog();
  librarySay(bringBack ? t('lib.restored', { name }) : t('lib.added', { name }), 'good');
}));

$('measure-probe').addEventListener('click', () => inDialog(async () => {
  const said = await api.probe(measuring, $('measure-family').value, ccNow());
  $('measure-probe-said').textContent = t('lib.probe.made', {
    name: said.name, minutes: Math.floor(said.seconds / 60), seconds: said.seconds % 60, e: ccNow().E, m: ccNow().M, v: ccNow().V, path: said.path,
  });
  librarySay('');
}));
$('measure-folder').addEventListener('click', () => inDialog(async () => {
  const { folder } = await api.showFolder({ library: measuring });
  librarySay(t('lib.folder.opened', { folder }));
}));
$('measure-run').addEventListener('click', () => inDialog(async () => {
  librarySay(t('lib.measuring'));
  $('measure-run').disabled = true;
  try {
    const said = await api.measure(measuring);
    adoptLibraries(said);
    const problems = Object.entries(said.problems).map(([family, why]) => `${familyName(family)}: ${why}`);
    librarySay(t('lib.measure.done', { families: said.measured.map(familyName).join(', ') })
      + (problems.length ? t('lib.measure.problems', { problems: problems.join('; ') }) : ''), problems.length ? 'bad' : 'good');
  } finally {
    $('measure-run').disabled = false;
  }
}));

$('delete-cancel').addEventListener('click', () => { deleting = null; buildLibraryDialog(); });
$('delete-do').addEventListener('click', () => inDialog(async () => {
  const name = deleting;
  const keep = document.querySelector('input[name=delete-kind]:checked').value === 'keep';
  const gone = adoptLibraries(await api.removeLibrary(name, keep));
  librarySay((keep ? t('lib.deleted.kept', { name }) : t('lib.deleted.wiped', { name }))
    + (gone ? t('lib.deleted.tracks', { count: gone }) : ''), 'good');
}));

// --- a style of one's own ----------------------------------------------------------------------------

function personalChoice() {
  return $('personal-on').checked ? $('personal-kind').value : 'off';
}

// The controls as the style stands: it can be switched on once it was learned, the model of
// one's own chosen once it was made, and the training started once there is enough material.
function refreshPersonal() {
  const said = S.personal;
  if (!said) return;
  const learned = said.rule !== null;
  const running = said.training.running;
  $('personal-on').disabled = !learned;
  if (!learned) $('personal-on').checked = false;
  $('personal-kind').disabled = !learned;
  $('personal-kind').querySelector('option[value=neural]').disabled = !said.neural.ready;
  if (!said.neural.ready && $('personal-kind').value === 'neural') $('personal-kind').value = 'rule';
  $('learn-rule').disabled = running;
  $('learn-neural').disabled = running || !said.neural.enough || !said.neural.can_train;
  const material = learned ? said.rule.material : null;
  setTip($('learn-neural-tip'), !learned ? t('tip.neural.first')
    : !said.neural.enough ? t('tip.neural.more', { minutes: said.rule.needs.minutes, files: said.rule.needs.files,
                                                    haveMinutes: material.minutes, haveFiles: material.files_with_dynamics })
    : !said.neural.can_train ? t('tip.neural.nofiles') : t('tip.neural.ready'));
  $('personal').classList.toggle('learning', running);
  if (S.project) S.project.personal = personalChoice();
  localStorage.setItem('string-emotizer.personal', JSON.stringify({ on: $('personal-on').checked, kind: $('personal-kind').value }));
}

$('personal-on').addEventListener('change', refreshPersonal);
$('personal-kind').addEventListener('change', refreshPersonal);

$('learn-rule').addEventListener('click', () => busy(t('learn.reading'), async () => {
  S.personal = await api.learn(ccNow());
  refreshPersonal();
  const { material, needs } = S.personal.rule;
  say(t('learn.done', { files: material.files, tracks: material.tracks, minutes: material.minutes })
    + (material.skipped.length ? t('learn.skipped', { count: material.skipped.length }) : '')
    + (S.personal.neural.enough ? t('learn.enough') : t('learn.notyet', { minutes: needs.minutes, files: needs.files }))
    + t('learn.apply'), 'good');
}));

let following = null; // the timer that asks how a training is going

function followTraining() {
  if (following !== null) return;
  following = setInterval(async () => {
    try {
      S.personal = await api.personal();
    } catch {
      return; // asked again in a second
    }
    const { running, progress, message, made } = S.personal.training;
    if (running) {
      say(progress ? t('train.progress', progress) : t('train.preparing'));
      return;
    }
    clearInterval(following);
    following = null;
    refreshPersonal();
    if (message) say(message + (made ? t('train.choose') : ''), made ? 'good' : 'bad');
  }, 1000);
}

$('learn-neural').addEventListener('click', async () => {
  try {
    S.personal = await api.train(ccNow());
    refreshPersonal();
    say(t('train.started'));
    followTraining();
  } catch (error) {
    fail(error);
  }
});

$('material').addEventListener('click', async () => {
  try {
    const { folder } = await api.showFolder({ material: true });
    say(t('material.opened', { folder }));
  } catch (error) {
    fail(error);
  }
});

// --- beginning --------------------------------------------------------------------------------------

async function begin() {
  // The language: the one chosen here before, else the browser's, else English. The help balloons: on, unless switched off.
  setLanguage(firstLanguage(localStorage.getItem('string-emotizer.language'), navigator.language));
  initTips();
  $('tips').checked = localStorage.getItem('string-emotizer.tips') !== 'off';
  setTips($('tips').checked);
  applyLanguage();
  drawAll();
  const loud = localStorage.getItem('string-emotizer.volume');
  $('volume').value = loud !== null && Number(loud) >= 0 && Number(loud) <= 1 ? loud : String(USUAL_VOLUME);
  player.setVolume(Number($('volume').value));
  if (localStorage.getItem('string-emotizer.sound') === 'soundfont') chooseSound('soundfont', false);
  const kept = Number(localStorage.getItem('string-emotizer.contrast'));
  $('solo-contrast').value = kept >= 0 && kept <= 1 ? String(kept) : '0'; // (anything else the browser kept: no difference)
  showContrast();
  for (const name of ENVELOPE) {
    const before = localStorage.getItem(`string-emotizer.${name}`);
    const value = before === null ? NaN : Number(before);
    $(name).value = value >= 0 && value <= 1 ? String(value) : String(MIDDLE); // (anything else: as the engine draws)
  }
  showEnvelope();
  try {
    const status = await api.status();
    $('version').textContent = status.version; // (the one the server is, which is the one pyproject.toml says)
    buildStrengths(status.strengths);
    for (const id of Object.keys(STRENGTH)) {
      const before = localStorage.getItem(`string-emotizer.${id}`);
      const value = before === null ? NaN : Number(before);
      setStrength(id, value >= 0 && value <= 1 ? value : strengths.normal); // (anything else the browser kept: normal)
    }
    S.downloads = status.downloads;
    $('save-folder').value = localStorage.getItem('string-emotizer.folder') || status.downloads;
    // What the owner made with the program: the libraries, and the style of one's own (switched
    // on as it was left, when it is still there). When they cannot be had, the page still opens
    // its file and works with generic and the general style.
    try {
      adoptLibraries(await api.libraries());
      S.personal = await api.personal();
      let left = {};
      try {
        left = JSON.parse(localStorage.getItem('string-emotizer.personal') || '{}') || {};
      } catch { /* what the browser kept is no use: as if nothing was kept */ }
      $('personal-kind').value = left.kind === 'neural' && S.personal.neural.ready ? 'neural' : 'rule';
      $('personal-on').checked = left.on === true && S.personal.rule !== null;
      refreshPersonal();
      if (S.personal.training.running) followTraining();
    } catch (error) {
      fail(error);
    }
    if (status.path) {
      await busy(t('opening', { name: status.opened.name }), async () => take(await api.open({ path: status.path })));
      // Looking at the page from outside: ?demo=render renders once the file is open.
      if (new URLSearchParams(location.search).get('demo') === 'render') $('render').click();
    }
  } catch (error) {
    fail(error);
  }
}

begin();
