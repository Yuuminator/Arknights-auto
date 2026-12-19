// Shared app state + the live WebSocket. Views read `app` directly (Svelte 5 runes).
import { api, LoginRequired } from "./api.js";
import { friendly } from "./errors.js";

const BUILT_IN = Array.from({ length: 7 }, (_, i) => `/wallpapers/wall-${i + 1}.webp`);
const ls = {
  get: (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};

export const app = $state({
  ready: false,
  me: { local: false, authed: false, pin_set: false },
  needLogin: false,
  loginMsg: "",
  view: "home",
  jobs: { current: null, queue: [], history: [] },
  emulator: null,
  log: [],
  sanity: { known: false },
  progress: null,         // daily done today? annihilation runs this week (server/progress.py)
  settings: { use_potions: false, potion_max: 1 },
  info: { presets: [], features: [], lan_urls: [] },
  events: [],
  toasts: [],
  // bumped when the server says something changed, so open views reload
  tick: { base: 0, plan: 0, inventory: 0, recruit: 0, autofarm: 0 },
  // looks (saved on this device)
  theme: ls.get("ak.themeMode", "system"),         // system | dark | light
  wallOn: ls.get("ak.wallOn", true),
  wallDim: ls.get("ak.wallDim2", 74),               // 0-95 % darkening (lightening in light mode) over the art
  wall: "",
  version: null,
  update: null,
  maaUpdate: null,        // { current, latest, available, ask, updating }: new version of MAA itself
  sleepUntil: 0,          // "going to sleep" countdown end (ms), 0 = none
  cursed: ls.get("ak.cursed", false),   // easter egg: lost the staring contest (red/black theme)
  staring: false,                       // the staring-contest video is playing full screen
  offline: false,         // lost the panel (restarting after an update, ...): shows "Reconnecting"
  confirm: null,          // the open confirmation window (lib/ConfirmDialog.svelte), or null
  whatsNew: null,         // { versions: [...] } while the "What's new" window is open
  myWalls: ls.get("ak.myWalls", []),   // official wallpapers downloaded on this PC (server/wallpapers.py)
});
const walls = () => [...BUILT_IN, ...app.myWalls.map((w) => w.url)];

// ------------------------------------------------------------------ toasts
let toastId = 0;
const toastTimers = new Map();
export function toast(text, kind = "info", ms = 5000) {
  // the same message again (e.g. clicking "Check for updates" a few times): keep one, restart its timer
  let t = app.toasts.find((x) => x.text === text && x.kind === kind);
  if (!t) {
    t = { id: ++toastId, text, kind };
    app.toasts.push(t);
  }
  const id = t.id;
  clearTimeout(toastTimers.get(id));
  toastTimers.set(id, setTimeout(() => { app.toasts = app.toasts.filter((x) => x.id !== id); toastTimers.delete(id); }, ms));
}

// ------------------------------------------------------------------ confirmation window
// const ok = await askConfirm({ title, text: "..." | ["para", ...], ok: "Update", danger, icon })
let confirmDone = null;
export function askConfirm(opts) {
  if (confirmDone) confirmDone(false);           // only one at a time
  return new Promise((resolve) => {
    confirmDone = resolve;
    app.confirm = { ...opts };
  });
}
export function answerConfirm(yes) {
  const done = confirmDone;
  confirmDone = null;
  app.confirm = null;
  done?.(!!yes);
}

// ------------------------------------------------------------------ what's new after an update
// Sortable version, like server/updater.py: 2.4.1-dev.2 < 2.4.1 < 2.4.2
export function vkey(v) {
  const [base, dev] = String(v || "0").split("-");
  const n = (base.match(/\d+/g) || []).slice(0, 3).map(Number);
  while (n.length < 3) n.push(0);
  const d = dev && /dev/.test(dev) ? [0, Number((dev.match(/\d+/) || [0])[0])] : [1, 0];
  return [...n, ...d];
}
const vcmp = (a, b) => { const x = vkey(a), y = vkey(b); for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0; };

async function changelog() {
  try { return (await api("/api/changelog")).versions || []; } catch { return []; }
}
// After an update: show what changed since the version this device last saw (once).
async function checkWhatsNew() {
  const cur = app.version?.version;
  if (!cur) return;
  const seen = ls.get("ak.seenVersion", null);
  ls.set("ak.seenVersion", cur);
  if (!seen || vcmp(cur, seen) <= 0) return;          // first run, or nothing newer
  const release = cur.split("-")[0];                  // a testing build shows its coming release's notes
  const versions = (await changelog()).filter((v) => vcmp(v.version, seen.split("-")[0]) > 0 && vcmp(v.version, release) <= 0
                                                  && v.items?.length);
  if (versions.length) app.whatsNew = { versions, from: seen, to: cur };
}
export async function openWhatsNew() {
  const versions = (await changelog()).filter((v) => v.items?.length).slice(0, 4);
  app.whatsNew = { versions, to: app.version?.version };
}

// ------------------------------------------------------------------ theme + wallpaper
const mq = matchMedia("(prefers-color-scheme: dark)");
export function applyTheme() {
  const dark = app.cursed || app.theme === "dark" || (app.theme === "system" && mq.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  if (app.cursed) document.documentElement.dataset.cursed = "1";
  else delete document.documentElement.dataset.cursed;
  localStorage.setItem("ak.theme", app.theme);        // read by index.html before first paint
  ls.set("ak.themeMode", app.theme);
}
mq.addEventListener?.("change", applyTheme);
export function setTheme(t) { app.theme = t; applyTheme(); }
// easter egg (Settings -> About -> "Dare to stare?" x7)
export function startStare() { app.staring = true; }
export function endStare() { app.staring = false; app.cursed = true; ls.set("ak.cursed", true); applyTheme(); }
// the video couldn't play: close it as if nothing happened (no curse)
export function cancelStare() { app.staring = false; }
export function liftCurse() { app.cursed = false; ls.set("ak.cursed", false); applyTheme(); }
export function cycleTheme() {
  const dark = document.documentElement.dataset.theme === "dark";
  setTheme(dark ? "light" : "dark");
}
export function pickWallpaper(next = false) {
  const WALLS = walls();
  const last = ls.get("ak.lastWall", -1);
  let i = Math.floor(Math.random() * WALLS.length);
  if (WALLS.length > 1 && (i === last || (next && WALLS[i] === app.wall))) i = (i + 1 + Math.floor(Math.random() * (WALLS.length - 1))) % WALLS.length;
  ls.set("ak.lastWall", i);
  app.wall = WALLS[i];
}
export function setWallpaper(url) { app.wall = url; app.wallOn = true; saveLooks(); }
export function setMyWalls(list) {
  app.myWalls = list || [];
  ls.set("ak.myWalls", $state.snapshot(app.myWalls));
  if (app.wall.startsWith("/mywallpapers/") && !app.myWalls.some((w) => w.url === app.wall)) pickWallpaper(true);
}
export async function refreshMyWalls() {
  try { setMyWalls((await api("/api/wallpapers")).wallpapers); } catch { /* offline */ }
}
export function saveLooks() {
  ls.set("ak.wallOn", app.wallOn);
  ls.set("ak.wallDim2", app.wallDim);
}
export const savedPref = ls;

// ------------------------------------------------------------------ loading
export async function call(fn) {
  try { return await fn(); }
  catch (e) {
    if (e instanceof LoginRequired) { app.needLogin = true; return null; }
    throw e;
  }
}

export async function refreshStatus() {
  const s = await call(() => api("/api/status"));
  if (!s) return;
  app.jobs = s.jobs;
  app.emulator = s.emulator;
  app.log = s.log.slice(-400);
}
export async function refreshEmulator() {
  if (document.hidden) return;
  try { const s = await api("/api/status"); app.emulator = s.emulator; app.jobs = s.jobs; } catch { /* offline */ }
}
export async function refreshProgress() {
  try { app.progress = await api("/api/progress"); } catch { /* keep old */ }
}
export async function refreshSanity() {
  try { app.sanity = await api("/api/sanity"); } catch { /* keep old */ }
}
export async function saveSettings(body) {
  try { app.settings = await api("/api/settings", body); }
  catch (e) { toast(e.message, "bad"); }
}
export async function checkUpdate(manual = false) {
  try {
    app.update = await api("/api/update/check");
    if (manual && !app.update.available) toast(app.update.message || "You're on the latest version.", "good");
  } catch (e) { if (manual) toast(e.message, "bad"); }
}

export async function refreshMaaUpdate() {
  try { app.maaUpdate = await api("/api/maa-update"); } catch { /* keep old */ }
}
// what: "install" | "later" | "check"
export async function maaUpdate(what) {
  try { app.maaUpdate = await api(`/api/maa-update/${what}`, {}); return true; }
  catch (e) { toast(e.message, "bad"); return false; }
}

export async function boot() {
  app.me = await api("/api/me");
  if (!app.me.authed) {
    app.needLogin = true;
    app.loginMsg = app.me.pin_set ? "Enter the PIN you set on your PC."
      : "No PIN set yet. Open the app on your PC and set one in Settings.";
    return;
  }
  app.needLogin = false;
  const [info, settings, ver] = await Promise.all([
    api("/api/info"), api("/api/settings"), api("/api/version").catch(() => null)]);
  app.info = info;
  app.settings = settings;
  app.version = ver;
  api("/api/events").then((r) => { app.events = r.events; }).catch(() => { app.events = []; });
  // don't wait for the status: asking the emulator for its state can take a few seconds
  refreshStatus().catch(() => {});
  refreshSanity();
  refreshProgress();
  refreshMyWalls();
  refreshMaaUpdate();
  checkWhatsNew();
  app.ready = true;
  connectWs();
  setInterval(refreshEmulator, 15000);
  setTimeout(() => checkUpdate(false), 4000);
}

// ------------------------------------------------------------------ live updates
let ws, wsRetry = 1000, wsDropped = false;
let offlineTimer;
function connectWs() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => {
    wsRetry = 1000;
    clearTimeout(offlineTimer);
    app.offline = false;
    if (wsDropped) {
      // the server restarted (update, crash, restart): reload everything we show
      wsDropped = false;
      // a new version: reload the page itself, so the window runs the new screens too
      api("/api/version").then((v) => {
        const was = app.version;
        if (v && was && (v.version !== was.version || (v.build && was.build && v.build !== was.build))) location.reload();
      }).catch(() => {});
      refreshStatus().catch(() => {});
      refreshSanity();
      refreshProgress();
      refreshMaaUpdate();
      for (const k of Object.keys(app.tick)) app.tick[k]++;
    }
  };
  ws.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    switch (ev.type) {
      case "log":
        app.log.push(ev);
        if (app.log.length > 400) app.log.splice(0, app.log.length - 400);
        break;
      case "status": app.jobs = ev.status; break;
      case "inventory": app.tick.inventory++; break;
      case "plan_updated": case "plan_done": app.tick.plan++; break;
      case "base": app.tick.base++; break;
      case "autofarm": app.tick.autofarm++; break;
      case "maa_update": refreshMaaUpdate(); break;
      case "recruit": app.tick.recruit++; break;
      case "sanity": refreshSanity(); break;
      case "progress": refreshProgress(); break;
      case "sleep_countdown": app.sleepUntil = Date.now() + ev.seconds * 1000; break;
      case "sleep_cancelled": case "sleep_now": app.sleepUntil = 0; break;
      case "job_done": {
        const j = ev.job;
        const why = j.message && j.message !== "Finished" ? friendly(j.message).text : "";
        toast(`${j.label}: ${j.state}${why ? ` (${why})` : ""}`, j.state === "done" ? "good" : "bad");
        refreshEmulator();
        if (j.kind === "maaupdate") refreshMaaUpdate();
        break;
      }
      case "task_error":
        toast(`${ev.task} failed. If it's a new event stage, try "Last stage".`, "bad", 8000);
        break;
    }
  };
  ws.onclose = (e) => {
    if (e.code === 4401) { app.needLogin = true; return; }
    wsDropped = true;
    // only show "Reconnecting" if it doesn't come back right away (no flicker on short drops)
    clearTimeout(offlineTimer);
    offlineTimer = setTimeout(() => { app.offline = true; }, 1500);
    setTimeout(connectWs, wsRetry);
    wsRetry = Math.min(wsRetry * 2, 15000);
  };
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && app.ready) { refreshStatus().catch(() => {}); refreshSanity(); refreshProgress(); }
});

// ------------------------------------------------------------------ jobs
export async function startJob(body) {
  try {
    const r = await call(() => api("/api/run", body));
    if (r) toast(`Queued: ${r.job.label}`);
    return r;
  } catch (e) { toast(e.message, "bad"); return null; }
}
export async function stopAll() {
  try { await api("/api/stop", {}); } catch (e) { toast(e.message, "bad"); }
}
