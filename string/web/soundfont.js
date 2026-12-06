// Reading a SoundFont (.sf2, or .sf3 whose samples are Ogg Vorbis): its presets, for a note the
// samples that play it with everything about them worked out, and what a preset does with its
// controllers. No audio here, so that it is tested with node --test (web-tests/soundfont.test.js);
// sound.js plays what this says.
//
// Of what a SoundFont can say, this reads what the bowed strings of MuseScore_General use: key and
// velocity ranges, the sample with its root key and tuning, the loop, where the sample begins,
// the volume envelope, the attenuation, the place between left and right, and of the modulators
// those that make a preset's dynamics: a controller that moves the loudness and the brightness
// (controller 2 in the presets called "Expr."), the velocity that moves the attack, and the
// vibrato's own rate. The second envelope and the filter a sample has by itself are passed by.

const text = (bytes) => {
  let made = '';
  for (const byte of bytes) {
    if (byte === 0) break;
    made += String.fromCharCode(byte);
  }
  return made;
};

// The chunks of a stretch of a RIFF file: [tag, where its body begins, its size].
function* chunks(view, from, to) {
  let at = from;
  while (at + 8 <= to) {
    const tag = text(new Uint8Array(view.buffer, view.byteOffset + at, 4));
    const size = view.getUint32(at + 4, true);
    yield [tag, at + 8, Math.min(size, to - at - 8)];
    at += 8 + size + (size & 1);
  }
}

// Generators (the numbers of the SoundFont standard) that are places in the lists, not amounts.
const INSTRUMENT = 41, SAMPLE = 53, KEYS = 43, VELOCITIES = 44, MODES = 54;
// ... and those this page looks at the modulators of.
const FILTER = 8, ATTACK = 34, ATTENUATION = 48, VIBRATO_RATE = 24;
const VELOCITY = 2; // the note's velocity, as the source of a modulator

// What moves a modulator, read from its 16 bits: a controller's number (`cc`) or one of the
// standard's own sources (`general`: 2 is the velocity); whether it runs from its highest value
// down; from -1 to 1 instead of 0 to 1; and the curve it is read by.
const sourceOf = (bits) => ({
  cc: bits & 0x80 ? bits & 0x7f : null, general: bits & 0x80 ? null : bits & 0x7f,
  down: (bits & 0x100) !== 0, bipolar: (bits & 0x200) !== 0, curve: ['linear', 'concave', 'convex', 'switch'][(bits >> 10) & 3],
});

// How far a source at a value (0..127) moves what it moves: 0..1 (or -1..1), by its curve.
function moved(source, value) {
  let x = Math.max(0, Math.min(1, value / 127));
  if (source.down) x = 1 - x;
  let y = x;
  if (source.curve === 'concave') y = x >= 1 ? 1 : Math.min(1, -(40 / 96) * Math.log10(1 - x));
  else if (source.curve === 'convex') y = x <= 0 ? 0 : Math.max(0, 1 + (40 / 96) * Math.log10(x));
  else if (source.curve === 'switch') y = x >= 0.5 ? 1 : 0;
  return source.bipolar ? 2 * y - 1 : y;
}

// The zones of presets or of instruments: for each header (its name and where its bags begin)
// its global zone and its other zones, each with its generators (`gens`) and modulators (`mods`).
// `last`: the generator that ends a zone that is one (the instrument of a preset's zone, the
// sample of an instrument's).
function zonesOf(view, headers, headerSize, bagAt, bags, gens, mods, last) {
  const bag = (place, what) => view.getUint16(bags[0] + place * 4 + what, true);
  const made = [];
  const count = Math.floor(headers[1] / headerSize) - 1; // the last header only ends the list
  for (let place = 0; place < count; place++) {
    const at = headers[0] + place * headerSize;
    const first = view.getUint16(at + bagAt, true), next = view.getUint16(at + headerSize + bagAt, true);
    const item = { name: text(new Uint8Array(view.buffer, view.byteOffset + at, 20)), global: { gens: {}, mods: [] }, zones: [], at };
    for (let zone = first; zone < next; zone++) {
      const read = { keys: [0, 127], velocities: [0, 127], gens: {}, mods: [] };
      for (let g = bag(zone, 0); g < bag(zone + 1, 0); g++) {
        const id = view.getUint16(gens[0] + g * 4, true);
        if (id === KEYS || id === VELOCITIES) {
          read[id === KEYS ? 'keys' : 'velocities'] = [view.getUint8(gens[0] + g * 4 + 2), view.getUint8(gens[0] + g * 4 + 3)];
        } else {
          read.gens[id] = id === INSTRUMENT || id === SAMPLE || id === MODES
            ? view.getUint16(gens[0] + g * 4 + 2, true) : view.getInt16(gens[0] + g * 4 + 2, true);
        }
      }
      for (let m = bag(zone, 2); mods && m < bag(zone + 1, 2) && (m + 1) * 10 <= mods[1]; m++) {
        const here = mods[0] + m * 10;
        read.mods.push({ source: sourceOf(view.getUint16(here, true)), dest: view.getUint16(here + 2, true),
                         amount: view.getInt16(here + 4, true), by: view.getUint16(here + 6, true) });
      }
      if (last in read.gens) item.zones.push(read);
      else if (zone === first) item.global = read; // a first zone without one is the global zone
    }
    made.push(item);
  }
  return made;
}

