// Reading a SoundFont (web/soundfont.js): node --test web-tests/
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';

import { controlsOf, parseSoundFont, samplesOf, voicesFor } from '../web/soundfont.js';

// --- a small SoundFont made here: one preset of two instruments -------------------------------------

function chunk(tag, ...parts) {
  const body = Buffer.concat(parts);
  const head = Buffer.alloc(8);
  head.write(tag, 0, 'latin1');
  head.writeUInt32LE(body.length, 4);
  return Buffer.concat([head, body, Buffer.alloc(body.length & 1)]);
}
const list = (kind, ...chunks) => chunk('LIST', Buffer.from(kind, 'latin1'), ...chunks);
function record(size, write) {
  const made = Buffer.alloc(size);
  write(made);
  return made;
}
const named = (name, size, write) => record(size, (b) => { b.write(name, 0, 'latin1'); write(b); });
const gen = (id, amount) => record(4, (b) => { b.writeUInt16LE(id, 0); b.writeInt16LE(amount, 2); });
const range = (id, low, high) => record(4, (b) => { b.writeUInt16LE(id, 0); b.writeUInt8(low, 2); b.writeUInt8(high, 3); });
const index = (id, value) => record(4, (b) => { b.writeUInt16LE(id, 0); b.writeUInt16LE(value, 2); });
const bag = (genIndex, modIndex = 0) => record(4, (b) => { b.writeUInt16LE(genIndex, 0); b.writeUInt16LE(modIndex, 2); });
// A modulator: what moves (a controller or the velocity, with how it is read), what it moves, by how much.
const mod = (source, dest, amount) => record(10, (b) => { b.writeUInt16LE(source, 0); b.writeUInt16LE(dest, 2); b.writeInt16LE(amount, 4); });
const CC2_DOWN_CONCAVE = 2 | 0x80 | 0x100 | (1 << 10), CC2_DOWN = 2 | 0x80 | 0x100, VELOCITY_DOWN = 2 | 0x100;

function smallFont() {
  const sample = (name, start, end, loopStart, loopEnd, pitch) => named(name, 46, (b) => {
    b.writeUInt32LE(start, 20); b.writeUInt32LE(end, 24); b.writeUInt32LE(loopStart, 28); b.writeUInt32LE(loopEnd, 32);
    b.writeUInt32LE(44100, 36); b.writeUInt8(pitch, 40); b.writeInt8(-5, 41); b.writeUInt16LE(1, 44);
  });
  // instrument 0 "soft": a global zone (looping, release), then two key zones; instrument 1 "loud": one zone, no loop
  const igen = [
    index(54, 1), gen(38, 0),                                         // bag 0: global
    range(43, 0, 59), gen(52, 10), index(53, 0),                       // bag 1: keys 0-59, +10 cents, sample 0
    range(43, 60, 127), gen(58, 72), gen(48, 100), index(53, 1),       // bag 2: keys 60-127, root 72, 10 dB down, sample 1
    range(43, 0, 127), gen(34, -1200), gen(17, 250), index(53, 1),     // bag 3 (instrument 1): attack half a second, to the right
  ];
  // (the last instrument's zone has a modulator: the softer a note begins, the slower it comes in, up to an octave of time)
  const imod = [mod(VELOCITY_DOWN, 34, 1200), mod(0, 0, 0)];
  const ibag = [bag(0, 0), bag(2, 0), bag(5, 0), bag(9, 0), bag(13, 1)];
  const inst = [named('soft', 22, (b) => b.writeUInt16LE(0, 20)), named('loud', 22, (b) => b.writeUInt16LE(3, 20)),
                named('EOI', 22, (b) => b.writeUInt16LE(4, 20))];
  // the preset: a global zone (6 dB down for all), "soft" for velocities to 99, "loud" from 100 and an octave up
  const pgen = [gen(48, 150), range(44, 0, 99), index(41, 0), range(44, 100, 127), gen(51, 12), index(41, 1)];
  // (the preset's global zone has the modulators of an "expressive" preset: controller 2 is its loudness and its brightness)
  const pmod = [mod(CC2_DOWN_CONCAVE, 48, 800), mod(CC2_DOWN, 8, -2400), mod(0, 0, 0)];
  const pbag = [bag(0, 0), bag(1, 2), bag(3, 2), bag(6, 2)];
  const phdr = [named('Test Strings', 38, (b) => { b.writeUInt16LE(48, 20); b.writeUInt16LE(0, 22); b.writeUInt16LE(0, 24); }),
                named('EOP', 38, (b) => b.writeUInt16LE(3, 24))];
  const shdr = [sample('low', 0, 1000, 200, 900, 48), sample('high', 1000, 3000, 1500, 2800, 60), sample('EOS', 0, 0, 0, 0, 0)];
  const body = Buffer.concat([
    Buffer.from('sfbk', 'latin1'),
    list('INFO', chunk('ifil', record(4, (b) => { b.writeUInt16LE(2, 0); b.writeUInt16LE(1, 2); }))),
    list('sdta', chunk('smpl', Buffer.alloc(6000))),
    list('pdta', chunk('phdr', ...phdr), chunk('pbag', ...pbag), chunk('pmod', ...pmod), chunk('pgen', ...pgen),
         chunk('inst', ...inst), chunk('ibag', ...ibag), chunk('imod', ...imod), chunk('igen', ...igen), chunk('shdr', ...shdr)),
  ]);
  const file = Buffer.concat([chunk('RIFF', body)]);
  return file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
}

