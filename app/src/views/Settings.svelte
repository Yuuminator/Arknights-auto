<script>
  import { app, setTheme, pickWallpaper, saveLooks, checkUpdate, toast, savedPref, saveSettings, maaUpdate,
           setWallpaper, setMyWalls, askConfirm, openWhatsNew, startStare, liftCurse } from "../lib/state.svelte.js";
  import { api } from "../lib/api.js";
  import Icon from "../lib/Icon.svelte";

  let newPin = $state("");
  let pinMsg = $state(null);
  let repo = $state(app.update?.repo || "");
  let updating = $state(false);
  let checking = $state(false);

  $effect(() => { if (app.update?.repo && !repo) repo = app.update.repo; });

  async function savePin(e) {
    e.preventDefault();
    try { await api("/api/pin", { pin: newPin }); newPin = ""; pinMsg = { ok: true, text: "PIN saved. Phones need to log in again." }; app.me.pin_set = true; }
    catch (err) { pinMsg = { ok: false, text: err.message }; }
  }
  const chan = $derived(app.update?.channel || "stable");
  let switchingChan = $state(false);
  async function setChannel(c) {
    if (c === chan) return;
    switchingChan = true;
    try { app.update = await api("/api/update/channel", { channel: c }); }
    catch (e) { toast(e.message, "bad"); }
    switchingChan = false;
  }
  async function check() { checking = true; await Promise.all([checkUpdate(true), maaUpdate("check")]); checking = false; }
  async function saveRepo() {
    try { await api("/api/update/repo", { repo: repo.trim() }); toast("Saved.", "good"); await check(); }
    catch (e) { toast(e.message, "bad"); }
  }
  async function update() {
    const sw = app.update?.switching, testing = chan === "testing";
    if (!await askConfirm({
      title: sw ? `Switch to ${testing ? "Testing" : "Stable"} (v${app.update.latest})?` : `Install version ${app.update?.latest || "update"}?`,
      icon: "download", ok: sw ? "Switch now" : "Update now", danger: sw && testing,
      text: [sw && testing ? "Testing builds have the newest features but may have bugs. You can switch back to Stable any time."
             : sw ? "This puts the stable version back on this PC." : "The new version is downloaded and installed now.",
             "The app restarts itself when it's done. Your settings, base plan, wallpapers and other data are kept."] })) return;
    updating = true;
    try {
      const r = await api("/api/update/apply", {});
      toast(r.message || "Updated. Restarting…", "good", 8000);
      // wait for the server to come back, then reload the page
      const t0 = Date.now();
      await new Promise((res) => setTimeout(res, 2500));
      while (Date.now() - t0 < 90000) {
        try { await api("/api/me"); location.reload(); return; } catch { await new Promise((res) => setTimeout(res, 1500)); }
      }
    } catch (e) { toast(e.message, "bad", 9000); }
    updating = false;
  }
  async function stopServer() {
    if (!await askConfirm({ title: "Stop the background server?", icon: "power", danger: true, ok: "Stop server",
      text: "MAA jobs, base auto-rotate and auto-farm stop until you open the app again." })) return;
    try { await api("/api/shutdown", {}); toast("Server stopped. You can close this window."); } catch (e) { toast(e.message, "bad"); }
  }
  // official wallpapers (Arknights fan kit): browse, download to this PC, use
  let kitOpen = $state(false);
  let kit = $state(null);
  let kitPage = $state(1);
  let kitErr = $state("");
  let busyId = $state(0);
  const KIT_SIZE = 12;
  async function loadKit(p = kitPage) {
    kitErr = "";
    try { kit = await api(`/api/wallpapers/fankit?page=${p}&size=${KIT_SIZE}`); kitPage = p; }
    catch (e) { kitErr = e.message; }
  }
  const have = (id) => app.myWalls.some((w) => w.id === id);
  async function getWall(r) {
    busyId = r.id;
    try {
      const res = await api("/api/wallpapers", { id: r.id, url: r.full, title: r.title, author: r.author });
      setMyWalls(res.wallpapers);
      setWallpaper(res.wallpaper.url);
      toast(`Downloaded "${r.title}"${res.wallpaper.tall ? " (it's a tall picture, so the sides get cropped)" : ""}.`, "good");
    } catch (e) { toast(e.message, "bad", 8000); }
    busyId = 0;
  }
  async function dropWall(w) {
    try { setMyWalls((await api(`/api/wallpapers/${w.id}`, undefined, "DELETE")).wallpapers); }
    catch (e) { toast(e.message, "bad"); }
  }

  // easter egg: 7 clicks
  const STARE_LINES = ["Dare to stare?", "…sure?", "It's looking back.", "Don't blink.", "Closer…", "Last chance.", "Don't."];
  let stares = $state(0);
  let shake = $state(false);
  let stareEl = $state();
  let from = $state({ dx: 0, dy: 0 });       // where the button was, relative to the screen centre
  function stare(e) {
    if (stares === 5) {
      // the last step: the button glides to the middle of the screen, so you're looking right there
      const r = (e?.currentTarget || stareEl).getBoundingClientRect();
      from = { dx: r.left + r.width / 2 - innerWidth / 2, dy: r.top + r.height / 2 - innerHeight / 2 };
    }
    stares++;
    shake = false; requestAnimationFrame(() => (shake = true));
    if (stares >= 7) { stares = 0; startStare(); }
  }
  function backOff() { stares = 0; }        // clicked away / Esc on the last step: start over
  // put an element straight on the page (cards use a blur effect, which would trap "fixed" inside them)
  function portal(node) { document.body.appendChild(node); return { destroy() { node.remove(); } }; }

  function showSetup() { savedPref.set("ak.setupHidden", false); location.hash = ""; location.reload(); }
