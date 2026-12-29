// trazos /admin/: log in as admin and edit pieces and settings, with no server.
// The GitHub token (fine-grained, this repo only, Contents read/write; plus Actions read/write on
// the `admin_deploy` repo when the site is published from another one) lives in admin-key.json,
// encrypted with the admin password (PBKDF2-SHA256 600k + AES-GCM). Logging in decrypts it in
// this tab only (sessionStorage); saves are commits through the GitHub API, and GitHub Pages
// rebuilds the site (or, with `admin_deploy`, we ask that repo's pages.yml to run). Edits go to edits/<id>.json and settings to trazos.toml.
"use strict";

const API = "https://api.github.com";
const ITER = 600000;
const S = {
  es: {
    login: "Entrar como admin", user: "Usuario", password: "Contraseña", password2: "Repite la contraseña",
    enter: "Entrar", bad_login: "Usuario o contraseña incorrectos.", back_site: "← Volver a la web",
    setup: "Configurar el admin", setup_help: "Solo una vez. Pega un token de GitHub «fine-grained» con acceso solo a {repo} (permiso Contents: lectura y escritura) y elige la contraseña de admin (12 caracteres o más). El token se guarda cifrado con ella; el usuario es «admin».",
    setup_deploy: " La web se publica desde {deploy}: dale también permiso Actions: lectura y escritura en ese repo.",
    bad_deploy: "El token no puede publicar {deploy} (permiso Actions: lectura y escritura).",
    not_published: "Guardado, pero no se pudo pedir la publicación",
    hidden: "Quitada de la web (no se borra: sigue en el archivo y aquí)", removed: "Quitadas de la web", badge_removed: "quitada",
    sync: "Sincronizar ahora", sync_help: "Trae ya las fotos nuevas de la carpeta de origen, sin esperar a la sincronización diaria.",
    sync_asked: "Pedido. Lo nuevo aparece en la web en unos minutos.",
    token: "Token de GitHub", not_pat: "Lo que hay en «Token de GitHub» no es un token: tiene que empezar por github_pat_. Pégalo con el botón de copiar de GitHub; caracteres pegados:", bad_token: "Ese token no es «fine-grained» (github_pat_…) o no puede escribir en {repo}.",
    bad_pw: "Las contraseñas no coinciden o tienen menos de 12 caracteres.",
    pieces: "Obras", settings: "Ajustes", logout: "Salir", save: "Guardar",
    saved: "Guardado. La web se actualiza en 1–2 minutos.", error: "No se guardó",
    title: "Título", story: "Historia", artists: "Artistas (vacío = solo {artist}; varios, separados por comas)", technique: "Técnicas", techniques: "Técnicas para elegir (separadas por comas; vacío = las de serie)", tags: "Etiquetas (separadas por comas)",
    favourite: "Favorito", year: "Año", month: "Mes (no se muestra; solo ordena)", no_month: "Sin mes",
    age: "Edad (5, o 4-5)", original: "del archivo", reset: "Vacía un campo y vuelve el del archivo.",
    site_title: "Título de la web", artist: "Nombre de la artista",
    rights: "Aviso de derechos (vacío = el de serie)", protect: "Proteger (fuera de buscadores e IA)",
    img_edit: "Encuadre", img_help: "Arrastra los bordes, las esquinas o el recuadro para reencuadrar la imagen. Lo que queda fuera no se publica: ni en la web ni en la miniatura.",
    zoom: "Zoom", turn_left: "↺ Girar", turn_right: "Girar ↻", img_center: "Centrar", img_save: "Guardar encuadre",
    img_restore: "Volver a la original", img_saved: "Encuadre guardado. La web se actualiza en 1–2 minutos.",
    back: "← Obras", edited: "editada", untitled: "Sin título", loading: "Cargando…",
    change_pw: "Cambiar la contraseña", new_pw: "Contraseña nueva", pw_changed: "Contraseña cambiada. Si alguien pudo ver la anterior, revoca también el token en GitHub y configura el admin de nuevo: con una copia antigua de la clave cifrada, la contraseña vieja sigue abriéndolo.",
    bad_year: "El año tiene que ser de 1900 a 2200.", bad_age: "La edad es un número o un rango como 4-5.",
    need_artist: "El nombre de la artista no puede quedar vacío.",
    months: "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
  },
  en: {
    login: "Log in as admin", user: "User", password: "Password", password2: "Repeat the password",
    enter: "Log in", bad_login: "Wrong user or password.", back_site: "← Back to the site",
    setup: "Set up the admin", setup_help: "Only once. Paste a fine-grained GitHub token with access to {repo} only (Contents: read and write) and choose the admin password (12 characters or more). The token is stored encrypted with it; the user is \"admin\".",
    setup_deploy: " The site is published from {deploy}: also give it Actions: read and write on that repo.",
    bad_deploy: "The token cannot publish {deploy} (Actions: read and write).",
    not_published: "Saved, but publishing could not be requested",
    hidden: "Off the site (not deleted: it stays in the archive and here)", removed: "Off the site", badge_removed: "off the site",
    sync: "Sync now", sync_help: "Bring in the new photos from the source folder now, without waiting for the daily sync.",
    sync_asked: "Requested. The new pieces show on the site in a few minutes.",
    token: "GitHub token", not_pat: "What is in «GitHub token» is not a token: it must start with github_pat_. Paste it with GitHub's copy button; characters pasted:", bad_token: "That token is not fine-grained (github_pat_…) or cannot write to {repo}.",
    bad_pw: "The passwords differ or are shorter than 12 characters.",
    pieces: "Pieces", settings: "Settings", logout: "Log out", save: "Save",
    saved: "Saved. The site updates in 1–2 minutes.", error: "Not saved",
    title: "Title", story: "Story", artists: "Artists (empty = only {artist}; several, comma separated)", technique: "Techniques", techniques: "Techniques to choose from (comma separated; empty = the stock ones)", tags: "Tags (comma separated)",
    favourite: "Favourite", year: "Year", month: "Month (never shown; only orders)", no_month: "No month",
    age: "Age (5, or 4-5)", original: "from the file", reset: "Clear a field to bring back the one from the file.",
    site_title: "Site title", artist: "Artist's name",
    rights: "Rights notice (empty = the default)", protect: "Protect (no search engines, no AI)",
    img_edit: "Framing", img_help: "Drag the edges, corners or the box to reframe the image. What falls outside is not published: not on the site, not in the thumbnail.",
    zoom: "Zoom", turn_left: "↺ Turn", turn_right: "Turn ↻", img_center: "Centre", img_save: "Save framing",
    img_restore: "Back to the original", img_saved: "Framing saved. The site updates in 1–2 minutes.",
    back: "← Pieces", edited: "edited", untitled: "Untitled", loading: "Loading…",
    change_pw: "Change the password", new_pw: "New password", pw_changed: "Password changed. If anyone may have seen the old one, also revoke the token on GitHub and set the admin up again: with an old copy of the encrypted key, the old password still opens it.",
    bad_year: "The year must be from 1900 to 2200.", bad_age: "The age is a number or a range like 4-5.",
    need_artist: "The artist's name cannot be empty.",
    months: "January February March April May June July August September October November December",
  },
};

