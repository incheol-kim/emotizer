// Looks at the page in a headless browser (Edge or Chrome on this computer): a picture, values,
// and whatever the page's console complained of.
//
//   node tools/dev/page_check.mjs <url> [--wait=2] [--size=1600x950] [--shot=<png>]
//        [--eval=<expression>] [--click=<selector>] [--key=<code>] ...
//
// --eval, --click and --key are done in the order they are written, after the wait. An --eval is
// a JavaScript expression run in the page; a promise is awaited and the value printed as JSON.
// `window.emotizer` holds the page's state (S) and its player; `await pause(0.5)` waits inside an
// expression. --click presses the real mouse on the middle of the element, --key presses a real
// key (Space, Enter, ArrowLeft, KeyZ ...): what a key or a press does where the focus is cannot
// be seen with events a script makes. The picture is taken last.
// The command ends with status 1 when the page threw an error or logged one.

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const args = process.argv.slice(2);
const url = args.find((word) => !word.startsWith('--'));
const option = (name, otherwise) => {
  const found = args.find((word) => word.startsWith(`--${name}=`));
  return found ? found.slice(name.length + 3) : otherwise;
};
if (!url) {
  console.error('usage: node tools/dev/page_check.mjs <url> [--wait=2] [--size=1600x950] [--shot=<png>] [--eval=<expression>]...');
  process.exit(2);
}
const steps = args.filter((word) => /^--(eval|click|key)=/.test(word))
  .map((word) => ({ kind: word.slice(2, word.indexOf('=')), what: word.slice(word.indexOf('=') + 1) }));
const [width, height] = option('size', '1600x950').split('x').map(Number);

const browsers = [
  process.env.BROWSER,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome', '/usr/bin/chromium',
].filter((file) => file && fs.existsSync(file));
if (!browsers.length) {
  console.error('no Edge or Chrome was found (BROWSER names one)');
  process.exit(2);
}

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'page-check-'));
const browser = spawn(browsers[0], [
  '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--disable-gpu',
  '--autoplay-policy=no-user-gesture-required', '--mute-audio', `--window-size=${width},${height}`, 'about:blank',
], { stdio: ['ignore', 'ignore', 'pipe'] });

const listening = await new Promise((resolve, reject) => {
  let said = '';
  browser.stderr.on('data', (chunk) => {
    said += chunk;
    const found = /DevTools listening on (ws:\/\/[^\s]+)/.exec(said);
    if (found) resolve(found[1]);
  });
  browser.on('exit', () => reject(new Error(`the browser ended: ${said.slice(0, 400)}`)));
  setTimeout(() => reject(new Error('the browser did not start in 20 seconds')), 20000);
});
const port = new URL(listening).port;
const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const socket = new WebSocket(pages.find((page) => page.type === 'page').webSocketDebuggerUrl);
await new Promise((resolve) => socket.addEventListener('open', resolve));

let last = 0;
const waiting = new Map();
const complaints = [];
socket.addEventListener('message', ({ data }) => {
  const message = JSON.parse(data);
  if (message.id && waiting.has(message.id)) {
    const { resolve, reject } = waiting.get(message.id);
    waiting.delete(message.id);
    if (message.error) reject(new Error(message.error.message)); else resolve(message.result);
  } else if (message.method === 'Runtime.exceptionThrown') {
    const details = message.params.exceptionDetails;
    complaints.push(`threw: ${details.exception?.description || details.text} (${details.url || ''}:${details.lineNumber})`);
  } else if (message.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(message.params.type)) {
    complaints.push(`console.${message.params.type}: ${message.params.args.map((a) => a.value ?? a.description).join(' ')}`);
  } else if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') {
    complaints.push(`log: ${message.params.entry.text} (${message.params.entry.url || ''})`);
  }
});
const send = (method, params = {}) => new Promise((resolve, reject) => {
  waiting.set(++last, { resolve, reject });
  socket.send(JSON.stringify({ id: last, method, params }));
});
const pause = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));

let status = 0;
try {
  await send('Runtime.enable');
  await send('Log.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
  // Kept in front and in focus: a headless page goes "hidden" after some seconds, and then its
  // timers run once a second and a longer check sees a page that has all but stopped.
  await send('Emulation.setFocusEmulationEnabled', { enabled: true });
  await send('Page.bringToFront');
  await send('Page.navigate', { url });
  await pause(Number(option('wait', '2')));
  await send('Runtime.evaluate', { expression: 'window.pause = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000))' });
  for (const { kind, what } of steps) {
    if (kind === 'key') {
      const key = what === 'Space' ? ' ' : what.replace(/^Key/, '').toLowerCase();
      const common = { code: what, key, windowsVirtualKeyCode: what === 'Space' ? 32 : what === 'Enter' ? 13 : 0 };
      await send('Input.dispatchKeyEvent', { type: 'keyDown', ...common, text: what === 'Space' ? ' ' : undefined });
      await send('Input.dispatchKeyEvent', { type: 'keyUp', ...common });
      await pause(0.15);
      continue;
    }
    if (kind === 'click') {
      const { result } = await send('Runtime.evaluate', {
        expression: `(() => { const r = document.querySelector(${JSON.stringify(what)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()`,
        returnByValue: true,
      });
      const [x, y] = result.value;
      for (const type of ['mousePressed', 'mouseReleased']) {
        await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
      }
      await pause(0.15);
      continue;
    }
    const expression = what;
    const { result, exceptionDetails } = await send('Runtime.evaluate', {
      expression: `(async () => (${expression}))()`, awaitPromise: true, returnByValue: true,
    });
    if (exceptionDetails) {
      console.log(`! ${expression}\n  ${exceptionDetails.exception?.description || exceptionDetails.text}`);
      status = 1;
    } else {
      console.log(JSON.stringify(result.value));
    }
  }
  const shot = option('shot', null);
  if (shot) {
    const { data } = await send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(shot, Buffer.from(data, 'base64'));
  }
  for (const complaint of complaints) console.log(`! ${complaint}`);
  if (complaints.length) status = 1;
} finally {
  socket.close();
  browser.kill();
  await pause(0.3);
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
}
process.exit(status);
