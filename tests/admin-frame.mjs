// The admin's framing editor, end to end, against an in-memory fake of the GitHub API (nothing leaves
// the machine). SITE_DIR: a copy of example/ with `admin = "test/content"` and
// `admin_committer = "Test <t@example.invalid>"` in trazos.toml, and pieces/2021-001.jpg (+ -thumb)
// replaced by a 1600x1200 grey image with a red 200 px square in the top-left corner and a blue one
// in the middle, plus a piece taken off the site: pieces/2022-001.md (`hidden: yes`, title
// "Hidden boat") with copies of 2021-001's JPEGs; built with build.py and served at
// http://127.0.0.1:8766/. Then:
//   PLAYWRIGHT=/path/to/node_modules/playwright/index.mjs node tests/admin-frame.mjs SITE_DIR OUT_DIR
// and check the saved JPEGs in OUT_DIR: no red at zoom 2 centred, red back after the corner drag.
const { chromium } = await import(process.env.PLAYWRIGHT || 'playwright');
import { readFileSync, readdirSync, writeFileSync, mkdirSync } from 'fs';
import { createHash } from 'crypto';
const [site, outDir] = process.argv.slice(2);
const R = 'test/content', ID = '2021-001';
const gitSha = (b) => createHash('sha1').update(Buffer.concat([Buffer.from(`blob ${b.length}\0`), b])).digest('hex');
const blobs = new Map(); const put = (b) => { const s = gitSha(b); blobs.set(s, b); return s; };
let files = new Map();  // path -> blob sha (the "main" tree)
for (const f of readdirSync(site + '/pieces')) files.set('pieces/' + f, put(readFileSync(site + '/pieces/' + f)));
files.set('trazos.toml', put(readFileSync(site + '/trazos.toml')));
const trees = new Map(), commits = new Map(); let n = 0;
const snap = (m) => { const s = 't' + (++n); trees.set(s, new Map(m)); return s; };
let head = 'c0'; commits.set('c0', { tree: snap(files), message: 'init' });
const log = []; let failures = 0;
const ok = (cond, what) => { console.log((cond ? 'PASS ' : 'FAIL ') + what); if (!cond) failures++; };

