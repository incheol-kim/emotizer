// A page in a headless browser (Edge or Chrome on this computer), driven over the DevTools
// protocol: what page_check.mjs (a look at the page) and manual_shots.mjs (the manual's pictures)
// both stand on.
//
//   const page = await openPage(url, { width: 1600, height: 950, wait: 2 });
//   await page.evaluate('emotizer.S.doc.tracks.length')     the value of an expression in the page (a promise is awaited)
//   await page.click('#render')                              the real mouse, on the middle of the element
//   await page.key('Space')                                  a real key
//   await page.shot('out.webp', { selector: '#controls' })   a picture: of the window, or of an element's box
//   page.complaints                                          what the page threw or logged as an error
//   await page.close()
//
// Inside an expression, `await pause(0.5)` waits and `window.emotizer` holds the page's state.

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const pause = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));

function browserFile() {
  const found = [
    process.env.BROWSER,
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome', '/usr/bin/chromium',
  ].filter((file) => file && fs.existsSync(file));
  if (!found.length) throw new Error('no Edge or Chrome was found (BROWSER names one)');
  return found[0];
}

export async function openPage(url, { width = 1600, height = 950, wait = 2 } = {}) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'page-check-'));
  const browser = spawn(browserFile(), [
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
  // (An answer that does not come within a minute is an error here, not a wait without end.)
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++last;
    const late = setTimeout(() => { waiting.delete(id); reject(new Error(`${method} was not answered within a minute`)); }, 60000);
    waiting.set(id, { resolve: (value) => { clearTimeout(late); resolve(value); }, reject: (error) => { clearTimeout(late); reject(error); } });
    socket.send(JSON.stringify({ id, method, params }));
  });

  const size = async (w, h) => send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
  const prepare = () => send('Runtime.evaluate', { expression: 'window.pause = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000))' });
  // Kept in front and in focus: a headless page goes "hidden" after some seconds, and then its
  // timers run once a second, it draws no frame, and a picture is waited for without end. Said
  // again after every navigation (another site is another process, which knows nothing of it).
  const awake = async () => {
    await send('Emulation.setFocusEmulationEnabled', { enabled: true });
    await send('Page.bringToFront');
  };
  const go = async (to, seconds = wait) => {
    await send('Page.navigate', { url: to });
    await awake();
    await pause(seconds);
    await prepare();
  };

  // The value of an expression in the page. What it throws is thrown here, as the page describes it.
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await send('Runtime.evaluate', {
      expression: `(async () => (${expression}))()`, awaitPromise: true, returnByValue: true,
    });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
    return result.value;
  };
  const middle = (selector) => evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()`);

  const page = {
    complaints,
    pause,
    evaluate,
    go,
    size,
    // The mouse moved to a place (what hovering shows), and pressed there.
    async move(x, y) { await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y }); },
    async hover(selector) { const [x, y] = await middle(selector); await page.move(x, y); },
    async click(selector) {
      const [x, y] = await middle(selector);
      for (const type of ['mousePressed', 'mouseReleased']) {
        await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
      }
      await pause(0.15);
    },
    // A real key: Space, Enter, ArrowLeft, KeyZ ... (what a key does where the focus is cannot be
    // seen with events a script makes).
    async key(code) {
      const key = code === 'Space' ? ' ' : code.replace(/^Key/, '').toLowerCase();
      const common = { code, key, windowsVirtualKeyCode: code === 'Space' ? 32 : code === 'Enter' ? 13 : 0 };
      await send('Input.dispatchKeyEvent', { type: 'keyDown', ...common, text: code === 'Space' ? ' ' : undefined });
      await send('Input.dispatchKeyEvent', { type: 'keyUp', ...common });
      await pause(0.15);
    },
    // A picture into `file` (.png, .webp or .jpg by its name). `selector`: only that element's box,
    // `pad` pixels more on every side; `clip`: [x, y, width, height] of the window. Returns the
    // picture's size.
    async shot(file, { selector = null, pad = 0, clip = null, quality = 82 } = {}) {
      const kind = /\.webp$/i.test(file) ? 'webp' : /\.jpe?g$/i.test(file) ? 'jpeg' : 'png';
      let box = clip;
      if (selector) {
        box = await evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()`);
        box = [box[0] - pad, box[1] - pad, box[2] + 2 * pad, box[3] + 2 * pad];
      }
      const params = { format: kind };
      if (kind !== 'png') params.quality = quality;
      if (box) {
        const [x, y] = [Math.max(0, Math.floor(box[0])), Math.max(0, Math.floor(box[1]))];
        params.clip = { x, y, width: Math.ceil(box[0] + box[2]) - x, height: Math.ceil(box[1] + box[3]) - y, scale: 1 };
      }
      await send('Page.bringToFront');
      const { data } = await send('Page.captureScreenshot', params);
      fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
      fs.writeFileSync(file, Buffer.from(data, 'base64'));
      return params.clip ? [params.clip.width, params.clip.height] : await evaluate('[innerWidth, innerHeight]');
    },
    async close() {
      socket.close();
      browser.kill();
      await pause(0.3);
      fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
    },
  };

  await send('Runtime.enable');
  await send('Log.enable');
  await send('Page.enable');
  await size(width, height);
  await go(url);
  return page;
}