</script>

<div class="settings">
  <section class="card">
    <div class="card-head"><h2>Appearance</h2></div>
    <div class="seg" role="radiogroup" aria-label="Theme">
      {#each [["system", "System"], ["dark", "Dark"], ["light", "Light"]] as [v, l]}
        <button role="radio" aria-checked={app.theme === v} class:on={app.theme === v} onclick={() => setTheme(v)}>
          <Icon name={v === "light" ? "sun" : v === "dark" ? "moon" : "settings"} size={14} /> {l}</button>
      {/each}
    </div>
    <label class="switch"><input type="checkbox" bind:checked={app.wallOn} onchange={saveLooks} /> Wallpaper (a random one each time you open the app)</label>
    {#if app.wallOn}
      <label class="field">Dim the wallpaper: {app.wallDim}%
        <input type="range" min="0" max="95" bind:value={app.wallDim} onchange={saveLooks} /></label>
      <div class="row">
        <button class="btn sm" onclick={() => pickWallpaper(true)}><Icon name="image" size={14} /> Next wallpaper</button>
        {#if app.wall}<img class="thumb" src={app.wall} alt="Current wallpaper" />{/if}
      </div>
    {/if}
    <div class="kit">
      <div class="row wrap">
        <span class="sub">Official wallpapers</span>
        <span class="muted small">{app.myWalls.length ? `${app.myWalls.length} on this PC, mixed in with the built-in ones` : "From the Arknights fan kit"}</span>
        <span class="grow"></span>
        <button class="btn sm" onclick={() => { kitOpen = !kitOpen; if (kitOpen && !kit) loadKit(1); }}>{kitOpen ? "Hide" : "Browse"}</button>
      </div>
      {#if app.myWalls.length}
        <div class="mine">
          {#each app.myWalls as w (w.id)}
            <figure class:on={app.wall === w.url}>
              <button class="pic" onclick={() => setWallpaper(w.url)} title="Use this one"><img src={w.url} alt={w.title} loading="lazy" /></button>
              <figcaption><span title={w.title}>{w.title}</span><button class="x" onclick={() => dropWall(w)} title="Remove from this PC" aria-label="Remove">×</button></figcaption>
            </figure>
          {/each}
        </div>
      {/if}
      {#if kitOpen}
        <p class="muted small">Official art from <a href="https://arknights.global/fankit" target="_blank" rel="noreferrer">arknights.global/fankit</a>.
          Downloads go straight from Yostar to this PC (data\wallpapers) and are never shared or uploaded - the fan kit's terms only allow personal use.</p>
        {#if kitErr}<p class="small bad">{kitErr}</p>{/if}
        {#if kit}
          <div class="grid">
            {#each kit.rows as r (r.id)}
              <div class="item">
                <img src={r.small} alt={r.title} loading="lazy" />
                <div class="cap"><b title={r.title}>{r.title}</b><span class="muted">{r.author}</span></div>
                <button class="btn sm" disabled={busyId === r.id} onclick={() => (have(r.id) ? setWallpaper(app.myWalls.find((w) => w.id === r.id).url) : getWall(r))}>
                  {busyId === r.id ? "Downloading…" : have(r.id) ? "Use" : "Download"}</button>
              </div>
            {/each}
          </div>
          <div class="row">
            <button class="btn sm" disabled={kitPage <= 1} onclick={() => loadKit(kitPage - 1)}>‹ Newer</button>
            <span class="muted small">Page {kitPage} of {Math.ceil(kit.count / KIT_SIZE)}</span>
            <button class="btn sm" disabled={kitPage >= Math.ceil(kit.count / KIT_SIZE)} onclick={() => loadKit(kitPage + 1)}>Older ›</button>
          </div>
        {/if}
      {/if}
    </div>
  </section>

  <section class="card">
    <div class="card-head"><h2>Updates</h2><span class="muted small">{app.version?.version ? `Installed v${app.version.version}` : ""}</span></div>
    {#if app.update?.available}
      <p class="note good">{app.update.switching ? app.update.message : `Version ${app.update.latest} is available.`}</p>
    {:else if app.update?.message}
      <p class="muted small">{app.update.message}</p>
    {/if}
    {#if app.me.local}
      <div class="chan">
        <span class="muted small">Channel</span>
        <div class="seg" role="radiogroup" aria-label="Update channel">
          {#each [["stable", "Stable"], ["testing", "Testing"]] as [v, l]}
            <button role="radio" aria-checked={chan === v} class:on={chan === v} disabled={switchingChan} onclick={() => setChannel(v)}>{l}</button>
          {/each}
        </div>
        <span class="muted small">{chan === "testing" ? "Newest features first, may have bugs" : "Tested releases"}</span>
      </div>
    {/if}
    <div class="row wrap">
      <button class="btn" onclick={openWhatsNew}><Icon name="info" size={14} /> What's new</button>
      <button class="btn" onclick={check} disabled={checking}><Icon name="refresh" size={14} /> {checking ? "Checking…" : "Check for updates"}</button>
      {#if app.update?.available && app.me.local}
        <button class="btn primary" onclick={update} disabled={updating}><Icon name="download" size={14} /> {updating ? "Updating…" : app.update.switching ? `Switch to ${chan === "testing" ? "Testing" : "Stable"} v${app.update.latest}` : `Update to v${app.update.latest}`}</button>
      {/if}
    </div>
    {#if app.maaUpdate?.current}
      <div class="row wrap">
        <span class="small"><b>MAA {app.maaUpdate.current}</b>
          <span class="muted">{app.maaUpdate.updating ? "updating…" : app.maaUpdate.available ? `version ${app.maaUpdate.latest} is available` : app.maaUpdate.latest ? "newest version" : ""}</span></span>
        {#if app.maaUpdate.available && app.me.local}
          <button class="btn sm" disabled={app.maaUpdate.updating} onclick={() => maaUpdate("install")}>{app.maaUpdate.updating ? "Updating…" : `Update MAA to ${app.maaUpdate.latest}`}</button>
        {/if}
      </div>
    {/if}
    {#if app.me.local}
      <label class="field">GitHub repository the updates come from (owner/name)
        <div class="row"><input class="grow" placeholder="e.g. yourname/arknights-auto-daily" bind:value={repo} /><button class="btn" onclick={saveRepo}>Save</button></div>
      </label>
      <p class="muted small">Updating keeps your settings, base plan, planner data and logs. The app looks for a new MAA version every 12 hours and asks before installing it.</p>
    {/if}
  </section>

  {#if app.me.local}
    <section class="card">
      <div class="card-head"><h2><Icon name="phone" size={15} /> Phone access</h2><span class="badge addon">ADD-ON</span></div>
      <p class="small">Open this on your phone or laptop, on the same Wi-Fi:</p>
      <ul class="urls">{#each app.info.lan_urls as u}<li><code>{u}</code></li>{:else}<li class="muted">No network found</li>{/each}</ul>
      {#if app.info.home_network_trusted}
        <p class="muted small">Devices on your home network get in <b>without a PIN</b>. A PIN is only needed from outside it (for example through a VPN).</p>
      {:else}
        <p class="muted small">{app.me.pin_set ? "A PIN is set. Saving a new one logs out every device." : "No PIN yet. Other devices can't log in until you set one."}</p>
      {/if}
      <form class="row" onsubmit={savePin}>
        <input class="grow" type="password" inputmode="numeric" pattern="[0-9]*" minlength="4" maxlength="12" placeholder="New PIN (4-12 digits)" bind:value={newPin} aria-label="New PIN" />
        <button class="btn" type="submit">Save PIN</button>
      </form>
      {#if pinMsg}<p class="small" class:good={pinMsg.ok} class:bad={!pinMsg.ok}>{pinMsg.text}</p>{/if}
    </section>

    <section class="card">
      <div class="card-head"><h2>Sleep after a wake-up</h2><span class="badge addon">ADD-ON</span></div>
      <label class="switch"><input type="checkbox" checked={!!app.settings.always_sleep_after_wake}
        onchange={(e) => saveSettings({ always_sleep_after_wake: e.currentTarget.checked })} /> Always go back to sleep</label>
      <p class="muted small">When the app woke the PC (for a base shift or auto-farm), it puts the PC back to sleep once its jobs are done,
        <b>even if someone used the mouse or keyboard</b>. Off: it only sleeps again if nobody touched the PC.
        A 60-second countdown with a Cancel button still comes first, and it never sleeps while a job is running.
        If the PC was already on, it's never put to sleep.</p>
    </section>

    <section class="card">
      <div class="card-head"><h2>Background server</h2></div>
      <p class="muted small">The app runs a small local server that drives MAA, keeps base auto-rotate going and serves the phone page.
        Closing the window leaves it running, so overnight shifts still happen.</p>
      <div class="row wrap">
        <button class="btn" onclick={showSetup}>Show setup check</button>
        <button class="btn danger" onclick={stopServer}><Icon name="power" size={14} /> Stop server</button>
      </div>
    </section>
  {/if}

  <section class="card about">
    <div class="card-head"><h2><Icon name="info" size={15} /> What's MAA and what's ours</h2></div>
    <p class="muted small"><span class="badge maa">MAA</span> features come from
      <a href="https://github.com/MaaAssistantArknights/MaaAssistantArknights" target="_blank" rel="noopener">MaaAssistantArknights</a>.
      <span class="badge addon">ADD-ON</span> features are written for this project.</p>
    <table class="plain">
      <tbody>
        {#each app.info.features as f}
          <tr><td>{f.name}{#if f.note}<br /><span class="muted small">{f.note}</span>{/if}</td>
            <td class="r"><span class="badge {f.source === 'MAA' ? 'maa' : 'addon'}">{f.source}</span></td></tr>
        {/each}
      </tbody>
    </table>
    <div class="egg">
      {#if app.cursed}
        <span class="muted small">You lost the staring contest.</span>
        <button class="btn sm stare-btn" onclick={liftCurse}>Look away (undo)</button>
      {:else}
        <button class="btn sm stare-btn" class:shake class:gone={stares === 6} bind:this={stareEl} onclick={stare}
                onanimationend={() => (shake = false)}>{STARE_LINES[stares]}</button>
        {#if stares === 6}
          <!-- the 7th click happens dead centre -->
          <div class="stare-focus" role="presentation" onclick={backOff} use:portal></div>
          <button class="btn stare-btn stare-center" style="--dx: {from.dx}px; --dy: {from.dy}px" onclick={stare} use:portal>{STARE_LINES[6]}</button>
        {/if}
      {/if}
    </div>
  </section>
</div>

<style>
  .egg { display: flex; justify-content: flex-end; align-items: center; gap: 10px; margin-top: 8px; }
  .stare-btn { color: #ff3b4e; border-color: color-mix(in srgb, #ff3b4e 45%, transparent);
    background: color-mix(in srgb, #ff3b4e 10%, transparent); font-size: 11.5px; min-height: 26px; padding: 2px 10px; }
  .stare-btn:hover { background: color-mix(in srgb, #ff3b4e 22%, transparent); }
  .stare-btn.shake { animation: shake .35s ease; }
  .stare-btn.gone { visibility: hidden; }
  .stare-focus { position: fixed; inset: 0; z-index: 900; background: rgba(0, 0, 0, .72); animation: focusin .6s ease both; }
  .stare-center { position: fixed; left: 50%; top: 50%; z-index: 901; font-size: 18px; min-height: 48px; padding: 8px 26px;
    color: #ff3b4e; background: #120305; border: 1px solid color-mix(in srgb, #ff3b4e 60%, transparent);
    transform: translate(-50%, -50%); animation: tocenter .7s cubic-bezier(.2, .8, .2, 1) both, throb 1.6s ease-in-out .8s infinite;
    box-shadow: 0 0 40px rgba(255, 30, 50, .25); }
  .stare-center:hover { background: #2a0509; }
  @keyframes tocenter { from { transform: translate(calc(-50% + var(--dx)), calc(-50% + var(--dy))) scale(.6); }
                        to { transform: translate(-50%, -50%) scale(1); } }
  @keyframes throb { 50% { box-shadow: 0 0 70px rgba(255, 30, 50, .45); } }
  @keyframes focusin { from { opacity: 0; } }
  @keyframes shake { 20% { transform: translateX(-3px); } 40% { transform: translateX(3px); } 60% { transform: translateX(-2px); } 80% { transform: translateX(2px); } }
  .chan { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .kit { display: flex; flex-direction: column; gap: 8px; padding-top: 10px; border-top: 1px solid var(--line); }
  .kit .sub { font-size: 10.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px; }
  .grid .item, .mine figure { margin: 0; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .grid img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 8px; background: var(--glass-2); }
  .grid .cap { display: flex; flex-direction: column; font-size: 12px; min-width: 0; }
  .grid .cap b, .grid .cap span, .mine figcaption span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .mine { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 8px; }
  .mine .pic { padding: 0; border: 2px solid transparent; border-radius: 8px; background: none; cursor: pointer; }
  .mine figure.on .pic { border-color: var(--accent); }
  .mine img { display: block; width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 6px; }
  .mine figcaption { display: flex; align-items: center; gap: 4px; font-size: 11.5px; }
  .mine figcaption span { flex: 1; }
  .mine .x { border: 0; background: none; color: var(--muted); cursor: pointer; font-size: 15px; line-height: 1; }
  .mine .x:hover { color: var(--bad); }
  .settings { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: var(--gap); align-items: start; }
  .about { grid-column: 1 / -1; }
  .seg { display: inline-flex; padding: 3px; border-radius: 11px; background: var(--glass-2); border: 1px solid var(--line); align-self: flex-start; }
  .seg button { display: inline-flex; align-items: center; gap: 6px; border: 0; background: transparent; color: var(--muted); font: inherit; font-weight: 600;
    padding: 5px 12px; border-radius: 8px; cursor: pointer; }
  .seg button.on { background: var(--accent); color: var(--accent-ink); }
  .thumb { height: 44px; border-radius: 8px; border: 1px solid var(--line); }
  .urls { margin: 0; padding-left: 18px; }
  .good { color: var(--good); } .bad { color: var(--bad); }
  .r { text-align: right; white-space: nowrap; }
</style>
