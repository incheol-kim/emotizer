// Playback: there to hear what the three curves do. Two sounds to choose from:
//
// - "synth": a small string synthesizer (two sawtooth oscillators a note);
// - "soundfont": the samples of a SoundFont (MuseScore_General, which comes with the program):
//   a solo violin, viola, cello or contrabass for a track that is one player, the string
//   ensemble for a section.
//
// Either way each track that is on plays through its own chain: its notes -> a low-pass filter
// and a gain that M sets (the dynamic layer: brighter and somewhat louder) -> a gain that E sets
// (the volume, down to silence). V sets how deep a vibrato oscillator moves the pitch. "Without
// CC" plays the same notes with the three at fixed values.
//
// With the SoundFont the three curves go to the controllers the SoundFont itself has for what
// they mean, which are not the numbers they are saved under (those are for sample libraries):
//
//   E (saved as CC11) -> controller 11, the volume: the same in a SoundFont;
//   M (saved as CC1)  -> controller 2 of the presets called "Expr.", which is their dynamics
//                        while a note sounds: louder, and for most of them brighter. (Controller 1
//                        is the vibrato in a SoundFont, so M must not go there.) M's value where
//                        a note begins is also taken for how hard the note begins, which chooses
//                        the sample layer (the cello has a soft, a middle and a loud one) and how
//                        fast the note comes in;
//   V (saved as CC21) -> controller 1, the depth of the preset's own vibrato (up to 50 cents
//                        either way, at the preset's own rate).
//
// The page plays the samples itself, so no controller is sent anywhere: what each of these
// controllers does is read from the SoundFont (soundfont.js: controlsOf) and done here.
//
// Controller events are applied as steps, as an instrument receives them.

import { firstAtOrAfter, valueAt } from './geometry.js';
import { controlsOf, parseSoundFont, samplesOf, voicesFor } from './soundfont.js';

const AHEAD = 0.35; // seconds scheduled ahead of the clock
const AHEAD_HIDDEN = 2.5; // the same while the page is hidden: a browser lets a hidden page's timers run once a second only
const EVERY = 60; // milliseconds between looks ahead
const ATTACK = 0.07, RELEASE = 0.14; // of a synthesizer's note, seconds
export const USUAL_VOLUME = 0.7; // where the volume slider stands when nothing was chosen: the sound as it is made

// What the instrument plays at when nothing says otherwise ("without CC", or a curve that is empty).
const FIXED = { E: 100, M: 84, V: 0 };

// For each instrument: how the synthesizer plays it, and the SoundFont's presets for it as
// [bank, program]: `solo` for a track that is one player, `section` for a section (MuseScore_General's
// expressive presets: the solo instruments in bank 17, an ensemble of its own for each section).
const INSTRUMENT = {
  vn1: { lowest: 55, bright: 1.3, rate: 6.3, pan: -0.45, solo: [17, 40], section: [21, 48] },
  vn2: { lowest: 55, bright: 1.2, rate: 6.2, pan: -0.15, solo: [17, 40], section: [26, 48] },
  va: { lowest: 48, bright: 1.05, rate: 6.0, pan: 0.12, solo: [17, 41], section: [31, 48] },
  vc: { lowest: 36, bright: 0.9, rate: 5.7, pan: 0.35, solo: [17, 42], section: [41, 48] },
  cb: { lowest: 23, bright: 0.7, rate: 5.2, pan: 0.5, solo: [17, 43], section: [51, 48] },
};
const SAMPLE_LEVEL = 0.5; // how loud a sample is played, so that the SoundFont stands about where the synthesizer does
const VIBRATO_OF_CC1 = 50; // cents either way at the top of controller 1: the SoundFont standard's vibrato
const OPEN = 19000; // hertz: where a filter stands that takes nothing away

// How a controller value moves the synthesizer's sound.
const volumeOf = (e) => (e / 127) ** 2; // E: the square law of MIDI volume (a SoundFont's controller 11 has the same)
const layerGainOf = (m) => 10 ** ((-14 + (14 * m) / 127) / 20); // M: from 14 dB down to full
const cutoffOf = (m, bright) => 350 * bright * 2 ** ((m / 127) * 4.2); // M: from dark to open
const centsOf = (v) => (v / 127) * 38; // V: the vibrato's depth either way

function impulse(ctx, seconds) {
  // A room: noise that dies away, made once.
  const length = Math.round(ctx.sampleRate * seconds);
  const buffer = ctx.createBuffer(2, length, ctx.sampleRate);
  for (let channel = 0; channel < 2; channel++) {
    const data = buffer.getChannelData(channel);
    for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / length) ** 3;
  }
  return buffer;
}