const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1100, height: 1400 } });
p.on('pageerror', (e) => console.log('pageerror', e.message));
await p.addInitScript(() => sessionStorage.setItem('trazos-token', 'fake'));
await p.route('https://api.github.com/**', async (r) => {
  const u = new URL(r.request().url()), m = r.request().method(), path = u.pathname.replace(`/repos/${R}`, '');
  const body = r.request().postData() ? JSON.parse(r.request().postData()) : null;
  log.push(`${m} ${path}`);
  const json = (j, status = 200) => r.fulfill({ status, json: j });
  if (path === '' && m === 'GET') return json({ default_branch: 'main' });
  if (path.startsWith('/contents/')) {
    const fp = decodeURIComponent(path.slice(10)), sha = files.get(fp);
    if (m === 'GET') {
      if (!sha) return json({ message: 'Not Found' }, 404);
      if ((r.request().headers()['accept'] || '').includes('raw')) return r.fulfill({ status: 200, body: blobs.get(sha), contentType: 'application/octet-stream' });
      return json({ sha, content: blobs.get(sha).toString('base64') });
    }
    if (m === 'PUT') { files.set(fp, put(Buffer.from(body.content, 'base64'))); head = 'c' + (++n); commits.set(head, { tree: snap(files), message: body.message, committer: body.committer }); return json({ content: { sha: files.get(fp) } }); }
    if (m === 'DELETE') { files.delete(fp); head = 'c' + (++n); commits.set(head, { tree: snap(files), message: body.message }); return json({}); }
  }
  if (path === '/git/ref/heads/main') return json({ object: { sha: head } });
  if (path === '/git/trees/main' && m === 'GET') return json({ tree: [...files.keys()].map((fp) => ({ path: fp, type: 'blob' })) });
  if (path.startsWith('/git/commits/') && m === 'GET') return json({ tree: { sha: commits.get(path.slice(13)).tree } });
  if (path === '/git/blobs') return json({ sha: put(Buffer.from(body.content, 'base64')) });
  if (path === '/git/trees' && m === 'POST') {
    const t = new Map(trees.get(body.base_tree));
    for (const e of body.tree) { if (e.sha === null) { if (!t.has(e.path)) return json({ message: 'path not in tree' }, 422); t.delete(e.path); } else t.set(e.path, e.sha); }
    return json({ sha: snap(t) });
  }
  if (path === '/git/commits' && m === 'POST') { const s = 'c' + (++n); commits.set(s, { tree: body.tree, message: body.message, parent: body.parents[0], committer: body.committer }); return json({ sha: s }); }
  if (path === '/git/refs/heads/main' && m === 'PATCH') {
    if (commits.get(body.sha).parent !== head) return json({ message: 'not fast forward' }, 422);
    head = body.sha; files = new Map(trees.get(commits.get(head).tree)); return json({ object: { sha: head } });
  }
  if (m === 'POST' && path.endsWith('/dispatches')) return r.fulfill({ status: 204, body: '' });
  return json({ message: 'Not Found' }, 404);
});
const commitsN = () => log.filter((l) => l === 'PATCH /git/refs/heads/main').length;
const saved = async (before) => { for (let i = 0; i < 100 && commitsN() === before; i++) await p.waitForTimeout(100); await p.waitForSelector('text=Framing saved'); };
const shaOf = (fp) => files.get(fp);
const save = (fp, label) => { const s = shaOf(fp); if (!s) return null; mkdirSync(outDir, { recursive: true }); const f = `${outDir}/${label || n}-${fp.replace(/\//g, '_')}`; writeFileSync(f, blobs.get(s)); return f; };
const orig = { jpg: shaOf(`pieces/${ID}.jpg`), thumb: shaOf(`pieces/${ID}-thumb.jpg`) };

// data.json is public: only what the pages show (no sidecar as written, no month, no committer)
const pub = await (await fetch('http://127.0.0.1:8766/admin/data.json')).text();
ok(!/"(base|month|committer|story)"/.test(pub) && !pub.includes('example.invalid'), 'public data.json has no sidecar, month or committer');

await p.goto(`http://127.0.0.1:8766/admin/#/piece/${ID}`);
await p.waitForFunction(() => (document.querySelector('canvas.frame-view')?.width || 300) !== 300);
ok(await p.$eval('canvas.frame-view', (c) => c.width === 900 && c.height === 675), 'editor shows the image (900x675 preview of 1600x1200)');
ok(await p.locator('text=Back to the original').count() === 0, 'no restore button before any framing');

// zoom 2 + turn right; centred: the red corner must be outside
await p.click('text=Turn ↻');
await p.$eval('input[type=range]', (z) => { z.value = '2'; z.dispatchEvent(new Event('input')); });
const commitsBefore = commitsN();
await p.screenshot({ path: `${outDir}/editor.png` });
await p.click('text=Save framing');
await saved(commitsBefore);
ok(commitsN() === commitsBefore + 1, 'one commit for the whole framing');
ok(shaOf(`pieces/${ID}-master.jpg`) === orig.jpg && shaOf(`pieces/${ID}-master-thumb.jpg`) === orig.thumb, 'original kept as master, same blobs');
ok(shaOf(`pieces/${ID}.jpg`) !== orig.jpg, 'published image replaced');
const ed = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(ed.frame && ed.frame.rotate === 90 && ed.frame.zoom === 2, `frame saved in the edit ${JSON.stringify(ed.frame)}`);
ok(commits.get(head).committer?.email === 't@example.invalid', 'commit uses admin_committer');
console.log('FILES', save(`pieces/${ID}.jpg`, 'zoom2'), save(`pieces/${ID}-thumb.jpg`, 'zoom2'));

