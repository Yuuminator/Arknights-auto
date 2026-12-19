<script>
  import { onMount } from "svelte";
  import { app, boot, applyTheme, pickWallpaper, cycleTheme, stopAll, maaUpdate, endStare, cancelStare } from "./lib/state.svelte.js";
  import { api } from "./lib/api.js";
  import Icon from "./lib/Icon.svelte";
  import ConfirmDialog from "./lib/ConfirmDialog.svelte";
  import WhatsNew from "./lib/WhatsNew.svelte";
  import Home from "./views/Home.svelte";
  import Recruit from "./views/Recruit.svelte";
  import Base from "./views/Base.svelte";
  import Planner from "./views/Planner.svelte";
  import Settings from "./views/Settings.svelte";

  const NAV = [
    { id: "home", label: "Home", icon: "home" },
    { id: "recruit", label: "Recruitment", icon: "recruit" },
    { id: "base", label: "Base", icon: "base" },
    { id: "planner", label: "Planner", icon: "planner" },
    { id: "settings", label: "Settings", icon: "settings" },
  ];
  const TITLES = { home: "Home", recruit: "Recruitment", base: "Base rotation", planner: "Operator planner", settings: "Settings" };

  let pin = $state("");
  let now = $state(Date.now());
  setInterval(() => (now = Date.now()), 500);
  async function cancelSleep() {
    app.sleepUntil = 0;
    try { await api("/api/base/sleep/cancel", {}); } catch { /* server asleep or gone */ }
  }
  let loginErr = $state("");
  let bootErr = $state("");

  function go(id) {
    app.view = id;
    history.replaceState(null, "", id === "home" ? "#" : `#${id}`);
  }
  function fromHash() {
    const v = location.hash.slice(1);
    app.view = NAV.some((n) => n.id === v) ? v : "home";
  }

  async function login(e) {
    e.preventDefault();
    loginErr = "";
    try { await api("/api/login", { pin }); pin = ""; await boot(); }
    catch (err) { loginErr = err.message; }
  }

  onMount(() => {
    applyTheme();
    pickWallpaper();
    fromHash();
    addEventListener("hashchange", fromHash);
    boot().catch((e) => { bootErr = `Can't reach the panel server: ${e.message}`; });
  });

  const emu = $derived.by(() => {
    const e = app.emulator;
    if (!e) return { cls: "", text: "Emulator…" };
    if (e.error) return { cls: "err", text: "Emulator not found" };
    const name = (e.emulator || "Emulator").replace(/ (Player )?\d+$/, "").replace(" (manual)", "");
    if (e.android_started) return { cls: "on", text: `${name} running` };
    if (e.process_started) return { cls: "busy", text: `${name} starting` };
    return { cls: "", text: `${name} off` };
  });
  const sanityNow = $derived.by(() => {
    const s = app.sanity;
    if (!s?.known) return null;
    const gained = Math.floor((Date.now() / 1000 - s.read_at) / s.regen_secs);
    return s.read >= s.max ? s.read : Math.min(s.max, s.read + Math.max(0, gained));
  });
  // easter egg video: start it ourselves (if the sound is blocked, play it muted). The curse only
  // happens once the video really played. If it can't play at all, nothing happens: no curse.
  let stareVid = null;
  function stareVideo(v) {
    stareVid = v;
    const fail = (why) => { console.warn("stare video:", why); cancelStare(); };
    v.play().catch(() => { v.muted = true; v.play().catch((e) => fail(e?.name || "blocked")); });
    const onErr = () => fail(`error ${v.error?.code ?? "?"}`);
    const onEnd = () => { if (v.duration && v.currentTime >= v.duration - 0.5) endStare(); else cancelStare(); };
    // nothing on screen after 4 s (stuck loading): give up quietly
    const t = setTimeout(() => { if (!(v.currentTime > 0)) fail("didn't start"); }, 4000);
    v.addEventListener("error", onErr);
    v.addEventListener("ended", onEnd);
    return { destroy() { clearTimeout(t); stareVid = null; v.removeEventListener("error", onErr); v.removeEventListener("ended", onEnd); } };
  }
  // Esc: skipping a video that's playing still counts; if it never started, nothing happens
  function stareEsc() { if (stareVid && stareVid.currentTime > 0) endStare(); else cancelStare(); }
  const dark = $derived(app.theme === "dark" || (app.theme === "system" && document.documentElement.dataset.theme === "dark"));