test('a SoundFont is read: its presets, and the samples with where their sound lies', () => {
  const font = parseSoundFont(smallFont());
  assert.equal(font.compressed, false);
  assert.deepEqual([...font.presets.keys()], ['0:48']);
  assert.equal(font.presets.get('0:48').name, 'Test Strings');
  assert.equal(font.samples.length, 2);
  assert.deepEqual({ ...font.samples[1], name: undefined },
                   { name: undefined, start: 1000, end: 3000, loopStart: 500, loopEnd: 1800, rate: 44100, pitch: 60, correction: -5 });
});

test('the voices of a note: the zones its key and velocity fall into, with everything worked out', () => {
  const font = parseSoundFont(smallFont());
  const [low] = voicesFor(font, 0, 48, 50, 64); // a soft note below middle C
  assert.equal(voicesFor(font, 0, 48, 50, 64).length, 1);
  assert.equal(low.sample, 0);
  assert.equal(low.cents, (50 - 48) * 100 + 10 - 5); // from the sample's own pitch, the zone's fine tuning, the sample's correction
  assert.equal(low.loops, true);
  assert.deepEqual([low.loopStart, low.loopEnd], [200, 900]);
  assert.equal(low.release, 1); // 0 timecents is a second: the instrument's global zone
  assert.ok(Math.abs(low.attenuation - 0.4 * 15) < 1e-9); // the preset's global zone alone (centibels, as FluidSynth scales them)

  const [high] = voicesFor(font, 0, 48, 64, 64); // the same velocity, a higher key: the other zone
  assert.equal(high.sample, 1);
  assert.equal(high.cents, (64 - 72) * 100 - 5); // the zone's root key instead of the sample's
  assert.ok(Math.abs(high.attenuation - 0.4 * 25) < 1e-9); // the zone's and the preset's together

  const [loud] = voicesFor(font, 0, 48, 64, 110); // a loud note: the other instrument
  assert.equal(voicesFor(font, 0, 48, 64, 110).length, 1);
  assert.equal(loud.sample, 1);
  assert.equal(loud.cents, (64 - 60) * 100 + 1200 - 5); // the preset's octave up
  assert.equal(loud.loops, false);
  assert.ok(Math.abs(loud.attack - 0.5 * 2 ** ((127 - 110) / 127)) < 1e-9); // half a second, and slower for not being struck as hard as can be
  assert.ok(voicesFor(font, 0, 48, 64, 127)[0].attack < loud.attack && Math.abs(voicesFor(font, 0, 48, 64, 127)[0].attack - 0.5) < 1e-9);
  assert.equal(loud.pan, 0.5);
  assert.equal(loud.release, 0); // nothing said: at once

  assert.deepEqual(voicesFor(font, 0, 40, 64, 64), []); // a preset the font has not
  assert.deepEqual(samplesOf(font, 0, 48), [0, 1]); // every sample the preset may play
});

test('what a preset does with its controllers is read from it', () => {
  const controls = controlsOf(parseSoundFont(smallFont()), 0, 48);
  // controller 2 is the loudness: nothing taken at the top, 80 dB at the bottom, on the standard's concave curve
  assert.equal(controls.attenuation(127), 0);
  assert.ok(Math.abs(controls.attenuation(64) - (800 / 10) * (40 / 96) * Math.log10(127 / 64)) < 1e-9);
  assert.ok(controls.attenuation(32) > controls.attenuation(64) && controls.attenuation(1) > 60);
  // and the brightness: the filter open at the top, two octaves lower at the bottom
  assert.ok(Math.abs(controls.cutoff(127) - 8.176 * 2 ** (13500 / 1200)) < 1);
  assert.ok(Math.abs(controls.cutoff(0) - controls.cutoff(127) / 4) < 1);
  assert.ok(Math.abs(controls.vibratoHz - 8.176) < 1e-9); // nothing said: the standard's vibrato
  assert.equal(controlsOf(parseSoundFont(smallFont()), 0, 40), null); // a preset the font has not
});

