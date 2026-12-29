import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { PHILOSOPHERS } from '../three3d/philosophers.js';
import { emotions, loadPortrait, portraitURL } from './SocratesPortrait.js';

test('each speaker has six WebP faces and retained fallbacks', () => {
  let bytes = 0;
  for (const {id} of PHILOSOPHERS) {
    for (const emotion of emotions) {
      const path = new URL('../../public/' + portraitURL(emotion, id), import.meta.url);
      const data = readFileSync(path);
      assert.equal(data.toString('ascii', 8, 12), 'WEBP');
      bytes += data.length;
      const fallback = new URL(path.href.replace(/webp$/, id === 'socrates' ? 'png' : 'jpg'));
      assert.ok(readFileSync(fallback).length);
    }
  }
  assert.equal(PHILOSOPHERS.length * emotions.length, 72);
  assert.ok(bytes < 7_000_000);
});

test('concurrent loads share an asset and one failed WebP does not disable other faces', async () => {
  const urls = [];
  globalThis.Image = class {
    set src(url) {
      urls.push(url);
      this.url = url;
      queueMicrotask(() => url.endsWith('laughing.webp') ? this.onerror() : this.onload());
    }
    get src() { return this.url; }
  };
  try {
    const first = loadPortrait('laughing', 'plato');
    assert.equal(first, loadPortrait('laughing', 'plato'));
    assert.match((await first).src, /laughing\.jpg$/);
    assert.equal(urls.length, 2);
    assert.match((await loadPortrait('thinking', 'plato')).src, /thinking\.webp$/);
    assert.match(portraitURL('laughing', 'socrates'), /webp$/);
  } finally {
    delete globalThis.Image;
  }
});
