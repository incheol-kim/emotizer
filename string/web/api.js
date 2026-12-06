// What the page asks of its server (string_emotizer/server.py). The server keeps nothing: every
// request carries the MIDI file's bytes (base64) and the state.

import { getLanguage, t } from './i18n.js';

async function call(path, body) {
  // (every request says the page's language: the server answers in it)
  const options = body === undefined ? { headers: { 'X-Language': getLanguage() } } : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Language': getLanguage() }, body: JSON.stringify(body),
  };
  let answer;
  try {
    answer = await fetch(path, options);
  } catch {
    throw new Error(t('net.down'));
  }
  const said = await answer.json().catch(() => null);
  if (!answer.ok) throw new Error((said && said.error) || t('net.status', { status: answer.status }));
  if (said === null) throw new Error(t('net.unreadable')); // (never taken for an empty answer)
  return said;
}

export const api = {
  status: () => call('/api/status'),
  open: (body) => call('/api/open', body),
  render: (midi, state) => call('/api/render', { midi, state }),
  cc: (midi, state, cc) => call('/api/cc', { midi, state, cc }),
  save: (body) => call('/api/save', body),
  // What the owner made with the program, kept by the server on disk: libraries and a style of one's own.
  libraries: () => call('/api/libraries', {}),
  addLibrary: (body) => call('/api/library/add', body), // {name} or {restore}
  removeLibrary: (name, keep) => call('/api/library/remove', { name, keep }),
  probe: (name, family, cc) => call('/api/library/probe', { name, family, cc }),
  measure: (name) => call('/api/library/measure', { name }),
  showFolder: (body) => call('/api/folder', body), // {library} or {material: true}
  personal: () => call('/api/personal', {}),
  learn: (cc) => call('/api/personal/learn', { cc }),
  train: (cc) => call('/api/personal/train', { cc }),
};

// The SoundFont that comes with the program (40 MB), for playing the piece with its samples.
api.soundfont = async () => {
  let answer;
  try {
    answer = await fetch('/api/soundfont', { headers: { 'X-Language': getLanguage() } });
  } catch {
    throw new Error(t('net.down'));
  }
  if (!answer.ok) throw new Error(t('sf.missing'));
  return answer.arrayBuffer();
};

// The bytes of a file as base64 (in pieces: a long argument list overflows the stack).
export function toBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = '';
  for (let at = 0; at < bytes.length; at += 0x8000) {
    text += String.fromCharCode.apply(null, bytes.subarray(at, at + 0x8000));
  }
  return btoa(text);
}