let data, T, token = null;
try { token = sessionStorage.getItem("trazos-token"); } catch (_) { /* private mode: log in each time */ }
const app = document.getElementById("app"), nav = document.getElementById("nav");

// ---- small DOM helper: never innerHTML ----
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) el.append(k);
  return el;
}
const show = (...kids) => { app.replaceChildren(...kids); window.scrollTo(0, 0); };
const msg = (text, bad) => h("p", { class: bad ? "msg bad" : "msg" }, text);
const fmt = (s) => s.replace("{repo}", data.repo).replace("{artist}", (data.settings && data.settings.artist) || "").replace("{deploy}", data.deploy || "");

// ---- encoding and crypto ----
const enc = new TextEncoder(), dec = new TextDecoder();
const b64 = (bytes) => { let x = ""; for (const c of bytes) x += String.fromCharCode(c); return btoa(x); };
const unb64 = (s) => Uint8Array.from(atob(s.replace(/\s/g, "")), (c) => c.charCodeAt(0));

async function keyFrom(pw, salt, iter) {
  const base = await crypto.subtle.importKey("raw", enc.encode(pw), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: iter, hash: "SHA-256" },
    base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}
async function seal(secret, pw) {
  const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await keyFrom(pw, salt, ITER), enc.encode(secret));
  return JSON.stringify({ v: 1, user: "admin", kdf: "PBKDF2-SHA256", iter: ITER,
    salt: b64(salt), iv: b64(iv), ct: b64(new Uint8Array(ct)) }, null, 1) + "\n";
}
async function unseal(blob, pw) {
  const key = await keyFrom(pw, unb64(blob.salt), blob.iter);
  return dec.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(blob.iv) }, key, unb64(blob.ct)));
}

// ---- GitHub API ----
async function gh(path, opts = {}) {
  const headers = { Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" };
  if (opts.auth !== false && token) headers.Authorization = `Bearer ${token}`;
  if (opts.body) headers["Content-Type"] = "application/json";
  const r = await fetch(API + path, { method: opts.method || "GET", headers, body: opts.body, cache: "no-store" });
  if (r.status === 404 && opts.allow404) return null;
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new Error(`GitHub ${r.status}${j.message ? ": " + j.message : ""}`);
  }
  return r.status === 204 ? null : r.json();
}
const repoPath = (p) => `/repos/${data.repo}/contents/${p.split("/").map(encodeURIComponent).join("/")}`;
async function getFile(p, auth) {
  const j = await gh(repoPath(p), { allow404: true, auth });
  return j && { sha: j.sha, text: dec.decode(unb64(j.content)) };
}
// `admin_committer` signs the commits. It is read from trazos.toml with the token, never from
// data.json: that file is public, and a name and an email are not the site's to show.
let committer;  // undefined: not read yet; null: none set
async function committerOf() {
  if (committer === undefined) {
    const f = await getFile("trazos.toml");
    const m = /^(.+) <(.+)>$/.exec((f && tomlGet(f.text, "admin_committer")) || "");
    committer = m ? { name: m[1], email: m[2] } : null;
  }
  return committer;
}
async function commitBody(message, extra) {
  const who = await committerOf();
  return JSON.stringify({ message, ...(who ? { committer: who } : {}), ...extra });
}
const putFile = async (p, text, sha, message) => gh(repoPath(p), { method: "PUT",
  body: await commitBody(message, { content: b64(enc.encode(text)), ...(sha ? { sha } : {}) }) });
const deleteFile = async (p, sha, message) => gh(repoPath(p), { method: "DELETE", body: await commitBody(message, { sha }) });
// With `admin_deploy` the site repo does not see our commits: ask its pages.yml to run.
const dispatch = () => gh(`/repos/${data.deploy}/actions/workflows/pages.yml/dispatches`,
  { method: "POST", body: JSON.stringify({ ref: "main" }) });
async function republish() {  // null when fine, else the message to show instead of T.saved
  if (!data.deploy) return null;
  try { await dispatch(); return null; } catch (err) { return `${T.not_published}: ${err.message}`; }
}
// `admin_sync = true`: whoever ingests (a host cron) watches the `sync` branch with a cheap
// `git ls-remote` and runs early when it moves; we move it by rewriting sync-request.json there.
async function requestSync() {
  const base = `/repos/${data.repo}`;
  if (!await gh(`${base}/git/ref/heads/sync`, { allow404: true })) {
    const repo = await gh(base), head = await gh(`${base}/git/ref/heads/${repo.default_branch}`);
    await gh(`${base}/git/refs`, { method: "POST", body: JSON.stringify({ ref: "refs/heads/sync", sha: head.object.sha }) });
  }
  const f = await gh(repoPath("sync-request.json") + "?ref=sync", { allow404: true });
  const text = JSON.stringify({ requested: new Date().toISOString() }) + "\n";
  await gh(repoPath("sync-request.json"), { method: "PUT",
    body: await commitBody("Admin: sincronizar", { content: b64(enc.encode(text)), branch: "sync", ...(f ? { sha: f.sha } : {}) }) });
}
function syncBox() {
  const out = h("div"), btn = h("button", { type: "button", onclick: async () => {
    btn.disabled = true;
    try { await requestSync(); out.replaceChildren(msg(T.sync_asked)); }
    catch (err) { out.replaceChildren(msg(`${T.error}: ${err.message}`, true)); btn.disabled = false; }
  } }, T.sync);
  return h("section", { class: "sync" }, h("p", {}, btn, " ", h("small", {}, T.sync_help)), out);
}
const savedMsg = (note) => msg(note || T.saved, !!note);

// The key: the published copy, or straight from the repo when the site has not rebuilt yet.
async function loadKey() {
  try {
    const r = await fetch("key.json", { cache: "no-store" });
    if (r.ok) return await r.json();
  } catch (_) { /* fall through */ }
  const f = await getFile("admin-key.json", false).catch(() => null);
  return f ? JSON.parse(f.text) : null;
}

