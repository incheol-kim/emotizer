// The words of the page in three languages (web/i18n.js): node --test web-tests/
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';

import { LANGUAGES, TEXT, firstLanguage, getLanguage, setLanguage, t } from '../web/i18n.js';

const read = (name) => fs.readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8');
const fields = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((found) => found[1]).sort().join(',');

test('every sentence is there in Korean, English and Japanese, with the same words to fill in', () => {
  assert.deepEqual(Object.keys(LANGUAGES), ['ko', 'en', 'ja']);
  const keys = Object.keys(TEXT.ko).sort();
  for (const language of ['en', 'ja']) assert.deepEqual(Object.keys(TEXT[language]).sort(), keys, language);
  for (const key of keys) {
    for (const language of ['ko', 'en', 'ja']) assert.ok(TEXT[language][key].trim().length > 0, `${language} ${key}`);
    assert.equal(fields(TEXT.en[key]), fields(TEXT.ko[key]), `en ${key}`);
    assert.equal(fields(TEXT.ja[key]), fields(TEXT.ko[key]), `ja ${key}`);
  }
});

test('a sentence is said in the language that is set, its words filled in', () => {
  setLanguage('en');
  assert.equal(t('saved', { path: 'C:/a.mid' }), 'Saved: C:/a.mid');
  setLanguage('ja');
  assert.equal(t('saved', { path: 'C:/a.mid' }), '保存しました: C:/a.mid');
  setLanguage('ko');
  assert.equal(t('saved', { path: 'C:/a.mid' }), '저장했습니다: C:/a.mid');
  assert.equal(t('cc.saved', { a: 'M', number: 2 }), 'M는 CC2로 저장됩니다');
  assert.equal(t('no.such.key'), 'no.such.key');
  assert.equal(setLanguage('xx'), 'en'); // a language the page has not: English
  assert.equal(getLanguage(), 'en');
  setLanguage('ko');
});

test('the language to begin with: the one chosen, else the browser\'s, else English', () => {
  assert.equal(firstLanguage('ja', 'ko-KR'), 'ja');
  assert.equal(firstLanguage(null, 'ko-KR'), 'ko');
  assert.equal(firstLanguage(null, 'ja'), 'ja');
  assert.equal(firstLanguage('xx', 'fr-FR'), 'en');
  assert.equal(firstLanguage(null, undefined), 'en');
});

test('every key the page names is in the list, and every key of the list is named by the page', () => {
  const html = read('index.html'), scripts = ['app.js', 'api.js', 'tips.js'].map(read).join('\n');
  const named = new Set();
  for (const found of html.matchAll(/data-(?:i18n|i18n-html|i18n-placeholder|tip)="([^"]+)"/g)) named.add(found[1]);
  for (const found of scripts.matchAll(/\bt\(\s*'([^']+)'/g)) named.add(found[1]);
  for (const key of named) assert.ok(key in TEXT.ko, `the page names '${key}', which is not in the list`);
  // keys that are put together where they are used: `family.${…}`, 'cc.use.' + number …
  const families = [...scripts.matchAll(/\bt\(\s*`([a-z.-]+\.)\$\{/g)].map((found) => found[1]);
  assert.ok(families.length >= 4);
  for (const key of Object.keys(TEXT.ko)) {
    assert.ok(named.has(key) || families.some((family) => key.startsWith(family)), `'${key}' is in the list and nowhere in the page`);
  }
  assert.ok(!/[가-힣]/.test(scripts.replace(/\/\/.*$/gm, '')), 'a Korean sentence is still written into a script');
  assert.ok(!/\btitle=/.test(html) && !/\.title\s*=/.test(read('app.js').replace(/document\.title/g, '')), "a browser's own tooltip is still set");
});
