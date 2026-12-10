// Re-plays captured frames on an exact 30 fps grid into a canvas in Edge (at 1/SLOW speed so the
// encoder keeps every frame) and records H.264 MP4. mp4fix.py then sets true 30 fps timing.
import { chromium } from 'file:///D:/Landmark/HIMS/himstrio-frontend/node_modules/.pnpm/playwright@1.58.2/node_modules/playwright/index.mjs';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
const FPS = 30, SLOW = +(process.env.SLOW || 2), BR = +(process.env.BR || 1300000);
const { list, marks, done } = JSON.parse(fs.readFileSync('frames/frames.json', 'utf8'));
const T0 = list[0].t;
const m = Object.fromEntries(marks.map(x => [x.ch, x.t]));
const OUTDIR = 'D:/Landmark/HIMS/website-mockup/video';
const jobs = [
  { name: 'trio-hims-walkthrough.mp4', a: T0, b: done + 0.3 },
  { name: 'trio-hims-1-register.mp4', a: m[0], b: m[1] },
  { name: 'trio-hims-2-opd-visit.mp4', a: m[1], b: m[2] },
  { name: 'trio-hims-3-emr-prescription.mp4', a: m[2], b: m[3] },
  { name: 'trio-hims-4-payment.mp4', a: m[3], b: m.end },
];
const b = await chromium.launch({ channel: 'msedge' });
const p = await b.newPage({ viewport: { width: 800, height: 450 } });
await p.route('http://enc.local/**', async (route) => {
  const u = new URL(route.request().url());
  if (u.pathname === '/') return route.fulfill({ contentType: 'text/html', body: '<!DOCTYPE html><canvas id="c" width="1600" height="900"></canvas>' });
  return route.fulfill({ contentType: 'image/jpeg', body: fs.readFileSync(path.join('frames', path.basename(u.pathname))) });
});
await p.goto('http://enc.local/');
for (const j of (process.env.JOBS ? process.env.JOBS.split(',').map(Number).map(i => jobs[i]) : jobs)) {
  // one picture per 1/30 s: the latest captured frame at that moment
  const n = Math.round((j.b - j.a) * FPS), grid = []; let k = 0;
  for (let g = 0; g < n; g++) {
    const t = j.a + g / FPS;
    while (k + 1 < list.length && list[k + 1].t <= t) k++;
    grid.push('http://enc.local/' + path.basename(list[k].f));
  }
  const started = Date.now();
  const b64 = await p.evaluate(async ({ grid, slowMs, br }) => {
    const c = document.getElementById('c'), ctx = c.getContext('2d');
    const cache = new Map();
    const load = (u) => { if (!cache.has(u)) cache.set(u, new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = rej; im.src = u; })); return cache.get(u); };
    ctx.drawImage(await load(grid[0]), 0, 0);
    const stream = c.captureStream(0), track = stream.getVideoTracks()[0];
    const rec = new MediaRecorder(stream, { mimeType: 'video/mp4;codecs=avc1.640028', videoBitsPerSecond: br });
    const chunks = []; rec.ondataavailable = e => e.data.size && chunks.push(e.data);
    const stopped = new Promise(r => rec.onstop = r);
    rec.start();
    // warm-up: the encoder drops the first frames while it starts, so feed the opening picture first
    for (let w = 0; w < 15; w++) { track.requestFrame(); await new Promise(r => setTimeout(r, slowMs)); }
    const t0 = performance.now();
    for (let g = 0; g < grid.length; g++) {
      for (let a = g + 1; a < Math.min(grid.length, g + 8); a++) load(grid[a]);
      const im = await load(grid[g]);
      ctx.drawImage(im, 0, 0); track.requestFrame();
      if (g > 2) cache.delete(grid[g - 3]);
      const due = t0 + (g + 1) * slowMs;
      while (performance.now() < due) await new Promise(r => setTimeout(r, Math.max(1, due - performance.now() - 2)));
    }
    rec.stop(); await stopped;
    const buf = new Uint8Array(await new Blob(chunks).arrayBuffer());
    let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    return btoa(s);
  }, { grid, slowMs: 1000 / FPS * SLOW, br: BR / SLOW });
  const out = path.join(OUTDIR, j.name);
  fs.writeFileSync(out, Buffer.from(b64, 'base64'));
  const fix = execFileSync('python', ['-I', 'mp4fix.py', out, String(n), String(FPS)]).toString().trim();
  console.log(j.name, (n / FPS).toFixed(1) + 's', n + ' frames;', fix, '| took', ((Date.now() - started) / 1000).toFixed(0) + 's');
}
await b.close();