// ---- session ----
function setToken(t) {
  token = t;
  try { t ? sessionStorage.setItem("trazos-token", t) : sessionStorage.removeItem("trazos-token"); } catch (_) {}
}
function renderNav() {
  nav.replaceChildren(...(token ? [
    h("a", { href: "#/" }, T.pieces), h("a", { href: "#/settings" }, T.settings),
    h("button", { type: "button", onclick: () => { setToken(null); location.hash = "#/"; route(); } }, T.logout),
  ] : []));
}

function busy(form, on) { for (const b of form.querySelectorAll("button")) b.disabled = on; }

// ---- views ----
async function loginView() {
  show(h("p", {}, T.loading));
  const key = await loadKey();
  const back = h("p", {}, h("a", { href: "../index.html" }, T.back_site));
  if (!key) return setupView(back);
  const out = h("div");
  const form = h("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    busy(form, true);
    const user = form.elements.namedItem("user").value.trim().toLowerCase();
    try {
      if (user !== (key.user || "admin")) throw new Error("user");
      setToken(await unseal(key, form.elements.namedItem("password").value));
      route();
    } catch (_) {
      out.replaceChildren(msg(T.bad_login, true));
      busy(form, false);
    }
  } },
    h("label", {}, T.user, h("input", { type: "text", name: "user", autocomplete: "username", autocapitalize: "none", spellcheck: "false", required: true })),
    h("label", {}, T.password, h("input", { type: "password", name: "password", autocomplete: "current-password", required: true })),
    h("button", {}, T.enter));
  show(h("section", { class: "login" }, h("h1", {}, T.login), out, form, back));
  form.elements.namedItem("user").focus();
}

function setupView(back) {
  const out = h("div");
  const form = h("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    const pw = form.elements.namedItem("password").value, tk = form.elements.namedItem("token").value.replace(/\s+/g, "");
    // A password manager can fill this field; never send that to GitHub, and say what was there instead.
    if (!/^github_pat_[A-Za-z0-9_]{20,}$/.test(tk)) return out.replaceChildren(msg(fmt(T.not_pat) + ` (${tk.length})`, true));
    if (pw.length < 12 || pw !== form.elements.namedItem("password2").value) return out.replaceChildren(msg(T.bad_pw, true));
    busy(form, true);
    try {
      token = tk;
      const repo = await gh(`/repos/${data.repo}`);
      if (!tk.startsWith("github_pat_") || !repo.permissions || !repo.permissions.push) throw new Error(fmt(T.bad_token));
      if (data.deploy) await dispatch().catch((err) => { throw new Error(`${fmt(T.bad_deploy)} (${err.message})`); });
      const old = await getFile("admin-key.json");
      await putFile("admin-key.json", await seal(tk, pw), old && old.sha, "Admin: clave cifrada");
      await republish();
      setToken(tk);
      route();
    } catch (err) {
      token = null;
      out.replaceChildren(msg(err.message.startsWith("GitHub") ? fmt(T.bad_token) + ` (${err.message})` : err.message, true));
      busy(form, false);
    }
  } },
    h("label", {}, T.user, h("input", { type: "text", name: "user", value: "admin", autocomplete: "username", readonly: true })),
    h("label", {}, T.token, h("input", { type: "text", name: "token", autocomplete: "off", autocapitalize: "none", spellcheck: "false", "data-lpignore": "true", "data-1p-ignore": "true", placeholder: "github_pat_…", required: true })),
    h("label", {}, T.password, h("input", { type: "password", name: "password", autocomplete: "new-password", minlength: "12", required: true })),
    h("label", {}, T.password2, h("input", { type: "password", name: "password2", autocomplete: "new-password", minlength: "12", required: true })),
    h("button", {}, T.save));
  show(h("section", { class: "login" }, h("h1", {}, T.setup), h("p", {}, h("small", {}, fmt(T.setup_help) + (data.deploy ? fmt(T.setup_deploy) : ""))), out, form, back));
}

// Pieces taken off the site are not in data.json (it is public), nor is any piece's sidecar as
// written (the admin's "from the file" values) or its month: read them from the repo.
function frontMatter(text) {
  const m = /^---\n([\s\S]*?)\n---\n?([\s\S]*)$/.exec(text);
  if (!m) return null;
  const meta = {};
  for (const line of m[1].split("\n")) {
    const i = line.indexOf(":");
    if (i > 0 && !line.trim().startsWith("#")) meta[line.slice(0, i).trim()] = line.slice(i + 1).trim().replace(/^"|"$/g, "");
  }
  meta.story = m[2].trim();
  return meta;
}
let removedKnown = false;
async function loadRemoved() {
  const repo = await gh(`/repos/${data.repo}`);
  const tree = await gh(`/repos/${data.repo}/git/trees/${repo.default_branch}?recursive=1`);
  const known = new Set(data.pieces.map((p) => p.id));
  const ids = tree.tree.map((t) => /^pieces\/([^/]+)\.md$/.exec(t.path)).filter(Boolean).map((m) => m[1]).filter((id) => !known.has(id));
  for (const id of ids) {
    const md = await getFile(`pieces/${id}.md`), ed = await getFile(`edits/${id}.json`);
    const base = md && frontMatter(md.text);
    if (!base) continue;
    const cur = { ...base, ...(ed ? JSON.parse(ed.text) : {}) };
    if (!isYes(cur.hidden)) continue;  // not hidden: just not built yet (a fresh ingest)
    data.pieces.push({ id, year: +cur.year || 0, title: cur.title || "", technique: cur.technique || "",
      base, hidden: true, edited: !!ed, fromRepo: true });
  }
}
// The published images of a hidden piece (or one just brought back, until the rebuild) are gone: fetch it from the repo with the token.
function pieceImg(p, suffix, attrs) {
  if (!p.hidden && !p.fromRepo) return h("img", { src: `../img/${p.id}${suffix}.jpg${p.v ? `?v=${p.v}` : ""}`, alt: "", ...attrs });
  const img = h("img", { alt: "", ...attrs });
  fetch(API + repoPath(`pieces/${p.id}${suffix}.jpg`), { cache: "no-store",
    headers: { Accept: "application/vnd.github.raw", Authorization: `Bearer ${token}` } })
    .then((r) => (r.ok ? r.blob() : null)).then((b) => { if (b) img.src = URL.createObjectURL(b); }).catch(() => {});
  return img;
}