// reopen: loads the master, restore offered, slider at 2
await p.reload();
await p.waitForFunction(() => (document.querySelector('canvas.frame-view')?.width || 300) !== 300);
ok(await p.locator('text=Back to the original').count() === 1, 'restore offered after framing');
ok(await p.$eval('input[type=range]', (z) => z.value) === '2', 'editor reopens at the saved zoom');
ok(await p.$eval('canvas.frame-view', (c) => c.width === 675 && c.height === 900), 'reopened preview is turned (675x900)');

// text form save keeps the frame
await p.fill('input[name=title]', 'Framed');
await p.$eval('form', (f) => f.requestSubmit());
await p.waitForSelector('text=Saved.');
const ed2 = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(ed2.title === 'Framed' && ed2.frame?.zoom === 2, 'saving the text form keeps the frame');
ok(commits.get(head).committer?.email === 't@example.invalid', 'a text save (contents API) uses admin_committer');
ok(await p.locator('text=(from the file: Moon over the sea)').count() === 1, 'the sidecar as written is read from the repo for the hint');
ok(await p.$eval('input[name=title]', (i) => i.value) === 'Framed', 'the form shows the edit');

// zoom back out from the master: whole picture again but turned
await p.$eval('input[type=range]', (z) => { z.value = '1'; z.dispatchEvent(new Event('input')); });
{ const c = commitsN(); await p.click('text=Save framing'); await saved(c); }
ok(shaOf(`pieces/${ID}-master.jpg`) === orig.jpg, 'reframing renders from the same master');

// restore
{ const c = commitsN(); await p.click('text=Back to the original'); await saved(c); }
ok(shaOf(`pieces/${ID}.jpg`) === orig.jpg && shaOf(`pieces/${ID}-thumb.jpg`) === orig.thumb, 'restore puts back the exact original bytes');
ok(!shaOf(`pieces/${ID}-master.jpg`) && !shaOf(`pieces/${ID}-master-thumb.jpg`), 'restore removes the master files');
const ed3 = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(!ed3.frame && ed3.title === 'Framed', 'restore drops the frame, keeps the title');

// Centre + save with no master: nothing committed
const c0 = commitsN();
await p.click('text=Save framing'); await p.waitForTimeout(600);
ok(commitsN() === c0, 'saving an untouched frame commits nothing');

// drag move on crop frame: zoom 2, turned right (red now top-right); dragging the crop frame right+up moves it to top-right
await p.click('text=Turn ↻');
await p.$eval('input[type=range]', (z) => { z.value = '2'; z.dispatchEvent(new Event('input')); });
{ const bx = await p.locator('canvas.frame-view').boundingBox(), cx = bx.x + bx.width / 2, cy = bx.y + bx.height / 2;
  await p.mouse.move(cx, cy); await p.mouse.down(); await p.mouse.move(cx + 600, cy - 600, { steps: 8 }); await p.mouse.up(); }
{ const c = commitsN(); await p.click('text=Save framing'); await saved(c); }
const ed4 = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(ed4.frame.x === 0.75 && ed4.frame.y === 0.25, `dragging crop frame moves to top-right corner ${JSON.stringify(ed4.frame)}`);
console.log('FILES_CORNER', save(`pieces/${ID}.jpg`, 'corner'));

// free-crop by dragging an edge from zoom=1: drag right edge inward to trim width only
await p.click('text=Centre');
{ const bx = await p.locator('canvas.frame-view').boundingBox();
  const rx = bx.x + bx.width - 2, ry = bx.y + bx.height / 2;
  await p.mouse.move(rx, ry); await p.mouse.down(); await p.mouse.move(bx.x + bx.width * 0.6, ry, { steps: 8 }); await p.mouse.up(); }
await p.screenshot({ path: `${outDir}/editor-freecrop.png` });
{ const c = commitsN(); await p.click('text=Save framing'); await saved(c); }
const ed5 = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(ed5.frame && ed5.frame.w < 0.7 && ed5.frame.h > 0.95, `edge drag crops width independently ${JSON.stringify(ed5.frame)}`);
console.log('FILES_FREE', save(`pieces/${ID}.jpg`, 'freecrop'));