// A SoundFont as it is read: {compressed, smpl: [offset, size] of the samples' bytes in the file,
// samples: [{name, start, end (in smpl: bytes of an Ogg stream when compressed, else 16-bit
// points), loopStart, loopEnd (points from the sample's beginning), rate, pitch, correction}],
// instruments, presets: Map "bank:program" -> {name, global, zones}}.
export function parseSoundFont(buffer) {
  const view = new DataView(buffer);
  const tagAt = (at) => (at + 4 <= view.byteLength ? text(new Uint8Array(buffer, at, 4)) : '');
  if (tagAt(0) !== 'RIFF' || tagAt(8) !== 'sfbk') throw new Error('this is not a SoundFont file');
  const found = {};
  for (const [tag, at, size] of chunks(view, 12, view.byteLength)) {
    if (tag !== 'LIST') continue;
    for (const [inner, innerAt, innerSize] of chunks(view, at + 4, at + size)) found[inner] = [innerAt, innerSize];
  }
  for (const tag of ['smpl', 'phdr', 'pbag', 'pgen', 'inst', 'ibag', 'igen', 'shdr']) {
    if (!found[tag]) throw new Error(`this SoundFont file has no ${tag} part`);
  }
  const samples = [];
  let compressed = false;
  for (let place = 0; place < Math.floor(found.shdr[1] / 46) - 1; place++) {
    const at = found.shdr[0] + place * 46;
    const start = view.getUint32(at + 20, true), kind = view.getUint16(at + 44, true);
    const packed = (kind & 0x10) !== 0; // an Ogg Vorbis stream: its loop is counted from its own beginning
    compressed = compressed || packed;
    const pitch = view.getUint8(at + 40);
    samples.push({
      name: text(new Uint8Array(buffer, at, 20)), start, end: view.getUint32(at + 24, true),
      loopStart: view.getUint32(at + 28, true) - (packed ? 0 : start), loopEnd: view.getUint32(at + 32, true) - (packed ? 0 : start),
      rate: view.getUint32(at + 36, true), pitch: pitch > 127 ? 60 : pitch, correction: view.getInt8(at + 41),
    });
  }
  const instruments = zonesOf(view, found.inst, 22, 20, found.ibag, found.igen, found.imod, SAMPLE);
  const presets = new Map();
  for (const preset of zonesOf(view, found.phdr, 38, 24, found.pbag, found.pgen, found.pmod, INSTRUMENT)) {
    const program = view.getUint16(preset.at + 20, true), bank = view.getUint16(preset.at + 22, true);
    presets.set(`${bank}:${program}`, preset);
  }
  return { compressed, smpl: found.smpl, samples, instruments, presets };
}

// What a generator is when nobody says: times in timecents (-12000: at once), the rest nothing.
const UNSAID = { 33: -12000, 34: -12000, 35: -12000, 36: -12000, 38: -12000, 56: 100, 58: -1 };
// Generators a preset's zone may not add to (they belong to the instrument's zone alone).
const OF_INSTRUMENT = new Set([0, 1, 2, 3, 4, 12, 45, 50, 46, 47, 54, 57, 58]);
const seconds = (timecents) => (timecents <= -12000 ? 0 : 2 ** (timecents / 1200));
const within = (zone, key, velocity) => key >= zone.keys[0] && key <= zone.keys[1]
  && velocity >= zone.velocities[0] && velocity <= zone.velocities[1];

// The samples that play a note of a preset, each with: sample (its place in font.samples), cents
// (how far from the sample's own pitch it is played), start (points into the sample at which it
// begins), loops with loopStart and loopEnd (points), attenuation (decibels), pan (-1 left to 1
// right), and the volume envelope in seconds: delay, attack, hold, decay to sustain (decibels
// below the top), release. An instrument's zone says a thing, else its global zone, else nothing
// is said; a preset's zone (else its global zone) adds to that. The attack is also moved by the
// note's velocity, where the SoundFont has that (a note that begins softly comes in slowly).
// A key the preset has no sample for is played by the nearest key that has one, tuned to it.
export function voicesFor(font, bank, program, key, velocity) {
  const preset = font.presets.get(`${bank}:${program}`);
  if (!preset) return [];
  for (let away = 0; away <= 48; away++) {
    for (const near of away ? [key - away, key + away] : [key]) {
      const voices = near >= 0 && near <= 127 ? zonesPlayed(font, preset, near, velocity) : [];
      if (voices.length) return voices.map((voice) => ({ ...voice, cents: voice.cents + 100 * (key - near) }));
    }
  }
  return [];
}

