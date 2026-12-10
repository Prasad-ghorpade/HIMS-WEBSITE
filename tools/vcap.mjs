// Plays walkthrough.html once and saves every screencast frame with its timestamp.
import { chromium } from 'file:///D:/Landmark/HIMS/himstrio-frontend/node_modules/.pnpm/playwright@1.58.2/node_modules/playwright/index.mjs';
import fs from 'node:fs';
const OUT = 'frames';
const b = await chromium.launch();
const p = await b.newPage({ viewport: { width: 1600, height: 900 } });
await p.goto('file:///D:/Landmark/HIMS/website-mockup/walkthrough.html?once=all&rec=1&wait=1');
await p.waitForFunction(() => window.WT_GO, null, { timeout: 20000 });
await p.waitForTimeout(800);
const cdp = await p.context().newCDPSession(p);
const list = []; let n = 0;
cdp.on('Page.screencastFrame', async ({ data, metadata, sessionId }) => {
  const f = `${OUT}/${String(n++).padStart(5, '0')}.jpg`;
  fs.writeFileSync(f, Buffer.from(data, 'base64'));
  list.push({ f, t: metadata.timestamp });
  cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
});
await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: 1600, maxHeight: 900, everyNthFrame: 1 });
await p.waitForTimeout(500);
await p.evaluate(() => window.WT_GO());
await p.waitForFunction(() => document.title === 'DONE', null, { timeout: 180000, polling: 200 });
const done = Date.now() / 1000;
await p.waitForTimeout(400);
await cdp.send('Page.stopScreencast');
const marks = await p.evaluate(() => window.WT_MARKS);
fs.writeFileSync(`${OUT}/frames.json`, JSON.stringify({ list, marks, done }, null, 0));
console.log('frames', list.length, 'span s', (list.at(-1).t - list[0].t).toFixed(1), 'marks', JSON.stringify(marks.map(m => [m.ch, +(m.t - list[0].t).toFixed(2)])));
await b.close();