</script>

{#if app.cursed}
  <!-- easter egg: the staring contest is now the background -->
  <video class="wall cursed-bg" src="/easter/stare.mp4" autoplay muted loop playsinline></video>
  <div class="wall-tint" style="--dim: {Math.max(0.45, app.wallDim / 100)}"></div>
{:else if app.wallOn && app.wall}
  <div class="wall" style="background-image: url('{app.wall}')"></div>
  <div class="wall-tint" style="--dim: {app.wallDim / 100}"></div>
{/if}

<svelte:window onkeydown={(e) => { if (app.staring && e.key === "Escape") stareEsc(); }} />

{#if app.staring}
  <div class="stare" role="dialog" aria-label="Staring contest">
    <!-- the sides: a blurred, darker copy fills the space the video doesn't cover (no black bars) -->
    <video class="stare-fill" src="/easter/stare.mp4" autoplay muted playsinline aria-hidden="true"></video>
    <!-- svelte-ignore a11y_media_has_caption -->
    <video class="stare-main" src="/easter/stare.mp4" playsinline preload="auto" use:stareVideo></video>
    <span class="stare-skip">Esc to look away</span>
  </div>
{/if}

{#if app.needLogin}
  <main class="login">
    <form class="card login-box" onsubmit={login}>
      <h1>Arknights Auto Daily</h1>
      <p class="muted">{app.loginMsg || "Enter the PIN you set on your PC."}</p>
      <input type="password" inputmode="numeric" pattern="[0-9]*" maxlength="12" placeholder="PIN"
             aria-label="PIN" autocomplete="current-password" bind:value={pin} required />
      <button class="btn primary" type="submit">Unlock</button>
      {#if loginErr}<p class="err">{loginErr}</p>{/if}
    </form>
  </main>
{:else}
  <div class="shell">
    <aside class="side">
      <div class="brand">
        <img src="/favicon.svg" alt="" width="28" height="28" />
        <div><b>Auto Daily</b><small>Arknights · MAA</small></div>
      </div>
      <nav>
        {#each NAV as n (n.id)}
          <button class="nav" class:active={app.view === n.id} onclick={() => go(n.id)} aria-current={app.view === n.id ? "page" : undefined}>
            <Icon name={n.icon} />
            <span>{n.label}</span>
            {#if n.id === "settings" && app.update?.available}<i class="upd" title="Update available"></i>{/if}
          </button>
        {/each}
      </nav>
      <div class="side-foot">
        <button class="btn ghost icon" onclick={cycleTheme} title={dark ? "Light mode" : "Dark mode"} aria-label="Toggle dark mode">
          <Icon name={dark ? "sun" : "moon"} />
        </button>
        <button class="btn ghost icon" onclick={() => pickWallpaper(true)} title="Next wallpaper" aria-label="Next wallpaper">
          <Icon name="image" />
        </button>
        <span class="ver muted small">{app.version?.version ? `v${app.version.version}` : ""}</span>
      </div>
    </aside>

    <section class="main">
      <header class="top">
        <h1>{TITLES[app.view]}</h1>
        <div class="status">
          {#if app.jobs.current}
            <span class="pill job" title={app.jobs.current.step || ""}>
              <i class="dot busy"></i><b>{app.jobs.current.label}</b>
              {#if app.jobs.current.step}<span class="step">· {app.jobs.current.step}</span>{/if}
              {#if app.jobs.queue.length}<span>+{app.jobs.queue.length} queued</span>{/if}
            </span>
            <button class="btn danger sm" onclick={stopAll}><Icon name="stop" size={13} /> Stop</button>
          {/if}
          {#if sanityNow != null}
            <span class="pill" title="Last sanity MAA read, plus 1 every 6 minutes"><Icon name="bolt" size={13} /> <b>{sanityNow}</b>/{app.sanity.max}</span>
          {/if}
          <span class="pill" title={app.emulator?.emulator || ""}><i class="dot {emu.cls}"></i>{emu.text}</span>
        </div>
      </header>

      <div class="content">
        {#if app.ready && app.me.local && app.maaUpdate?.ask && !app.maaUpdate.updating}
          <div class="card maa-ask" role="status">
            <Icon name="download" size={18} />
            <p><b>MAA {app.maaUpdate.latest} is available.</b> You have {app.maaUpdate.current}. Update now?
              <span class="muted small">About 280 MB. Jobs wait until it's done.</span></p>
            <div class="row">
              <button class="btn primary sm" onclick={() => maaUpdate("install")}>Update MAA</button>
              <button class="btn sm" title="Asks again in 12 hours" onclick={() => maaUpdate("later")}>Not now</button>
            </div>
          </div>
        {/if}
        {#if bootErr}
          <div class="card"><p class="note bad">{bootErr}</p></div>
        {:else if !app.ready}
          <div class="loading muted">Loading…</div>
        {:else if app.view === "home"}<Home />
        {:else if app.view === "recruit"}<Recruit />
        {:else if app.view === "base"}<Base />
        {:else if app.view === "planner"}<Planner />
        {:else if app.view === "settings"}<Settings />
        {/if}
      </div>
    </section>
  </div>
{/if}

{#if app.offline}
  <div class="sleepbar offline" role="status">
    <span class="spin" aria-hidden="true"></span>
    <span><b>Reconnecting to the panel…</b> It's probably restarting (for example after an update). This page catches up by itself.</span>
  </div>
{/if}

{#if app.sleepUntil}
  {@const left = Math.max(0, Math.ceil((app.sleepUntil - now) / 1000))}
  <div class="sleepbar" role="alert">
    <Icon name="moon" size={16} />
    <span>Shift done and nobody's using the PC: <b>going to sleep in {left} s</b>. Windows wakes it for the next shift.</span>
    <button class="btn sm" onclick={cancelSleep}>Cancel</button>
  </div>
{/if}

<ConfirmDialog />
<WhatsNew />

<div class="toasts" aria-live="polite">
  {#each app.toasts as t (t.id)}
    <div class="toast {t.kind}">{t.text}</div>
  {/each}
</div>

<style>
  .wall { position: fixed; inset: 0; z-index: -2; background: center / cover no-repeat; transform: scale(1.02);
    animation: fadein .8s ease; }
  /* a <video> doesn't stretch like a background picture: pin it to the window and crop to fill, centred */
  .cursed-bg { position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; transform: none;
    object-fit: cover; object-position: 50% 50%; filter: saturate(1.15) !important; }
  .stare { position: fixed; inset: 0; z-index: 1000; background: #000; display: grid; place-items: center; animation: fadein .25s ease; }
  .stare video { position: absolute; inset: 0; margin: auto; width: 100%; height: 100%; object-position: 50% 50%; }
  .stare-main { object-fit: contain; }
  .stare-fill { object-fit: cover; filter: blur(28px) brightness(.55) saturate(1.2); transform: scale(1.12); }
  .stare-skip { position: absolute; right: 16px; bottom: 12px; font-size: 11px; color: rgba(255, 255, 255, .35); }
  .wall-tint { position: fixed; inset: 0; z-index: -1;
    background:
      radial-gradient(130% 100% at 60% 40%, transparent 35%, rgba(var(--wall-tint), .55) 100%),
      rgba(var(--wall-tint), var(--dim)); }
  :global(:root[data-theme="dark"]) .wall { filter: brightness(.82) saturate(.9); }
  @keyframes fadein { from { opacity: 0; } }

  .shell { display: grid; grid-template-columns: var(--side) 1fr; height: 100vh; }
  .side {
    display: flex; flex-direction: column; gap: 14px; padding: 14px 10px;
    background: var(--glass); border-right: 1px solid var(--line);
    backdrop-filter: blur(20px) saturate(1.2); -webkit-backdrop-filter: blur(20px) saturate(1.2);
  }
  .brand { display: flex; align-items: center; gap: 10px; padding: 2px 6px 6px; }
  .brand div { display: flex; flex-direction: column; line-height: 1.15; }
  .brand b { font-size: 15px; letter-spacing: .01em; }
  .brand small { color: var(--muted); font-size: 11px; }
  nav { display: flex; flex-direction: column; gap: 2px; }
  .nav { appearance: none; display: flex; align-items: center; gap: 11px; padding: 8px 10px; border-radius: 10px;
    border: 0; background: transparent; color: var(--muted); font: inherit; font-weight: 600; cursor: pointer; text-align: left; position: relative; }
  .nav:hover { background: var(--glass-2); color: var(--text); }
  .nav.active { background: color-mix(in srgb, var(--accent) 16%, var(--glass-2)); color: var(--text); }
  .nav.active::before { content: ""; position: absolute; left: -10px; top: 8px; bottom: 8px; width: 3px; border-radius: 3px; background: var(--accent); }
  .upd { width: 8px; height: 8px; border-radius: 50%; background: var(--good); margin-left: auto; }
  .side-foot { margin-top: auto; display: flex; align-items: center; gap: 4px; }
  .ver { margin-left: auto; padding-right: 6px; }

  .main { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
  .top { display: flex; align-items: center; gap: 12px; padding: 12px 18px; min-height: 56px; }
  .top h1 { font-size: 19px; font-weight: 700; letter-spacing: .01em; text-shadow: 0 1px 12px rgba(var(--wall-tint), .8); }
  .status { margin-left: auto; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
  .pill.job { max-width: 46vw; }
  .pill.job b { overflow: hidden; text-overflow: ellipsis; }
  .pill.job .step { color: var(--accent); overflow: hidden; text-overflow: ellipsis; }
  .content { flex: 1; overflow: auto; padding: 0 18px 18px; }
  .loading { padding: 40px; text-align: center; }
  .maa-ask { display: flex; flex-direction: row; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin-bottom: var(--gap);
    border-color: color-mix(in srgb, var(--maa) 55%, var(--line-2)); }
  .maa-ask p { margin: 0; flex: 1 1 260px; }

  .login { min-height: 100vh; display: grid; place-items: center; padding: 20px; }
  .login-box { width: min(340px, 100%); text-align: center; gap: 12px; }
  .login-box h1 { font-size: 20px; }
  .login-box input { text-align: center; font-size: 22px; letter-spacing: .3em; min-height: 44px; }
  .err { color: var(--bad); }

  .sleepbar { position: fixed; left: 50%; top: 14px; transform: translateX(-50%); z-index: 60; display: flex; align-items: center; gap: 10px;
    padding: 9px 12px 9px 14px; border-radius: 12px; background: var(--solid); border: 1px solid color-mix(in srgb, var(--maa) 55%, var(--line-2));
    box-shadow: 0 14px 34px rgba(0,0,0,.4); font-size: 13px; max-width: calc(100vw - 24px); }
  .sleepbar b { color: var(--accent); }
  .sleepbar.offline { border-color: color-mix(in srgb, var(--warn) 55%, var(--line-2)); }
  .sleepbar.offline b { color: var(--text); }
  .spin { width: 14px; height: 14px; border-radius: 50%; border: 2px solid var(--line-2); border-top-color: var(--warn);
    animation: spin .8s linear infinite; flex: none; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .toasts { position: fixed; right: 16px; bottom: 16px; z-index: 50; display: flex; flex-direction: column; gap: 8px; align-items: flex-end; pointer-events: none; }
  .toast { pointer-events: auto; max-width: 420px; padding: 9px 13px; border-radius: 11px; font-size: 13px;
    background: var(--solid); border: 1px solid var(--line-2); box-shadow: var(--shade); animation: slide .2s ease; }
  .toast.good { border-left: 3px solid var(--good); }
  .toast.bad { border-left: 3px solid var(--bad); }
  .toast.info { border-left: 3px solid var(--maa); }
  @keyframes slide { from { transform: translateY(8px); opacity: 0; } }

  /* phones / narrow windows: sidebar becomes a bottom bar */
  @media (max-width: 760px) {
    .shell { grid-template-columns: 1fr; grid-template-rows: 1fr auto; }
    .side { order: 2; flex-direction: row; padding: 6px; border-right: 0; border-top: 1px solid var(--line); gap: 0; }
    .brand, .side-foot { display: none; }
    nav { flex-direction: row; flex: 1; justify-content: space-around; }
    .nav { flex-direction: column; gap: 2px; font-size: 10.5px; padding: 6px 8px; }
    .nav.active::before { display: none; }
    .main { order: 1; }
    .top { padding: 10px 12px; }
    .top h1 { font-size: 16px; }
    .content { padding: 0 10px 12px; }
  }
</style>