let editedKnown = false;
async function listView() {
  if (!editedKnown) {  // which pieces already carry edits: one cheap listing of edits/
    const list = await gh(repoPath("edits"), { allow404: true }).catch(() => null);
    const ids = new Set((list || []).map((f) => f.name.replace(/\.json$/, "")));
    for (const p of data.pieces) p.edited = ids.has(p.id);
    editedKnown = true;
  }
  if (!removedKnown) { await loadRemoved().catch(() => {}); removedKnown = true; }
  const parts = [], shown = data.pieces.filter((p) => !p.hidden), removed = data.pieces.filter((p) => p.hidden);
  const card = (p) => h("a", { class: "card", href: `#/piece/${p.id}` }, pieceImg(p, "-thumb", { loading: "lazy" }),
    h("span", {}, p.title || T.untitled, p.edited && !p.hidden ? h("small", { class: "badge" }, " · " + T.edited) : null,
      p.hidden ? h("small", { class: "badge" }, " · " + T.badge_removed) : null));
  const years = [...new Set(shown.map((p) => p.year))].sort((a, b) => b - a);
  for (const y of years) {  // data.json lists the pieces in the timeline's order; one brought back goes last
    const items = shown.filter((p) => p.year === y);
    parts.push(h("section", {}, h("h2", {}, String(y)), h("div", { class: "grid" }, items.map(card))));
  }
  if (removed.length) parts.push(h("section", {}, h("h2", {}, T.removed), h("div", { class: "grid" }, removed.map(card))));
  show(h("h1", {}, T.pieces), ...(data.sync ? [syncBox()] : []), ...parts);
}

// The technique pick-list: the site's list (built into data.json), plus this piece's own values, so
// opening and saving a piece never changes a technique nobody touched.
// A piece can have several: they are ticked boxes, saved comma separated in its one `technique` field.
const techniqueList = (...own) => uniq([...(data.techniques || []), ...own.flatMap((x) => String(x || "").split(","))]);
const splitList = (v) => uniq(v.split(","));
function uniq(list) {
  const seen = new Set();
  return list.map((x) => x.trim()).filter((x) => x && !seen.has(x.toLowerCase()) && seen.add(x.toLowerCase()));
}

const FIELDS = ["title", "story", "artists", "technique", "tags", "favourite", "year", "month", "age"];
const isYes = (v) => ["yes", "sí", "si", "true"].includes(String(v || "").toLowerCase());

async function pieceView(id) {
  const p = data.pieces.find((x) => x.id === id);
  if (!p) return listView();  // unknown id: back to the list
  show(h("p", {}, T.loading));
  const [file, md] = await Promise.all([getFile(`edits/${id}.json`), getFile(`pieces/${id}.md`)]);
  const edits = file ? JSON.parse(file.text) : {};
  const base = p.base = (md && frontMatter(md.text)) || {}, cur = { ...base, ...edits };
  const months = T.months.split(" ");
  const hint = (k, shown) => (String(base[k] || "") !== String(cur[k] || "")
    ? h("small", {}, ` (${T.original}: ${shown !== undefined ? shown : base[k] || "—"})`) : null);
  const out = h("div");
  const text = (k, label) => h("label", {}, label, hint(k), h("input", { type: "text", name: k, value: cur[k] || "" }));
  const form = h("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    const v = {
      title: form.elements.namedItem("title").value.trim(), story: form.elements.namedItem("story").value.trim(), technique: [...form.querySelectorAll('input[name="technique"]:checked')].map((x) => x.value).join(", "),
      tags: form.elements.namedItem("tags").value.trim(), artists: form.elements.namedItem("artists").value.trim(), year: form.elements.namedItem("year").value.trim(), age: form.elements.namedItem("age").value.trim(), month: form.elements.namedItem("month").value,
    };
    if (v.year && !(/^\d{4}$/.test(v.year) && +v.year >= 1900 && +v.year <= 2200)) return out.replaceChildren(msg(T.bad_year, true));
    if (v.age && !/^\d+(\s*[-–]\s*\d+)?$/.test(v.age)) return out.replaceChildren(msg(T.bad_age, true));
    const next = {};
    for (const k of ["title", "story", "artists", "technique", "tags", "year", "age"]) {
      if (v[k] && v[k] !== String(base[k] || "").trim()) next[k] = v[k];  // empty = back to the original
    }
    if (v.month !== String(base.month || "")) next.month = v.month;
    if (edits.frame) next.frame = edits.frame;  // the image's framing is saved by the editor, not here
    if (form.elements.namedItem("favourite").checked !== isYes(base.favourite)) next.favourite = form.elements.namedItem("favourite").checked ? "yes" : "no";
    const off = form.elements.namedItem("hidden").checked;
    if (off !== isYes(base.hidden)) next.hidden = off ? "yes" : "no";
    busy(form, true);
    try {
      if (Object.keys(next).length) await putFile(`edits/${id}.json`, JSON.stringify(next, null, 1) + "\n", file && file.sha, `Admin: ${id}`);
      else if (file) await deleteFile(`edits/${id}.json`, file.sha, `Admin: ${id} (original)`);
      p.title = next.title || base.title;
      p.technique = next.technique || base.technique || "";
      p.edited = Object.keys(next).length > 0;
      p.hidden = off;
      const note = await republish();
      await pieceView(id);
      app.querySelector("form").before(savedMsg(note));
    } catch (err) {
      out.replaceChildren(msg(`${T.error}: ${err.message}`, true));
      busy(form, false);
    }
  } },
    text("title", T.title),
    h("label", {}, T.story, hint("story", "…"), h("textarea", { name: "story" }, cur.story || "")),
    text("artists", fmt(T.artists)),
    h("fieldset", { class: "techniques" }, h("legend", {}, T.technique, hint("technique")),
      techniqueList(base.technique, cur.technique).map((x) => h("label", { class: "check" },
        h("input", { type: "checkbox", name: "technique", value: x,
          checked: splitList(String(cur.technique || "")).some((y) => y.toLowerCase() === x.toLowerCase()) }), x))),
    text("tags", T.tags),
    h("label", { class: "check" }, h("input", { type: "checkbox", name: "favourite", checked: isYes(cur.favourite) }), T.favourite),
    h("label", {}, T.year, hint("year"), h("input", { type: "number", name: "year", min: "1900", max: "2200", value: cur.year || "" })),
    h("label", {}, T.month, hint("month", base.month ? months[base.month - 1] : T.no_month),
      h("select", { name: "month" }, h("option", { value: "", selected: !cur.month }, T.no_month),
        months.map((m, i) => h("option", { value: String(i + 1), selected: String(cur.month) === String(i + 1) }, m)))),
    text("age", T.age),
    h("label", { class: "check" }, h("input", { type: "checkbox", name: "hidden", checked: isYes(cur.hidden) }), T.hidden),
    h("small", {}, T.reset),
    h("button", {}, T.save));
  show(h("p", {}, h("a", { href: "#/" }, T.back)),
    isYes(base.video) ? h("div", { class: "piece-edit" }, pieceImg(p, "", {})) : frameEditor(p, edits), out, form);
}