// reopen preserves the free crop (w, h)
await p.reload();
await p.waitForFunction(() => (document.querySelector('canvas.frame-view')?.width || 300) !== 300);
// drag inside the free crop box to move it right without changing its size
{ const bx = await p.locator('canvas.frame-view').boundingBox();
  const sx = bx.x + bx.width * 0.3, sy = bx.y + bx.height / 2;
  await p.mouse.move(sx, sy); await p.mouse.down(); await p.mouse.move(sx + bx.width * 0.35, sy, { steps: 8 }); await p.mouse.up(); }
{ const c = commitsN(); await p.click('text=Save framing'); await saved(c); }
const ed6 = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(ed6.frame && Math.abs(ed6.frame.w - ed5.frame.w) < 0.02 && ed6.frame.x > ed5.frame.x + 0.2,
  `dragging inside free-crop box moves it without resizing ${JSON.stringify(ed6.frame)}`);

// drag from inside at zoom=1 draws a new crop box directly
await p.click('text=Centre');
{ const bx = await p.locator('canvas.frame-view').boundingBox();
  await p.mouse.move(bx.x + bx.width * 0.25, bx.y + bx.height * 0.25);
  await p.mouse.down();
  await p.mouse.move(bx.x + bx.width * 0.75, bx.y + bx.height * 0.75, { steps: 8 });
  await p.mouse.up(); }
{ const c = commitsN(); await p.click('text=Save framing'); await saved(c); }
const ed7 = JSON.parse(blobs.get(shaOf(`edits/${ID}.json`)));
ok(ed7.frame && Math.abs(ed7.frame.x - 0.5) < 0.05 && Math.abs(ed7.frame.y - 0.5) < 0.05
  && Math.abs((ed7.frame.w ?? 1 / ed7.frame.zoom) - 0.5) < 0.06,
  `dragging inside at zoom=1 draws a new crop box ${JSON.stringify(ed7.frame)}`);

// the list: newest year first, in the timeline's order; the piece off the site read from the repo
await p.goto('http://127.0.0.1:8766/admin/#/');
await p.waitForSelector('main section h2:text-is("Off the site")');
const lists = await p.$$eval('main section', (ss) => ss.map((s) => [s.querySelector('h2').textContent, [...s.querySelectorAll('.card span')].map((x) => x.firstChild.textContent)]));
ok(JSON.stringify(lists) === JSON.stringify([['2024', ['Untitled']], ['2021', ['Moon over the sea']], ['2019', ['The sun is melting']], ['Off the site', ['Hidden boat']]]),
  `list in timeline order, removed piece listed ${JSON.stringify(lists)}`);
await p.click('text=Hidden boat');
await p.waitForSelector('input[name=title]');
ok(await p.$eval('input[name=hidden]', (i) => i.checked) && await p.$eval('input[name=title]', (i) => i.value) === 'Hidden boat', 'a removed piece opens from the repo');

// settings: a save commits with the committer and keeps the pieces' techniques on the list
await p.goto('http://127.0.0.1:8766/admin/#/settings');
await p.waitForSelector('textarea[name=techniques]');
await p.fill('textarea[name=techniques]', 'crayons, glitter');
await p.$eval('form', (f) => f.requestSubmit());
await p.waitForSelector('text=Saved.');
ok(commits.get(head).committer?.email === 't@example.invalid' && /techniques = \["crayons","glitter"\]/.test(blobs.get(shaOf('trazos.toml')).toString()),
  'settings save commits trazos.toml with admin_committer');
const techs = await p.evaluate(() => data.techniques);
ok(['crayons', 'glitter', 'finger paint', 'markers'].every((x) => techs.includes(x)), `technique list keeps the pieces' own ${JSON.stringify(techs)}`);

console.log(failures ? `${failures} FAIL` : 'ALL PASS');
await b.close();
process.exit(failures ? 1 : 0);