test('a file that is no SoundFont is refused', () => {
  assert.throws(() => parseSoundFont(new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]).buffer), /SoundFont/);
});

// --- the SoundFont that comes with the program ------------------------------------------------------

const shipped = new URL('../soundfonts/MuseScore_General.sf3', import.meta.url);

test('MuseScore_General has the string presets the page plays, compressed', { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  assert.equal(font.compressed, true);
  for (const [program, name] of [[40, 'Violin'], [41, 'Viola'], [42, 'Cello'], [43, 'Contrabass'], [48, 'Strings Fast']]) {
    assert.equal(font.presets.get(`0:${program}`).name, name);
    for (const key of [36, 48, 60, 72, 84]) assert.ok(voicesFor(font, 0, program, key, 64).length >= 1, `${name} plays ${key}`);
    assert.ok(voicesFor(font, 0, program, 120, 64).length >= 1, `${name} plays a note above its highest sample`);
    assert.ok(samplesOf(font, 0, program).length >= 10);
  }
  // the contrabass has samples up to key 81: a higher note is played by the highest of them, tuned up
  const top = voicesFor(font, 0, 43, 81, 64)[0], above = voicesFor(font, 0, 43, 84, 64)[0];
  assert.equal(above.sample, top.sample);
  assert.equal(above.cents, top.cents + 300);
  // the cello has a soft, a middle and a loud layer, chosen by how hard a note begins
  const layer = (velocity) => font.samples[voicesFor(font, 0, 42, 48, velocity)[0].sample].name;
  assert.equal(voicesFor(font, 0, 42, 48, 50).length, 1);
  assert.ok(voicesFor(font, 0, 42, 48, 120).length >= 2); // the loud layer has the bite of the bow as a second sample
  assert.equal(layer(50), layer(120)); // the same recording, begun later for the louder layers
  assert.ok(voicesFor(font, 0, 42, 48, 120)[0].start > voicesFor(font, 0, 42, 48, 50)[0].start);
  // the ensemble is two samples a note, left and right
  const pair = voicesFor(font, 0, 48, 60, 64);
  assert.equal(pair.length, 2);
  assert.deepEqual(pair.map((voice) => voice.pan).sort(), [-1, 1]);
  assert.ok(pair.every((voice) => voice.loops && voice.loopEnd > voice.loopStart));
});

test('the expressive string presets of MuseScore_General: controller 2 is the dynamics, controller 1 the vibrato', { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  // a player alone (bank 17), and the sections each with its own ensemble
  for (const [bank, program, name] of [[17, 40, 'Violin Expr.'], [17, 41, 'Viola Expr.'], [17, 42, 'Cello Expr.'], [17, 43, 'Contrabass Expr.'],
                                       [21, 48, 'Violins Fast Expr.'], [26, 48, 'Violins2 Fast Expr.'], [31, 48, 'Violas Fast Expr.'],
                                       [41, 48, 'Celli Fast Expr.'], [51, 48, 'Basses Fast Expr.']]) {
    assert.equal(font.presets.get(`${bank}:${program}`).name, name);
    const controls = controlsOf(font, bank, program);
    assert.equal(controls.attenuation(127), 0, name);
    assert.ok(Math.abs(controls.attenuation(64) - 9.92) < 0.05, `${name}: half of controller 2 is about 10 dB down`);
    assert.ok(voicesFor(font, bank, program, 60, 64).length >= 1);
  }
  const violin = controlsOf(font, 17, 40), viola = controlsOf(font, 17, 41), cello = controlsOf(font, 17, 42);
  assert.ok(Math.abs(violin.cutoff(127) - 19912) < 5 && Math.abs(violin.cutoff(0) - 4978) < 5); // brighter as it is louder
  assert.equal(viola.cutoff, null); // the viola is only louder
  assert.ok(Math.abs(violin.vibratoHz - 8.18) < 0.01 && Math.abs(cello.vibratoHz - 5.0) < 0.01);
  // a note that begins softly comes in slowly (the velocity moves the attack), one struck hard at once
  const soft = voicesFor(font, 17, 40, 67, 20)[0].attack, hard = voicesFor(font, 17, 40, 67, 127)[0].attack;
  assert.ok(soft > 0.1 && soft < 0.6 && hard < 0.01, `attack ${soft} and ${hard}`);
});