// The image editor: quarter turns, zoom and pan, BAKED into the published JPEGs. What is framed out
// is gone from the site for good: the public build only ever gets the rendered pieces/<id>.jpg and
// -thumb.jpg. To frame again (zoom back out) the untouched original stays in the private content
// repo as <id>-master.jpg / -master-thumb.jpg, which build.py refuses to publish and ingest leaves
// alone. Every save renders from that original, so edits never pile up JPEG losses.
const MIN_SIDE = 0.125;
const FRAME0 = { rotate: 0, zoom: 1, x: 0.5, y: 0.5 };
const isFrame0 = (f) => f.rotate === 0 && Math.abs(f.w - 1) < 1e-4 && Math.abs(f.h - 1) < 1e-4;
const round4 = (n) => Math.round(n * 10000) / 10000;
function clampFrame(f) {
  const z0 = Math.min(8, Math.max(1, Number(f.zoom) || 1));
  const w = Math.min(1, Math.max(MIN_SIDE, Number(f.w != null ? f.w : 1 / z0)));
  const h = Math.min(1, Math.max(MIN_SIDE, Number(f.h != null ? f.h : 1 / z0)));
  const x = Math.min(1 - w / 2, Math.max(w / 2, Number(f.x != null ? f.x : 0.5)));
  const y = Math.min(1 - h / 2, Math.max(h / 2, Number(f.y != null ? f.y : 0.5)));
  const zoom = Math.min(8, Math.max(1, +(1 / Math.max(w, h)).toFixed(3)));
  return { rotate: (((Number(f.rotate) || 0) % 360) + 360) % 360, zoom, x, y, w, h };
}
function serializeFrame(f) {
  const g = clampFrame(f);
  const out = { rotate: g.rotate, zoom: round4(g.zoom), x: round4(g.x), y: round4(g.y) };
  if (Math.abs(g.w - g.h) >= 1e-3) { out.w = round4(g.w); out.h = round4(g.h); }
  return out;
}
function frameBounds(f) {
  return { l: f.x - f.w / 2, t: f.y - f.h / 2, r: f.x + f.w / 2, b: f.y + f.h / 2 };
}
function fromBounds(rotate, l, t, r, b) {
  l = Math.max(0, Math.min(1 - MIN_SIDE, l));
  t = Math.max(0, Math.min(1 - MIN_SIDE, t));
  r = Math.min(1, Math.max(l + MIN_SIDE, r));
  b = Math.min(1, Math.max(t + MIN_SIDE, b));
  const w = r - l, h = b - t;
  return clampFrame({ rotate, x: l + w / 2, y: t + h / 2, w, h });
}
// The framed picture, long side at most `long` px: the cropped part of the turned image, nothing else.
function renderFrame(img, f, long) {
  const g = clampFrame(f);
  const turned = g.rotate % 180 !== 0, iw = img.naturalWidth, ih = img.naturalHeight;
  const rw = turned ? ih : iw, rh = turned ? iw : ih;
  const sw = g.w * rw, sh = g.h * rh, k = Math.min(1, long / Math.max(sw, sh));
  const cv = document.createElement("canvas");
  cv.width = Math.max(1, Math.round(sw * k)); cv.height = Math.max(1, Math.round(sh * k));
  const ctx = cv.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.translate(cv.width / 2, cv.height / 2);
  ctx.scale(k, k);
  ctx.translate(rw / 2 - g.x * rw, rh / 2 - g.y * rh);
  ctx.rotate((g.rotate * Math.PI) / 180);
  ctx.drawImage(img, -iw / 2, -ih / 2);
  return cv;
}
// Editor canvas: full turned image with the interactive crop box and handles drawn on top.
function drawPreview(cv, img, f, dragging) {
  const turned = f.rotate % 180 !== 0, iw = img.naturalWidth, ih = img.naturalHeight;
  const rw = turned ? ih : iw, rh = turned ? iw : ih, k = Math.min(1, 900 / Math.max(rw, rh));
  const cw = Math.max(1, Math.round(rw * k)), ch = Math.max(1, Math.round(rh * k));
  if (cv.width !== cw || cv.height !== ch) { cv.width = cw; cv.height = ch; }
  const ctx = cv.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.save();
  ctx.translate(cw / 2, ch / 2);
  ctx.scale(k, k);
  ctx.rotate((f.rotate * Math.PI) / 180);
  ctx.drawImage(img, -iw / 2, -ih / 2);
  ctx.restore();
  const b = frameBounds(f);
  const x1 = Math.round(b.l * cw), y1 = Math.round(b.t * ch);
  const x2 = Math.round(b.r * cw), y2 = Math.round(b.b * ch);
  const bw = x2 - x1, bh = y2 - y1;
  ctx.fillStyle = "rgba(0, 0, 0, 0.52)";
  if (y1 > 0) ctx.fillRect(0, 0, cw, y1);
  if (y2 < ch) ctx.fillRect(0, y2, cw, ch - y2);
  if (x1 > 0) ctx.fillRect(0, y1, x1, bh);
  if (x2 < cw) ctx.fillRect(x2, y1, cw - x2, bh);
  if (dragging) {
    ctx.strokeStyle = "rgba(255, 255, 255, 0.4)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const t of [1 / 3, 2 / 3]) {
      const gx = Math.round(x1 + bw * t) + 0.5, gy = Math.round(y1 + bh * t) + 0.5;
      ctx.moveTo(gx, y1); ctx.lineTo(gx, y2);
      ctx.moveTo(x1, gy); ctx.lineTo(x2, gy);
    }
    ctx.stroke();
  }
  const ix = x1 + 1.5, iy = y1 + 1.5, ibw = Math.max(1, bw - 3), ibh = Math.max(1, bh - 3);
  ctx.strokeStyle = "rgba(0, 0, 0, 0.55)"; ctx.lineWidth = 4; ctx.strokeRect(ix, iy, ibw, ibh);
  ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 2; ctx.strokeRect(ix, iy, ibw, ibh);
  // Corner L-brackets and midpoint edge bars so drag handles are immediately obvious.
  const arm = Math.min(22, Math.max(10, Math.min(bw, bh) * 0.22));
  const drawHandle = (pts) => {
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
    ctx.strokeStyle = "rgba(0, 0, 0, 0.6)"; ctx.lineWidth = 7; ctx.stroke();
    ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 3.5; ctx.stroke();
  };
  const m = 3;
  drawHandle([[x1 + m, y1 + m + arm], [x1 + m, y1 + m], [x1 + m + arm, y1 + m]]);
  drawHandle([[x2 - m - arm, y1 + m], [x2 - m, y1 + m], [x2 - m, y1 + m + arm]]);
  drawHandle([[x1 + m, y2 - m - arm], [x1 + m, y2 - m], [x1 + m + arm, y2 - m]]);
  drawHandle([[x2 - m - arm, y2 - m], [x2 - m, y2 - m], [x2 - m, y2 - m - arm]]);
  const bar = Math.min(18, Math.max(8, Math.min(bw, bh) * 0.16));
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
  drawHandle([[mx - bar, y1 + m], [mx + bar, y1 + m]]);
  drawHandle([[mx - bar, y2 - m], [mx + bar, y2 - m]]);
  drawHandle([[x1 + m, my - bar], [x1 + m, my + bar]]);
  drawHandle([[x2 - m, my - bar], [x2 - m, my + bar]]);
}
const toJpeg = (cv, q) => new Promise((ok, no) => cv.toBlob((b) => (b ? ok(b) : no(new Error("JPEG"))), "image/jpeg", q));
async function rawFile(path) {
  const r = await fetch(API + repoPath(path), { cache: "no-store",
    headers: { Accept: "application/vnd.github.raw", Authorization: `Bearer ${token}` } });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`GitHub ${r.status}`);
  return r.blob();
}
const blobSha = async (path) => { const j = await gh(repoPath(path), { allow404: true }); return j && j.sha; };
// Several files in ONE commit (Git Data API): the image, its thumbnail and its frame never go half saved.
// Each change: { path, bytes } | { path, sha } (an existing blob) | { path, remove: true }.
async function commitFiles(changes, message) {
  const base = `/repos/${data.repo}`, repo = await gh(base), branch = repo.default_branch;
  const tree = [];
  for (const c of changes) {
    let sha = c.sha;
    if (c.remove) sha = null;
    else if (!sha) sha = (await gh(`${base}/git/blobs`, { method: "POST", body: JSON.stringify({ content: b64(c.bytes), encoding: "base64" }) })).sha;
    tree.push({ path: c.path, mode: "100644", type: "blob", sha });
  }
  for (let attempt = 0; ; attempt++) {  // someone else committed meanwhile (an ingest): rebase once
    const ref = await gh(`${base}/git/ref/heads/${branch}`), parent = await gh(`${base}/git/commits/${ref.object.sha}`);
    const t = await gh(`${base}/git/trees`, { method: "POST", body: JSON.stringify({ base_tree: parent.tree.sha, tree }) });
    const who = await committerOf();
    const c = await gh(`${base}/git/commits`, { method: "POST",
      body: JSON.stringify({ message, tree: t.sha, parents: [ref.object.sha], ...(who ? { author: who, committer: who } : {}) }) });
    try { return await gh(`${base}/git/refs/heads/${branch}`, { method: "PATCH", body: JSON.stringify({ sha: c.sha }) }); }
    catch (err) { if (attempt || !/GitHub 422/.test(err.message)) throw err; }
  }
}
function frameEditor(p, edits) {
  const id = p.id, out = h("div"), cv = h("canvas", { class: "frame-view", tabindex: "0", "aria-label": T.img_edit });
  let img = null, hasMaster = false, f = clampFrame(edits.frame || FRAME0), drag = null;
  const zoom = h("input", { type: "range", min: "1", max: "4", step: "0.05", value: String(Math.min(4, f.zoom)), "aria-label": T.zoom });
  const draw = () => { if (img) drawPreview(cv, img, f, !!drag); };
  const set = (g) => { f = clampFrame(g); zoom.value = String(Math.min(4, f.zoom)); draw(); };
  const setZoom = (z) => {
    z = Math.min(4, Math.max(1, z));
    if (z <= 1) return set({ ...f, w: 1, h: 1, x: 0.5, y: 0.5, zoom: 1 });
    const factor = (1 / z) / Math.max(f.w, f.h);
    set({ ...f, w: f.w * factor, h: f.h * factor, zoom: z });
  };
  zoom.addEventListener("input", () => setZoom(+zoom.value));
  const CURSORS = { nw: "nwse-resize", se: "nwse-resize", ne: "nesw-resize", sw: "nesw-resize",
    n: "ns-resize", s: "ns-resize", w: "ew-resize", e: "ew-resize", move: "move", draw: "crosshair" };
  const hitTest = (ev) => {
    const box = cv.getBoundingClientRect();
    if (!box.width || !box.height) return { mode: "move", nx: 0.5, ny: 0.5, box };
    const nx = Math.min(1, Math.max(0, (ev.clientX - box.left) / box.width));
    const ny = Math.min(1, Math.max(0, (ev.clientY - box.top) / box.height));
    const tx = 20 / box.width, ty = 20 / box.height, b = frameBounds(f);
    const nearL = Math.abs(nx - b.l) <= tx, nearR = Math.abs(nx - b.r) <= tx;
    const nearT = Math.abs(ny - b.t) <= ty, nearB = Math.abs(ny - b.b) <= ty;
    const inX = nx >= b.l - tx && nx <= b.r + tx, inY = ny >= b.t - ty && ny <= b.b + ty;
    let mode;
    if (nearL && nearT) mode = "nw";
    else if (nearR && nearT) mode = "ne";
    else if (nearL && nearB) mode = "sw";
    else if (nearR && nearB) mode = "se";
    else if (nearT && inX) mode = "n";
    else if (nearB && inX) mode = "s";
    else if (nearL && inY) mode = "w";
    else if (nearR && inY) mode = "e";
    else if (nx > b.l && nx < b.r && ny > b.t && ny < b.b && (f.w < 0.999 || f.h < 0.999)) mode = "move";
    else mode = "draw";
    return { mode, nx, ny, box };
  };
  cv.addEventListener("pointerdown", (ev) => {
    if (!img) return;
    const hit = hitTest(ev);
    drag = { mode: hit.mode, sx: hit.nx, sy: hit.ny, cx: ev.clientX, cy: ev.clientY, f: { ...f }, b: frameBounds(f) };
    cv.style.cursor = hit.mode === "move" ? "grabbing" : CURSORS[hit.mode];
    cv.setPointerCapture(ev.pointerId);
    draw();
  });
  cv.addEventListener("pointermove", (ev) => {
    if (!img) return;
    if (!drag) { cv.style.cursor = CURSORS[hitTest(ev).mode]; return; }
    const box = cv.getBoundingClientRect();
    const nx = Math.min(1, Math.max(0, (ev.clientX - box.left) / box.width));
    const ny = Math.min(1, Math.max(0, (ev.clientY - box.top) / box.height));
    const dx = nx - drag.sx, dy = ny - drag.sy;
    if (drag.mode === "move") {
      set({ ...drag.f, x: drag.f.x + dx, y: drag.f.y + dy });
    } else if (drag.mode === "draw") {
      if (Math.hypot(ev.clientX - drag.cx, ev.clientY - drag.cy) < 8) return;
      const l = Math.min(drag.sx, nx), r = Math.max(drag.sx, nx);
      const t = Math.min(drag.sy, ny), b = Math.max(drag.sy, ny);
      if (r - l >= MIN_SIDE || b - t >= MIN_SIDE) set(fromBounds(drag.f.rotate, l, t, Math.max(r, l + MIN_SIDE), Math.max(b, t + MIN_SIDE)));
    } else {
      let { l, t, r, b } = drag.b;
      if (drag.mode.includes("w")) l = Math.min(r - MIN_SIDE, Math.max(0, nx));
      if (drag.mode.includes("e")) r = Math.max(l + MIN_SIDE, Math.min(1, nx));
      if (drag.mode.includes("n")) t = Math.min(b - MIN_SIDE, Math.max(0, ny));
      if (drag.mode.includes("s")) b = Math.max(t + MIN_SIDE, Math.min(1, ny));
      set(fromBounds(drag.f.rotate, l, t, r, b));
    }
  });
  for (const e of ["pointerup", "pointercancel"]) cv.addEventListener(e, (ev) => {
    if (!drag) return;
    drag = null;
    cv.style.cursor = CURSORS[hitTest(ev).mode];
    draw();
  });
  cv.addEventListener("wheel", (ev) => {
    if (!ev.ctrlKey) return;
    ev.preventDefault();
    setZoom(f.zoom + (ev.deltaY < 0 ? 0.15 : -0.15));
  }, { passive: false });
  cv.addEventListener("keydown", (ev) => {
    const step = ev.shiftKey ? 0.1 : 0.02;
    if (ev.key === "ArrowLeft") { ev.preventDefault(); set({ ...f, x: f.x - step }); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); set({ ...f, x: f.x + step }); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); set({ ...f, y: f.y - step }); }
    else if (ev.key === "ArrowDown") { ev.preventDefault(); set({ ...f, y: f.y + step }); }
    else if (ev.key === "+" || ev.key === "=") { ev.preventDefault(); setZoom(f.zoom + 0.15); }
    else if (ev.key === "-") { ev.preventDefault(); setZoom(f.zoom - 0.15); }
  });
  const turn = (d) => {
    const cw = d > 0;
    set({ ...f, rotate: f.rotate + d, x: cw ? 1 - f.y : f.y, y: cw ? f.x : 1 - f.x, w: f.h, h: f.w });
  };
  const btn = (label, onclick, cls) => h("button", { type: "button", onclick, ...(cls ? { class: cls } : {}) }, label);
  const originalFiles = async () => {
    const [m, mt] = await Promise.all([blobSha(`pieces/${id}-master.jpg`), blobSha(`pieces/${id}-master-thumb.jpg`)]);
    return [{ path: `pieces/${id}.jpg`, sha: m }, { path: `pieces/${id}-thumb.jpg`, sha: mt },
      { path: `pieces/${id}-master.jpg`, remove: true }, { path: `pieces/${id}-master-thumb.jpg`, remove: true }];
  };
  const restore = btn(T.img_restore, () => save(originalFiles, null), "secondary");
  const box = h("div", { class: "frame-editor" }, cv,
    h("div", { class: "frame-tools" }, btn(T.turn_left, () => turn(-90), "secondary"), btn(T.turn_right, () => turn(90), "secondary"),
      h("label", { class: "zoom" }, T.zoom, zoom), btn(T.img_center, () => set(FRAME0), "secondary"),
      btn(T.img_save, () => save(async () => {
        const changes = [];
        if (!hasMaster) {  // first framing: the current published files become the original (same blobs, no upload)
          const [j, t] = await Promise.all([blobSha(`pieces/${id}.jpg`), blobSha(`pieces/${id}-thumb.jpg`)]);
          changes.push({ path: `pieces/${id}-master.jpg`, sha: j }, { path: `pieces/${id}-master-thumb.jpg`, sha: t });
        }
        const big = await toJpeg(renderFrame(img, f, 1600), 0.82), small = await toJpeg(renderFrame(img, f, 600), 0.78);
        changes.push({ path: `pieces/${id}.jpg`, bytes: new Uint8Array(await big.arrayBuffer()) },
          { path: `pieces/${id}-thumb.jpg`, bytes: new Uint8Array(await small.arrayBuffer()) });
        return changes;
      }, f))),
    h("small", {}, T.img_help), out);
  // Save the files and the frame together; frame null = back to the original (no frame, no master).
  async function save(files, frame) {
    for (const b of box.querySelectorAll("button")) b.disabled = true;
    out.replaceChildren(msg(T.loading));
    try {
      if (frame && isFrame0(frame)) {  // centred and whole = the original: restore it, or nothing to do
        if (hasMaster) return await save(originalFiles, null);
        out.replaceChildren();
        for (const b of box.querySelectorAll("button")) b.disabled = false;
        return;
      }
      const changes = await files();
      const file = await getFile(`edits/${id}.json`), ed = file ? JSON.parse(file.text) : {};
      if (frame && !isFrame0(frame)) ed.frame = serializeFrame(frame); else delete ed.frame;
      changes.push(Object.keys(ed).length ? { path: `edits/${id}.json`, bytes: enc.encode(JSON.stringify(ed, null, 1) + "\n") }
        : file ? { path: `edits/${id}.json`, remove: true } : null);
      await commitFiles(changes.filter(Boolean), `Admin: ${id} (${frame ? "framing" : "original image"})`);
      p.edited = true;
      const note = await republish();
      await pieceView(id);
      app.querySelector(".frame-editor").after(msg(note || T.img_saved, !!note));
    } catch (err) {
      out.replaceChildren(msg(`${T.error}: ${err.message}`, true));
      for (const b of box.querySelectorAll("button")) b.disabled = false;
    }
  }
  (async () => {
    try {
      const master = await rawFile(`pieces/${id}-master.jpg`);
      hasMaster = !!master;
      const blob = master || (await rawFile(`pieces/${id}.jpg`));
      if (!blob) throw new Error(`pieces/${id}.jpg`);
      const el = new Image();
      el.src = URL.createObjectURL(blob);
      await el.decode();
      img = el;
      if (hasMaster) box.querySelector(".frame-tools").append(restore);
      draw();
    } catch (err) { out.replaceChildren(msg(`${T.error}: ${err.message}`, true)); }
  })();
  return box;
}

