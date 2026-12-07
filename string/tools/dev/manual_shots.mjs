// Takes the pictures of the manual (docs/manual.html) from the page itself, in a headless browser.
//
//   node tools/dev/manual_shots.mjs <url of a server> <url of a server without a file> [--lang=ko|en|ja] [--out=../temp/manual-shots/<lang>] [--work=../temp/manual-work]
//
// Two servers are wanted, both with a user folder of their own (STRING_EMOTIZER_HOME, so that the
// owner's data is not touched): any one (the pieces are opened by their paths), and one that was
// started without a file (the page before anything is opened). --work is a folder with two small
// files that tools/dev/build_manual.py makes (key-switches.mid, with-curve.mid) and where what
// the pictures save is written. The pictures are written as .webp with an index.json of their
// sizes; build_manual.py puts them into the manual.
//
// What is drawn onto the page for a picture (numbered marks, a frame, a pointer) is drawn by the
// page itself, as elements above everything else, and taken away again.

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { openPage } from './browser.mjs';

const args = process.argv.slice(2);
const [withFile, empty] = args.filter((word) => !word.startsWith('--'));
const option = (name, otherwise) => {
  const found = args.find((word) => word.startsWith(`--${name}=`));
  return found ? found.slice(name.length + 3) : otherwise;
};
if (!withFile || !empty) {
  console.error('usage: node tools/dev/manual_shots.mjs <url of a server> <url of a server without a file> [--out=folder] [--work=folder]');
  process.exit(2);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const lang = option('lang', 'ko');  // the language the page speaks in the pictures: ko, en or ja
const out = path.resolve(option('out', path.join(here, '../../../temp/manual-shots', lang)));
const work = path.resolve(option('work', path.join(here, '../../../temp/manual-work')));
const samples = path.resolve(here, '../../samples');
const SHOWN_FOLDER = 'C:\\Music\\strings';  // the save folder as the pictures show it (not this computer's)
const [WIDTH, HEIGHT] = [1200, 760];

// What the page draws onto itself for a picture.
const MARKS = `(() => {
  const boxOf = (target) => {
    if (Array.isArray(target)) return { left: target[0], top: target[1], width: target[2], height: target[3] };
    const r = (typeof target === 'string' ? document.querySelector(target) : target).getBoundingClientRect();
    return { left: r.left, top: r.top, width: r.width, height: r.height };
  };
  const add = (css, text = '') => {
    const el = document.createElement('div');
    el.className = '__m';
    el.style.cssText = 'position:fixed;z-index:99999;pointer-events:none;box-sizing:border-box;' + css;
    el.textContent = text;
    document.body.appendChild(el);
    return el;
  };
  const AMBER = '#ffb300';
  return {
    clear() { document.querySelectorAll('.__m').forEach((el) => el.remove()); },
    // a numbered mark at a place of the target: tl, t, tr, l, c, r, bl, b, br
    badge(target, n, at = 'tl', dx = 0, dy = 0) {
      const b = boxOf(target);
      const x = at.includes('l') ? b.left - 8 : at.includes('r') ? b.left + b.width - 12 : b.left + b.width / 2 - 10;
      const y = at.includes('t') ? b.top - 9 : at.includes('b') ? b.top + b.height - 11 : b.top + b.height / 2 - 10;
      add('left:' + (x + dx) + 'px;top:' + (y + dy) + 'px;width:20px;height:20px;border-radius:50%;background:' + AMBER
        + ';color:#1d1300;font:700 12px/17px "Segoe UI",sans-serif;text-align:center;border:1.5px solid #1d1300;box-shadow:0 1px 5px #000a;', String(n));
    },
    // a frame around the target, with a numbered mark if n is given
    frame(target, n = null, pad = 3, at = 'tl') {
      const b = boxOf(target);
      const framed = [b.left - pad, b.top - pad, b.width + 2 * pad, b.height + 2 * pad];
      add('left:' + framed[0] + 'px;top:' + framed[1] + 'px;width:' + framed[2] + 'px;height:' + framed[3]
        + 'px;border:2px solid ' + AMBER + ';border-radius:6px;box-shadow:0 0 0 1px #1d130088;');
      if (n !== null) this.badge(framed, n, at);
    },
    // the box around several elements, as [x, y, width, height]
    around(...targets) {
      const boxes = targets.map(boxOf);
      const left = Math.min(...boxes.map((b) => b.left)), top = Math.min(...boxes.map((b) => b.top));
      return [left, top, Math.max(...boxes.map((b) => b.left + b.width)) - left, Math.max(...boxes.map((b) => b.top + b.height)) - top];
    },
    // a pointer on the target, as if the mouse were there, with a ring that says "pressed here"
    pointer(target, dx = 0, dy = 0) {
      const b = boxOf(target);
      const x = b.left + b.width / 2 + dx, y = b.top + b.height / 2 + dy;
      add('left:' + (x - 17) + 'px;top:' + (y - 17) + 'px;width:34px;height:34px;border-radius:50%;border:3px solid ' + AMBER + ';box-shadow:0 0 0 1px #1d1300aa, 0 0 12px ' + AMBER + '88;');
      const arrow = add('left:' + (x + 1) + 'px;top:' + (y + 1) + 'px;width:22px;height:22px;');
      arrow.innerHTML = '<svg viewBox="0 0 22 22" width="22" height="22"><path d="M2 1 L2 17 L6.5 13 L9.5 20 L12.5 18.7 L9.6 12 L15.5 12 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    },
  };
})()`;

const sizes = {};
const began = Date.now();
let page;

async function shot(name, options = {}) {
  sizes[name] = await page.shot(path.join(out, `${name}.webp`), options);
  console.log(`${((Date.now() - began) / 1000).toFixed(0).padStart(4)} s  ${name}: ${sizes[name].join(' x ')}`);
}
const run = (expression) => page.evaluate(expression);
const clear = () => run('__m.clear()');
const settle = (seconds = 0.4) => page.pause(seconds);

// The page as the pictures want it: in the language asked for, dark, the marks at hand, the folder field not this computer's.
async function prepare() {
  await run(`(window.__m = ${MARKS}, 1)`);
  await run(`(() => {
    const language = document.getElementById('language');
    if (language.value !== ${JSON.stringify(lang)}) { language.value = ${JSON.stringify(lang)}; language.dispatchEvent(new Event('change')); }
    if (document.documentElement.dataset.theme !== 'dark') document.getElementById('theme').click();
  })()`);
  await showFolder();
  await settle();
}
const showFolder = () => run(`document.getElementById('save-folder').value = ${JSON.stringify(SHOWN_FOLDER)}`);
async function open(file) {
  await run(`emotizer.openPath(${JSON.stringify(file)})`);
  await showFolder();
  await settle(0.6);
}
// What the page says is emptied, the button pressed, and its word on how it went waited for (the
// line is marked good or bad when the work is done, in whatever language it speaks).
async function said(button) {
  await run(`(() => { const m = document.getElementById('message'); m.textContent = ''; m.className = ''; })()`);
  await page.click(button);
  await run(`(async () => { for (let i = 0; i < 150 && !/good|bad/.test(document.getElementById('message').className); i++) await pause(0.1); })()`);
  await settle(0.3);
}
const render = () => said('#render');
// A strength: a press on its name under the slider, or the slider itself for a number between the names.
const press = (id, name) => run(`document.querySelector(${JSON.stringify(`#${id}-points [data-name="${name}"]`)}).click()`);
const slide = (id, value) => run(`(() => { const s = document.getElementById(${JSON.stringify(id)}); s.value = ${value}; s.dispatchEvent(new Event('input')); })()`);
const setIntensity = (value) => press('intensity', value);        // the strength of E and M
const setVibrato = (value) => press('intensity-v', value);        // and that of the vibrato
const setEmphasis = (value) => run(`(() => { const s = document.getElementById('solo-contrast'); s.value = ${value}; s.dispatchEvent(new Event('input')); s.dispatchEvent(new Event('change')); })()`);
const setEnvelope = (id, value) => run(`(() => { const s = document.getElementById(${JSON.stringify(id)}); s.value = ${value}; s.dispatchEvent(new Event('input')); })()`);  // 'attack' or 'release'
const zoomIn = async (times) => { for (let i = 0; i < times; i++) await page.click('#zoom-in'); };
// In view row `row` (from 0): only the tracks `numbers`, only the attributes `attrs`.
async function lane(row, numbers, attrs) {
  await run(`(() => {
    const lane = document.querySelectorAll('#lanes .lane.row')[${row}];
    const all = lane.querySelector('.chip.all');
    const chips = [...lane.querySelectorAll('.chip.track')];
    const wanted = ${JSON.stringify(numbers)};
    if (wanted === 'all') { if (!all.classList.contains('on')) all.click(); }
    else {
      if (all.classList.contains('on')) all.click();
      for (const chip of [...lane.querySelectorAll('.chip.track')]) {
        const lit = chip.classList.contains('on'), want = wanted.includes(Number(chip.textContent));
        if (lit !== want) chip.click();
      }
    }
    for (const chip of [...document.querySelectorAll('#lanes .lane.row')[${row}].querySelectorAll('.chip.attr')]) {
      if (chip.classList.contains('on') !== ${JSON.stringify(attrs)}.includes(chip.textContent)) chip.click();
    }
  })()`);
  await settle(0.2);
}
const box = (expression) => run(expression);

try {
  fs.mkdirSync(out, { recursive: true });
  const grieg = path.join(samples, 'grieg-aases-death.mid');

  // --- the quick start, frame by frame ---------------------------------------------------------
  page = await openPage(empty, { width: WIDTH, height: HEIGHT, wait: 2.5 });
  await prepare();
  await run(`__m.pointer('#open')`);
  await shot('qs-1');
  await clear();

  await page.go(withFile, 2.5);
  await prepare();
  await open(grieg);
  await run(`__m.pointer('#render')`);
  await shot('qs-2');
  await clear();
  await render();
  await run(`__m.pointer('#play')`);
  await shot('qs-3');
  await clear();
  await page.click('#play');
  await settle(3.2);
  await page.click('#play');  // (paused where it is: the playhead stays)
  await run(`__m.pointer('#play')`);
  await shot('qs-4');
  await clear();
  // saved for real into the work folder, shown as saved into the folder the pictures show
  await run(`document.getElementById('save-folder').value = ${JSON.stringify(work)}`);
  await said('#save');
  await run(`(() => { const m = document.getElementById('message'); m.textContent = m.textContent.split(${JSON.stringify(work)}).join(${JSON.stringify(SHOWN_FOLDER)}); })()`);
  await showFolder();
  await run(`__m.pointer('#save')`);
  await shot('qs-5');
  await clear();
  await page.click('#stop');

  // --- the window as a whole -------------------------------------------------------------------
  await run(`(() => {
    __m.frame('#controls', 1, -2, 'bl');
    __m.frame('#message', 2, -2, 'tr');
    __m.frame(__m.around('#ruler-row', '#tracks'), 3, -3, 'tl');
    __m.frame(__m.around('#lanes', '#scroll-row'), 4, -3, 'tl');
  })()`);
  await shot('window');
  await clear();
  await page.click('#theme');
  await settle(0.5);
  await shot('light');
  await page.click('#theme');
  await settle(0.3);

  // --- the bar at the top (its rows pushed apart for the picture, so that the marks have room) ---
  await run(`(() => {
    const room = document.createElement('style');
    room.id = '__room';
    room.textContent = '#controls .group { margin-top: 24px !important; }';
    document.head.appendChild(room);
  })()`);
  await settle(0.4);
  await run(`(() => {
    const groups = [...document.querySelectorAll('#controls-main .group')];
    groups.forEach((group, place) => __m.badge(group, place + 1, 'tl', 14, -13));
    __m.badge('#controls .group.brand', groups.length + 1, 'tl', 14, -13);
  })()`);
  await shot('bar', { selector: '#controls', pad: 0 });
  await clear();
  await run(`document.getElementById('__room').remove()`);
  await settle(0.4);

  // --- a closer view for what follows: about a quarter of the piece -----------------------------
  await zoomIn(4);
  await settle();

  // a track row (with room around it for the marks)
  await run(`document.querySelector('#tracks .track.row').style.margin = '26px 0 24px'`);
  await settle(0.2);
  await run(`(() => {
    const row = document.querySelector('#tracks .track.row');
    const at = (selector) => row.querySelector(selector);
    const canvas = at('canvas').getBoundingClientRect();
    __m.badge(at('.number'), 1, 'tl', 2, 2);
    __m.badge(at('.name'), 2, 't', 0, -9);
    __m.badge(at('.title select'), 3, 't', 0, -9);
    __m.badge(at('.pill.solo'), 4, 't', 0, -9);
    __m.badge(at('.pill.onoff'), 5, 'bl', 2, 8);
    __m.badge(at('.pill.use[data-a="M"]'), 6, 'b', 0, 9);
    __m.badge(at('.pill.freeze[data-a="M"]'), 7, 'b', 0, 9);
    __m.badge(at('select.library'), 8, 'b', 0, 9);
    __m.badge([canvas.left + 150, canvas.top - 2, 20, 6], 9, 'b', 0, 8);
    __m.badge([canvas.left + 330, canvas.top + canvas.height / 2, 20, 6], 10, 'c');
  })()`);
  const first = await box(`(() => { const r = document.querySelector('#tracks .track.row').getBoundingClientRect(); return [0, r.top - 24, 900, r.height + 46]; })()`);
  await shot('track-row', { clip: first });
  await clear();
  await run(`document.querySelector('#tracks .track.row').style.margin = ''`);

  // the row above the tracks: all tracks at once, the roles' legend
  await run(`document.querySelector('#ruler-row').style.marginBottom = '24px'`);
  await settle(0.2);
  await run(`(() => {
    __m.badge('#role-legend', 1, 'r', 20, 0);
    __m.badge('#all-tracks .pill.use[data-a="M"]', 2, 'b', 0, 9);
    __m.badge('#all-tracks .pill.freeze[data-a="M"]', 3, 'b', 0, 9);
    __m.badge('#all-library', 4, 'b', 0, 9);
  })()`);
  await shot('all-tracks', { clip: await box(`(() => { const r = document.querySelector('#ruler-row').getBoundingClientRect(); return [0, r.top - 4, 760, r.height + 24]; })()`) });
  await clear();
  await run(`document.querySelector('#ruler-row').style.marginBottom = ''`);

  // the roles: three tracks with their bands
  await shot('roles', { clip: await box(`(() => { const rows = [...document.querySelectorAll('#tracks .track.row')]; const a = rows[0].getBoundingClientRect(), b = rows[3].getBoundingClientRect(); return [0, a.top - 2, 1200, b.bottom - a.top + 4]; })()`) });

  // --- the view rows: in a taller window, so that three of them are seen at once ----------------
  await page.size(WIDTH, 1080);
  await settle(0.8);
  await lane(0, 'all', ['E']);
  await lane(1, 'all', ['M']);
  await lane(2, 'all', ['V']);
  const lanes = `(() => { const r = document.querySelector('#lanes').getBoundingClientRect(), s = document.querySelector('#scroll-row').getBoundingClientRect(); return [0, r.top - 20, 1200, s.bottom - r.top + 20]; })()`;
  await run(`(() => {
    const lane = document.querySelector('#lanes .lane.row');
    __m.badge(lane.querySelector('.chip.all'), 1, 'tl', 0, -8);
    __m.badge(lane.querySelectorAll('.chip.track')[2], 2, 't', 0, -10);
    __m.badge(lane.querySelector('.chip.attr'), 3, 'bl', 0, 8);
    __m.badge(lane.querySelector('.remove'), 4, 'tr', 6, 2);
    __m.badge('#add-lane', 5, 'r', 22, 0);
  })()`);
  await shot('lanes', { clip: await box(lanes) });
  await clear();

  // choosing tracks in a view row: all, then 1, then 1 and 4
  const firstLane = `(() => { const r = document.querySelector('#lanes .lane.row').getBoundingClientRect(); return [0, r.top - 2, 1200, r.height + 4]; })()`;
  await lane(0, 'all', ['E', 'M']);
  await run(`__m.pointer(document.querySelector('#lanes .lane.row .chip.all'))`);
  await shot('lane-pick-1', { clip: await box(firstLane) });
  await clear();
  await page.click('#lanes .lane.row .chip.track');
  await run(`__m.pointer(document.querySelector('#lanes .lane.row .chip.track'))`);
  await shot('lane-pick-2', { clip: await box(firstLane) });
  await clear();
  await run(`document.querySelectorAll('#lanes .lane.row')[0].querySelectorAll('.chip.track')[3].click()`);
  await run(`__m.pointer(document.querySelectorAll('#lanes .lane.row')[0].querySelectorAll('.chip.track')[3])`);
  await shot('lane-pick-3', { clip: await box(firstLane) });
  await clear();
  // a value under the pointer
  const canvasAt = await box(`(() => { const r = document.querySelector('#lanes .lane.row canvas').getBoundingClientRect(); return [r.left + 260, r.top + r.height * 0.42]; })()`);
  await page.move(canvasAt[0], canvasAt[1]);
  await settle(0.5);
  await shot('lane-readout', { clip: await box(firstLane) });
  await page.move(5, 5);

  // --- E and M: both in use, and E alone -------------------------------------------------------
  await lane(0, [1], ['E']);
  await lane(1, [1], ['M']);
  await lane(2, [1], ['V']);
  const threeLanes = `(() => { const rows = [...document.querySelectorAll('#lanes .lane.row')]; const a = rows[0].getBoundingClientRect(), b = rows[2].getBoundingClientRect(); return [0, a.top - 2, 1200, b.bottom - a.top + 4]; })()`;
  await shot('split-both', { clip: await box(threeLanes) });
  await page.click('#tracks .track.row .pill.use[data-a="M"]');
  await render();
  await shot('split-e-only', { clip: await box(threeLanes) });
  await page.click('#tracks .track.row .pill.use[data-a="M"]');
  await render();

  // --- the strengths, one after the other ------------------------------------------------------
  const twoLanes = `(() => { const rows = [...document.querySelectorAll('#lanes .lane.row')]; const a = rows[0].getBoundingClientRect(), b = rows[1].getBoundingClientRect(); return [0, a.top - 2, 1200, b.bottom - a.top + 4]; })()`;
  for (const strength of ['subtle', 'mild', 'normal', 'aggressive', 'extreme']) {
    await setIntensity(strength);
    await render();
    await shot(`strength-${strength}`, { clip: await box(twoLanes) });
  }
  await setIntensity('normal');
  await render();

  // --- the vibrato's own strength: E and M stay as they are ------------------------------------
  for (const strength of ['subtle', 'normal', 'extreme']) {
    await setVibrato(strength);
    await render();
    await shot(`vibrato-${strength}`, { clip: await box(threeLanes) });
  }
  await setVibrato('normal');
  await render();

  // --- how the notes are begun and ended: the attack, then the release (M stays as it is) -------
  for (const name of ['attack', 'release']) {
    for (const value of [0, 0.5, 1]) {
      await setEnvelope(name, value);
      await render();
      await shot(`${name}-${value * 10}`, { clip: await box(twoLanes) });
    }
    await setEnvelope(name, 0.5);
  }
  await render();

  // --- use and freeze: what the buttons look like ----------------------------------------------
  await run(`(() => { const row = document.querySelectorAll('#tracks .track.row')[1]; row.querySelector('.pill.use[data-a="V"]').click(); row.querySelector('.pill.freeze[data-a="E"]').click(); })()`);
  await settle(0.2);
  await shot('use-freeze', { clip: await box(`(() => { const r = document.querySelectorAll('#tracks .track.row')[1].querySelector('.left').getBoundingClientRect(); return [0, r.top - 2, r.width + 4, r.height + 4]; })()`) });
  await run(`(() => { const row = document.querySelectorAll('#tracks .track.row')[1]; row.querySelector('.pill.use[data-a="V"]').click(); row.querySelector('.pill.freeze[data-a="E"]').click(); })()`);

  // --- taking tracks out of the work -----------------------------------------------------------
  await page.click('#manage');
  await settle(0.3);
  await shot('manage', { clip: await box(`(() => { const [x, y, w, h] = __m.around('#manage', '#manage-panel'); return [Math.max(0, x - 12), Math.max(0, y - 8), w + 24, h + 16]; })()`) });
  await page.click('#manage');

  // --- a help balloon --------------------------------------------------------------------------
  await page.hover('#render');
  await settle(1.2);
  await shot('balloon', { clip: await box(`(() => { const [x, y, w, h] = __m.around('#render', '#balloon'); return [Math.max(0, x - 60), 0, Math.min(1200 - Math.max(0, x - 60), w + 120), y + h + 14]; })()`) });
  await page.move(5, 700);
  await settle(0.3);

  // --- a file with notes that are no music, and one with a curve of its own ---------------------
  await open(path.join(work, 'key-switches.mid'));
  await shot('aside', { clip: await box(`(() => { const rows = [...document.querySelectorAll('#tracks .track.row')]; const a = rows[0].getBoundingClientRect(), b = rows[rows.length - 1].getBoundingClientRect(), m = document.getElementById('message').getBoundingClientRect(); return [0, m.top, 1200, b.bottom - m.top + 4]; })()`) });
  await open(path.join(work, 'with-curve.mid'));
  await lane(0, 'all', ['E']);
  await shot('own-curve', { clip: await box(`(() => { const rows = [...document.querySelectorAll('#tracks .track.row')]; const b = rows[rows.length - 1].getBoundingClientRect(), m = document.getElementById('message').getBoundingClientRect(), l = document.querySelector('#lanes .lane.row').getBoundingClientRect(); return [0, m.top, 1200, l.bottom - m.top + 4]; })()`) });

  // --- one player among sections: the solo emphasis --------------------------------------------
  await open(path.join(samples, 'bach-bwv1043-double-concerto.mid'));
  // The second solo violin (track 2) beside the second violins of the orchestra (track 4).
  // (its first solo violin has no name in this file and is taken for a section: put right, as a user would)
  await page.click('#tracks .track.row .pill.solo');
  await settle(0.2);
  await zoomIn(3);
  await run(`(() => { const s = document.getElementById('hscroll'); s.scrollLeft = s.scrollWidth * 0.12; s.dispatchEvent(new Event('scroll')); })()`);
  await lane(0, [2, 4], ['M']);
  await lane(1, [2, 4], ['E']);
  await lane(2, [2, 4], ['V']);
  const emphasised = `(() => { const c = document.getElementById('controls').getBoundingClientRect(); const m = document.getElementById('message').getBoundingClientRect(); const rows = [...document.querySelectorAll('#lanes .lane.row')]; const a = rows[0].getBoundingClientRect(), b = rows[2].getBoundingClientRect(); return [[0, 0, 1200, m.bottom], [0, a.top - 2, 1200, b.bottom - a.top + 4]]; })()`;
  for (const value of [0, 0.5, 1]) {
    await setEmphasis(value);
    await render();
    const [top, bottom] = await box(emphasised);
    await run(`__m.frame(__m.around(document.querySelector('label[data-tip="tip.contrast"]')), null, 3)`);
    await shot(`emphasis-${value * 10}-top`, { clip: top });
    await clear();
    await shot(`emphasis-${value * 10}`, { clip: bottom });
  }
  await setEmphasis(0);
  // the buttons that say solo and section
  await shot('solo-section', { clip: await box(`(() => { const rows = [...document.querySelectorAll('#tracks .track.row')]; const a = rows[0].getBoundingClientRect(), b = rows[Math.min(3, rows.length - 1)].getBoundingClientRect(); return [0, a.top - 2, 620, b.bottom - a.top + 4]; })()`) });

  // --- libraries -------------------------------------------------------------------------------
  await open(grieg);
  await page.click('#libraries');
  await settle(0.5);
  // (a library an earlier run of this script left is taken away with its data first)
  while (await run(`Boolean(document.querySelector('#library-list .library-row button:last-child'))`)) {
    await run(`document.querySelector('#library-list .library-row button:last-child').click()`);
    await run(`document.querySelector('input[name="delete-kind"][value="delete"]').click()`);
    await page.click('#delete-do');
    await settle(0.6);
  }
  await run(`document.getElementById('library-message').textContent = ''`);
  await shot('library-1', { selector: '#library-dialog', pad: 6 });
  await run(`(() => { document.getElementById('library-name').value = 'Hall Strings'; })()`);
  await page.click('#library-add');
  await settle(0.8);
  await page.click('#measure-probe');
  await settle(0.8);
  await run(`(() => { for (const id of ['measure-probe-said', 'library-message']) { const el = document.getElementById(id); el.textContent = el.textContent.replace(/[A-Za-z]:\\\\.*?(?=probe-)/, ${JSON.stringify(SHOWN_FOLDER.replace('strings', 'emotizer') + '\\libraries\\Hall Strings\\')}); } })()`);
  await shot('library-2', { selector: '#library-dialog', pad: 6 });
  await run(`document.querySelector('#library-list .library-row button:last-child').click()`);
  await settle(0.4);
  await shot('library-3', { selector: '#library-delete', pad: 8 });
  await page.click('#delete-cancel');
  await page.click('#library-close');
  await settle(0.3);
  // the library chosen for a track
  await run(`(() => { const select = document.querySelector('#tracks .track.row select.library'); select.value = [...select.options].find((o) => /Hall/.test(o.textContent)).value; select.dispatchEvent(new Event('change')); })()`);
  await settle(0.3);
  await shot('library-track', { clip: await box(`(() => { const r = document.querySelector('#tracks .track.row .left').getBoundingClientRect(); return [0, r.top - 2, r.width + 4, r.height + 4]; })()`) });

  // --- a style of one's own, playing, saving: the groups of the bar -----------------------------
  // (a group that is as high as its row is taken with less above and below it, so that the rows beside it stay out)
  const group = (id, above = 8) => `(() => { const r = document.querySelector(${JSON.stringify(id)}).closest('.group').getBoundingClientRect(); return [Math.max(0, r.left - 16), Math.max(0, r.top - ${above}), Math.min(1200, r.width + 32), r.height + ${2 * above}]; })()`;
  await shot('personal', { clip: await box(group('#personal-on')) });
  await shot('playing', { clip: await box(group('#play')) });
  await shot('saving', { clip: await box(group('#save')) });
  await shot('numbers', { clip: await box(group('#cc-E')) });
  // the tempo: as the file has it, and set to another (the bar with the line that says what that did)
  await shot('bpm', { clip: await box(group('#bpm')) });
  const typed = (value) => run(`(() => { const f = document.getElementById('bpm'); f.value = ${JSON.stringify(value)}; f.dispatchEvent(new Event('change')); })()`);
  await typed('30');
  await settle(0.3);
  await shot('bpm-set', { clip: await box(`(() => { const m = document.getElementById('message').getBoundingClientRect(); return [0, 0, 1200, m.bottom + 4]; })()`) });
  await typed('');  // (emptied: the file's own tempo again)
  await settle(0.2);
  await shot('strength', { clip: await box(group('#intensity', 2)) });
  await slide('intensity', 0.63);
  await slide('intensity-v', 0.3);
  await shot('strength-number', { clip: await box(group('#intensity', 2)) });
  await setIntensity('normal');
  await setVibrato('normal');
  await shot('envelope', { clip: await box(group('#attack')) });
  await shot('settings', { clip: await box(group('#language')) });

  fs.writeFileSync(path.join(out, 'index.json'), JSON.stringify(sizes, null, 1));
  console.log(`${Object.keys(sizes).length} pictures in ${out}`);
  for (const complaint of page.complaints) console.log(`! ${complaint}`);
} finally {
  if (page) await page.close();
}