function zonesPlayed(font, preset, key, velocity) {
  const voices = [];
  for (const above of preset.zones) {
    if (!within(above, key, velocity)) continue;
    const instrument = font.instruments[above.gens[INSTRUMENT]];
    if (!instrument) continue;
    for (const zone of instrument.zones) {
      if (!within(zone, key, velocity)) continue;
      const sample = font.samples[zone.gens[SAMPLE]];
      if (!sample) continue;
      const gen = (id) => (zone.gens[id] ?? instrument.global.gens[id] ?? UNSAID[id] ?? 0)
        + (OF_INSTRUMENT.has(id) ? 0 : above.gens[id] ?? preset.global.gens[id] ?? 0);
      const byVelocity = (id) => [...zone.mods, ...instrument.global.mods, ...above.mods, ...preset.global.mods]
        .filter((mod) => mod.dest === id && mod.source.general === VELOCITY && mod.by === 0)
        .reduce((sum, mod) => sum + mod.amount * moved(mod.source, velocity), 0);
      const root = gen(58) >= 0 ? gen(58) : sample.pitch;
      const loopStart = sample.loopStart + gen(2) + 32768 * gen(45), loopEnd = sample.loopEnd + gen(3) + 32768 * gen(50);
      voices.push({
        sample: zone.gens[SAMPLE],
        cents: (key - root) * gen(56) + 100 * gen(51) + gen(52) + sample.correction,
        start: Math.max(0, gen(0) + 32768 * gen(4)),
        loops: (gen(MODES) & 1) === 1 && loopEnd > loopStart, loopStart, loopEnd,
        attenuation: 0.04 * Math.max(0, gen(ATTENUATION)), // centibels, counted as FluidSynth (and so MuseScore) counts them: four tenths
        pan: Math.max(-1, Math.min(1, gen(17) / 500)),
        delay: seconds(gen(33)), attack: seconds(gen(ATTACK) + byVelocity(ATTACK)), hold: seconds(gen(35)), decay: seconds(gen(36)),
        sustain: Math.max(0, gen(37)) / 10, release: seconds(gen(38)),
      });
    }
  }
  return voices;
}

// Every sample a preset may play (their places in font.samples, in order): what is made ready
// before the preset is played.
export function samplesOf(font, bank, program) {
  const preset = font.presets.get(`${bank}:${program}`);
  const places = new Set();
  for (const above of preset ? preset.zones : []) {
    const instrument = font.instruments[above.gens[INSTRUMENT]];
    for (const zone of instrument ? instrument.zones : []) places.add(zone.gens[SAMPLE]);
  }
  return [...places].filter((place) => place < font.samples.length).sort((a, b) => a - b);
}

// What a preset does with its controllers while a note sounds, as its modulators say it, or
// null for a preset the font has not:
//   controller: the number of the controller that is its dynamics (2 in MuseScore_General's
//               "Expr." presets), or null when it has none;
//   attenuation(value): how many decibels that controller takes from the loudness at a value;
//   cutoff: null when the controller does not move the brightness, else cutoff(value): where the
//           low-pass filter stands, in hertz;
//   vibratoHz: the rate of the preset's own vibrato (which controller 1 deepens, up to 50 cents
//              either way, by the standard).
// The preset's global zone and its first zone are read (a preset's zones say the same of this).
export function controlsOf(font, bank, program) {
  const preset = font.presets.get(`${bank}:${program}`);
  if (!preset) return null;
  const first = preset.zones[0] ?? { gens: {}, mods: [] };
  const instrument = font.instruments[first.gens[INSTRUMENT]] ?? { global: { gens: {}, mods: [] }, zones: [] };
  const mods = [...preset.global.mods, ...first.mods, ...instrument.global.mods, ...(instrument.zones[0]?.mods ?? [])]
    .filter((mod) => mod.source.cc !== null && mod.source.cc !== 1 && mod.by === 0 && (mod.dest === ATTENUATION || mod.dest === FILTER));
  const loud = mods.filter((mod) => mod.dest === ATTENUATION), bright = mods.filter((mod) => mod.dest === FILTER);
  const gen = (id) => (instrument.zones[0]?.gens[id] ?? instrument.global.gens[id] ?? 0) + (first.gens[id] ?? preset.global.gens[id] ?? 0);
  const open = 13500 + gen(FILTER); // cents: the standard's filter stands wide open when nothing is said
  return {
    controller: loud[0]?.source.cc ?? bright[0]?.source.cc ?? null,
    attenuation: (value) => Math.max(0, loud.reduce((sum, mod) => sum + (mod.amount / 10) * moved(mod.source, value), 0)),
    cutoff: bright.length
      ? (value) => 8.176 * 2 ** (Math.min(13500, open + bright.reduce((sum, mod) => sum + mod.amount * moved(mod.source, value), 0)) / 1200)
      : null,
    vibratoHz: 8.176 * 2 ** (gen(VIBRATO_RATE) / 1200),
  };
}