// trazos.toml: only top-level `key = value` lines are read or written; everything else is kept.
function tomlGet(text, key) {
  const a = new RegExp(`^${key}\\s*=\\s*(\\[[^\\]]*\\])`, "m").exec(text);
  if (a) { try { return JSON.parse(a[1].replace(/,\s*\]$/, "]")); } catch (_) { return undefined; } }
  const m = new RegExp(`^${key}\\s*=\\s*(.*)$`, "m").exec(text);
  if (!m) return undefined;
  const v = m[1].trim();
  if (v.startsWith('"')) { const s = /^"((?:[^"\\]|\\.)*)"/.exec(v); return s ? JSON.parse(`"${s[1]}"`) : ""; }
  return /^true\b/.test(v) ? true : /^false\b/.test(v) ? false : v.replace(/\s*#.*$/, "");
}
function tomlSet(text, key, value) {
  const re = new RegExp(`^${key}\\s*=(\\s*\\[[^\\]]*\\]|.*)$\\n?`, "m");  // an array may span lines
  if (value === null) return text.replace(re, "");
  const line = `${key} = ${typeof value === "boolean" ? value : JSON.stringify(value)}`;
  if (re.test(text)) return text.replace(re, line + "\n");
  const table = /^\[/m.exec(text);
  return table ? text.slice(0, table.index) + line + "\n" + text.slice(table.index)
    : text.replace(/\n?$/, "\n") + line + "\n";
}

async function settingsView() {
  show(h("p", {}, T.loading));
  const file = await getFile("trazos.toml");
  const toml = file.text, get = (k) => tomlGet(toml, k);
  const out = h("div");
  const form = h("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    const artist = form.elements.namedItem("artist").value.trim();
    if (!artist) return out.replaceChildren(msg(T.need_artist, true));
    let t = toml;
    t = tomlSet(t, "artist", artist);
    t = tomlSet(t, "title", form.elements.namedItem("site_title").value.trim() || null);
    t = tomlSet(t, "rights", form.elements.namedItem("rights").value.trim() || null);
    t = tomlSet(t, "protect", form.elements.namedItem("protect").checked);
    const tech = splitList(form.elements.namedItem("techniques").value);
    t = tomlSet(t, "techniques", tech.length ? tech : null);
    busy(form, true);
    try {
      let note = null;
      if (t !== toml) { await putFile("trazos.toml", t, file.sha, "Admin: ajustes"); committer = undefined; note = await republish(); }
      // data.json is rebuilt with the site; until then the pieces use the new list from here.
      data.techniques = uniq([...(tech.length ? tech : data.default_techniques || []),
        ...data.pieces.flatMap((p) => String(p.technique || "").split(","))]);
      await settingsView();
      app.querySelector("form").before(savedMsg(note));
    } catch (err) {
      out.replaceChildren(msg(`${T.error}: ${err.message}`, true));
      busy(form, false);
    }
  } },
    h("label", {}, T.site_title, h("input", { type: "text", name: "site_title", value: get("title") || "" })),
    h("label", {}, T.artist, h("input", { type: "text", name: "artist", value: get("artist") || "", required: true })),
    h("label", {}, T.rights, h("textarea", { name: "rights" }, get("rights") || "")),
    h("label", { class: "check" }, h("input", { type: "checkbox", name: "protect", checked: get("protect") !== false }), T.protect),
    h("label", {}, T.techniques, h("textarea", { name: "techniques", placeholder: (data.default_techniques || []).join(", ") },
      Array.isArray(get("techniques")) ? get("techniques").join(", ") : "")),
    h("button", {}, T.save));

  const pwOut = h("div");
  const pw = h("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    const np = pw.elements.namedItem("password").value;
    if (np.length < 12 || np !== pw.elements.namedItem("password2").value) return pwOut.replaceChildren(msg(T.bad_pw, true));
    busy(pw, true);
    try {
      const old = await getFile("admin-key.json");
      await putFile("admin-key.json", await seal(token, np), old && old.sha, "Admin: contraseña cambiada");
      const note = await republish();
      pw.reset();
      pwOut.replaceChildren(msg(note || T.pw_changed, !!note));
    } catch (err) {
      pwOut.replaceChildren(msg(`${T.error}: ${err.message}`, true));
    }
    busy(pw, false);
  } },
    h("input", { type: "text", name: "user", value: "admin", autocomplete: "username", hidden: true }),
    h("label", {}, T.new_pw, h("input", { type: "password", name: "password", autocomplete: "new-password", minlength: "12", required: true })),
    h("label", {}, T.password2, h("input", { type: "password", name: "password2", autocomplete: "new-password", minlength: "12", required: true })),
    h("button", {}, T.change_pw));
  show(h("h1", {}, T.settings), out, form, h("h2", {}, T.change_pw), pwOut, pw);
}

async function route() {
  renderNav();
  if (!token) return loginView();
  const m = /^#\/(piece\/([\w-]+)|settings)?$/.exec(location.hash || "#/");
  try {
    if (m && m[2]) await pieceView(m[2]);
    else if (m && m[1] === "settings") await settingsView();
    else await listView();
  } catch (err) {
    if (/GitHub 401/.test(err.message)) { setToken(null); return route(); }  // token revoked or expired
    show(msg(`${T.error}: ${err.message}`, true));
  }
}

(async () => {
  data = await (await fetch("data.json", { cache: "no-store" })).json();
  T = S[data.lang] || S.es;
  window.addEventListener("hashchange", route);
  await route();
})();