export class Player {
  constructor() {
    this.ctx = null;
    this.playing = false;
    this.withCC = true;
    this.sound = 'synth'; // or 'soundfont', once a SoundFont was given (loadFont)
    this.font = null;
    this.buffers = new Map(); // the SoundFont's samples that were made ready, by their place in the font
    this.level = USUAL_VOLUME;
    this.tracks = [];
    this.onEnd = () => {};
    // A page that is hidden has its timers slowed: what is coming is looked at once more as it goes.
    document.addEventListener('visibilitychange', () => this._look());
  }

  // The audio context and what every chain plays into, made at the first use (a browser wants a
  // press of the user before sound).
  _context() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.out = this.ctx.createDynamicsCompressor();
      const master = this.ctx.createGain();
      master.gain.value = 0.3;
      const room = this.ctx.createConvolver();
      room.buffer = impulse(this.ctx, 1.9);
      const wet = this.ctx.createGain();
      wet.gain.value = 0.22;
      this.volume = this.ctx.createGain(); // the listener's own volume, after everything
      this.volume.gain.value = (this.level / USUAL_VOLUME) ** 2;
      this.volume.connect(this.ctx.destination);
      this.out.connect(master).connect(this.volume);
      this.out.connect(room).connect(wet).connect(this.volume);
    }
    this.ctx.resume();
    return this.ctx;
  }

  // The volume of what is heard, 0 to 1 (the slider): at its usual place the sound as it is made.
  setVolume(level) {
    this.level = level;
    if (this.volume) this.volume.gain.setTargetAtTime((level / USUAL_VOLUME) ** 2, this.ctx.currentTime, 0.02);
  }

  // A SoundFont's bytes, read: from now on "soundfont" can be played. Throws when they are none.
  loadFont(bytes) {
    this.font = parseSoundFont(bytes);
    this.fontBytes = bytes;
    this.buffers.clear();
  }

  // The SoundFont's preset a track is played with, [bank, program]: its solo instrument, or its section's ensemble.
  _preset(state) {
    return INSTRUMENT[state.instrument][state.solo ? 'solo' : 'section'];
  }

  // Makes the samples ready that the piece's tracks will play (nothing to do for the
  // synthesizer). `said(done, of)` is told how far it is.
  async prepare(piece, said = () => {}) {
    if (this.sound !== 'soundfont' || !this.font) return;
    const ctx = this._context();
    const wanted = new Set();
    for (const track of piece.doc.tracks) {
      const state = piece.project.tracks[track.id];
      if (!state.on || state.removed) continue;
      for (const place of samplesOf(this.font, ...this._preset(state))) if (!this.buffers.has(place)) wanted.add(place);
    }
    const places = [...wanted];
    for (let first = 0; first < places.length; first += 8) { // a few at a time
      said(first, places.length);
      await Promise.all(places.slice(first, first + 8).map(async (place) => {
        this.buffers.set(place, await this._decode(ctx, place));
      }));
    }
  }

  // A sample of the SoundFont as sound: an Ogg Vorbis stream decoded by the browser, or 16-bit points.
  async _decode(ctx, place) {
    const sample = this.font.samples[place], [offset] = this.font.smpl;
    if (this.font.compressed) return ctx.decodeAudioData(this.fontBytes.slice(offset + sample.start, offset + sample.end));
    const points = new Int16Array(this.fontBytes.slice(offset + 2 * sample.start, offset + 2 * sample.end));
    const buffer = ctx.createBuffer(1, Math.max(points.length, 1), sample.rate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < points.length; i++) data[i] = points[i] / 32768;
    return buffer;
  }

  // Begins at a tick. piece: {doc, tempo, project} as the page holds them now, and `music`: for a
  // track, whether each of its notes is music (what is not, a key switch say, is not played).
  play(piece, fromTick) {
    this.stop();
    this._context();
    const { doc, tempo, project, music } = piece;
    this.tempo = tempo;
    this.fromSeconds = tempo.seconds(fromTick);
    this.startedAt = this.ctx.currentTime + 0.08;
    this.endSeconds = tempo.seconds(doc.length) + 0.6;
    this.sampled = this.sound === 'soundfont' && this.font !== null;
    this.tracks = [];
    for (const track of doc.tracks) {
      const state = project.tracks[track.id];
      if (!state.on || state.removed) continue;
      this.tracks.push(this._chain(track, state, project.lanes[track.id], music ? music(track) : null));
    }
    this.playing = true;
    this._look();
    this.timer = setInterval(() => this._look(), EVERY);
  }

  _chain(track, state, lanes, music) {
    const ctx = this.ctx, kind = INSTRUMENT[state.instrument];
    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.Q.value = 0.6;
    const layer = ctx.createGain(), volume = ctx.createGain(), pan = ctx.createStereoPanner();
    pan.pan.value = kind.pan;
    filter.connect(layer).connect(volume).connect(pan).connect(this.out);
    const lfo = ctx.createOscillator(), depth = ctx.createGain();
    // With the SoundFont: the preset this track is played with, and what its controllers do.
    const preset = this.sampled ? this._preset(state) : null;
    const controls = preset && controlsOf(this.font, ...preset);
    lfo.frequency.value = controls ? controls.vibratoHz : kind.rate;
    lfo.connect(depth);
    lfo.start();
    const seconds = (events) => events.map(([tick, value]) => [this.tempo.seconds(tick), value]);
    const chain = {
      kind, filter, layer, volume, depth, lfo, voices: new Set(),
      preset: controls ? preset : null, controls,
      notes: track.notes.filter((note, place) => (music ? music[place] : note[2] >= kind.lowest))
        .map(([tick, length, pitch, velocity]) => [this.tempo.seconds(tick), this.tempo.seconds(tick + length), pitch, velocity]),
      curves: { E: seconds(lanes.E.events), M: seconds(lanes.M.events), V: seconds(lanes.V.events) },
      next: {},
    };
    chain.nextNote = firstAtOrAfter(chain.notes, this.fromSeconds);
    for (let i = 0; i < chain.nextNote; i++) { // a note that is sounding where the playing begins
      if (chain.notes[i][1] > this.fromSeconds + 0.05) this._voice(chain, chain.notes[i], this.fromSeconds);
    }
    this._set(chain, this.fromSeconds, this.startedAt);
    return chain;
  }

  // Sets a chain to what the controllers say at a moment, and looks on from there.
  _set(chain, seconds, when) {
    for (const attr of ['E', 'M', 'V']) {
      const events = chain.curves[attr];
      const said = this.withCC ? valueAt(events, seconds) : null;
      this._apply(chain, attr, said ?? FIXED[attr], when, true);
      chain.next[attr] = firstAtOrAfter(events, seconds + 1e-9);
    }
  }

  _apply(chain, attr, value, when, clear = false) {
    const set = (param, target) => {
      if (clear) param.cancelScheduledValues(when);
      param.setValueAtTime(target, when);
    };
    const { controls } = chain;
    if (attr === 'E') set(chain.volume.gain, volumeOf(value));
    else if (attr === 'V') set(chain.depth.gain, controls ? (value / 127) * VIBRATO_OF_CC1 : centsOf(value));
    else if (controls) { // M as the SoundFont's dynamics controller: as loud and as bright as the preset says for that value
      set(chain.layer.gain, 10 ** (-controls.attenuation(value) / 20));
      set(chain.filter.frequency, controls.cutoff ? Math.min(controls.cutoff(value), OPEN) : OPEN);
    } else {
      set(chain.layer.gain, layerGainOf(value));
      set(chain.filter.frequency, Math.min(cutoffOf(value, chain.kind.bright), 18000));
    }
  }

  // A note begins to sound: with the synthesizer or with the SoundFont's samples. A voice is
  // {gains, sources}: what is let down when the playing stops, and what is stopped.
  _voice(chain, note, from) {
    const voice = chain.preset === null ? this._synthVoice(chain, note, from) : this._sampleVoice(chain, note, from);
    if (!voice.sources.length) return;
    chain.voices.add(voice);
    voice.sources[voice.sources.length - 1].onended = () => { // a note that is over lets go of everything it held
      for (const gain of voice.gains) gain.disconnect();
      for (const source of voice.sources) {
        try { chain.depth.disconnect(source.detune); } catch { /* already let go */ }
      }
      chain.voices.delete(voice);
    };
  }

  _synthVoice(chain, [start, end, pitch, velocity], from) {
    const ctx = this.ctx;
    const at = (seconds) => this.startedAt + (seconds - this.fromSeconds);
    const begin = at(Math.max(start, from)), finish = at(end);
    const envelope = ctx.createGain();
    const level = 0.11 * (0.55 + (0.45 * velocity) / 127);
    envelope.gain.setValueAtTime(0, begin);
    envelope.gain.linearRampToValueAtTime(level, begin + ATTACK);
    envelope.gain.setValueAtTime(level, Math.max(finish, begin + ATTACK));
    envelope.gain.linearRampToValueAtTime(0, Math.max(finish, begin + ATTACK) + RELEASE);
    envelope.connect(chain.filter);
    const oscillators = [-6, 7].map((cents) => {
      const oscillator = ctx.createOscillator();
      oscillator.type = 'sawtooth';
      oscillator.frequency.value = 440 * 2 ** ((pitch - 69) / 12);
      oscillator.detune.value = cents;
      chain.depth.connect(oscillator.detune);
      oscillator.connect(envelope);
      oscillator.start(begin);
      oscillator.stop(Math.max(finish, begin + ATTACK) + RELEASE + 0.02);
      return oscillator;
    });
    return { gains: [envelope], sources: oscillators };
  }

  // The SoundFont's samples for a note, each under its own envelope as the SoundFont says it.
  _sampleVoice(chain, [start, end, pitch, velocity], from) {
    const ctx = this.ctx;
    const at = (seconds) => this.startedAt + (seconds - this.fromSeconds);
    const begin = at(Math.max(start, from)), finish = at(end);
    // How hard the note begins chooses its layer: M's value at that moment when M is drawn and
    // heard (that is what M means), else the note's own velocity.
    const drawn = this.withCC ? valueAt(chain.curves.M, start) : null;
    const hardness = Math.max(1, Math.min(127, Math.round(drawn ?? velocity)));
    const gains = [], sources = [];
    for (const voice of voicesFor(this.font, ...chain.preset, pitch, hardness)) {
      const buffer = this.buffers.get(voice.sample);
      if (!buffer) continue;
      const sample = this.font.samples[voice.sample];
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.playbackRate.value = 2 ** (voice.cents / 1200);
      if (voice.loops) {
        source.loop = true;
        source.loopStart = voice.loopStart / sample.rate;
        source.loopEnd = voice.loopEnd / sample.rate;
      }
      const gain = ctx.createGain(), pan = ctx.createStereoPanner();
      pan.pan.value = voice.pan;
      const top = SAMPLE_LEVEL * 10 ** (-voice.attenuation / 20);
      const rises = begin + voice.delay, risen = rises + Math.max(voice.attack, 0.005), held = risen + voice.hold;
      gain.gain.setValueAtTime(0, begin);
      gain.gain.setValueAtTime(0, rises);
      gain.gain.linearRampToValueAtTime(top, risen);
      if (voice.sustain > 0.5) { // it falls to where it stays while the note is held
        gain.gain.setValueAtTime(top, held);
        gain.gain.setTargetAtTime(top * 10 ** (-Math.min(voice.sustain, 96) / 20), held, Math.max(voice.decay, 0.02) / 4);
      }
      const lets = Math.max(finish, held), release = Math.min(Math.max(voice.release, 0.04), 3);
      gain.gain.setTargetAtTime(0, lets, release / 4);
      source.connect(gain).connect(pan).connect(chain.filter);
      chain.depth.connect(source.detune);
      source.start(begin, Math.min(voice.start / sample.rate, Math.max(buffer.duration - 0.01, 0)));
      source.stop(lets + release * 1.5 + 0.05);
      gains.push(gain);
      sources.push(source);
    }
    return { gains, sources };
  }

  _look() {
    if (!this.playing) return;
    const now = this.seconds();
    const until = now + (document.hidden ? AHEAD_HIDDEN : AHEAD);
    const at = (seconds) => this.startedAt + (seconds - this.fromSeconds);
    for (const chain of this.tracks) {
      while (chain.nextNote < chain.notes.length && chain.notes[chain.nextNote][0] < until) {
        this._voice(chain, chain.notes[chain.nextNote++], this.fromSeconds);
      }
      if (!this.withCC) continue;
      for (const attr of ['E', 'M', 'V']) {
        const events = chain.curves[attr];
        while (chain.next[attr] < events.length && events[chain.next[attr]][0] < until) {
          const [seconds, value] = events[chain.next[attr]++];
          this._apply(chain, attr, value, Math.max(at(seconds), this.ctx.currentTime));
        }
      }
    }
    if (now > this.endSeconds) {
      this.stop();
      this.onEnd();
    }
  }

  // Where the playing is, in seconds of the piece.
  seconds() {
    if (!this.playing) return this.fromSeconds ?? 0;
    return this.fromSeconds + Math.max(0, this.ctx.currentTime - this.startedAt);
  }

  tick() {
    return this.tempo ? this.tempo.ticks(this.seconds()) : 0;
  }

  // Switches between the curves and the fixed values, while playing too.
  setWithCC(on) {
    this.withCC = on;
    if (!this.playing) return;
    const now = this.seconds();
    for (const chain of this.tracks) this._set(chain, now, this.ctx.currentTime);
  }

  stop() {
    if (!this.playing) return;
    this.fromSeconds = this.seconds();
    this.playing = false;
    clearInterval(this.timer);
    const now = this.ctx.currentTime;
    for (const chain of this.tracks) {
      for (const voice of chain.voices) {
        for (const param of voice.gains.map((gain) => gain.gain)) { // held where it is and let down from there (not from the note's full level)
          if (param.cancelAndHoldAtTime) param.cancelAndHoldAtTime(now);
          else { const held = param.value; param.cancelScheduledValues(now); param.setValueAtTime(held, now); }
          param.setTargetAtTime(0, now, 0.03);
        }
        for (const source of voice.sources) source.stop(now + 0.2);
      }
      chain.lfo.stop(now + 0.3);
    }
    this.tracks = [];
  }
}
