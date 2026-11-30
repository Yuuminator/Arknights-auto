<script>
  import { app, setTheme, pickWallpaper, saveLooks, checkUpdate, toast, savedPref } from "../lib/state.svelte.js";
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
  async function check() { checking = true; await checkUpdate(true); checking = false; }
  async function saveRepo() {
    try { await api("/api/update/repo", { repo: repo.trim() }); toast("Saved.", "good"); await check(); }
    catch (e) { toast(e.message, "bad"); }
  }
  async function update() {
    if (!confirm("Download and install the new version now?\n\nYour settings, base plan and data are kept. The app restarts itself.")) return;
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
    if (!confirm("Stop the background server?\n\nMAA jobs and base auto-rotate stop until you open the app again.")) return;
    try { await api("/api/shutdown", {}); toast("Server stopped. You can close this window."); } catch (e) { toast(e.message, "bad"); }
  }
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
  </section>

  <section class="card">
    <div class="card-head"><h2>Updates</h2><span class="muted small">{app.version?.version ? `Installed v${app.version.version}` : ""}</span></div>
    {#if app.update?.available}
      <p class="note good">Version <b>{app.update.latest}</b> is available.</p>
    {:else if app.update?.message}
      <p class="muted small">{app.update.message}</p>
    {/if}
    <div class="row wrap">
      <button class="btn" onclick={check} disabled={checking}><Icon name="refresh" size={14} /> {checking ? "Checking…" : "Check for updates"}</button>
      {#if app.update?.available && app.me.local}
        <button class="btn primary" onclick={update} disabled={updating}><Icon name="download" size={14} /> {updating ? "Updating…" : `Update to v${app.update.latest}`}</button>
      {/if}
    </div>
    {#if app.me.local}
      <label class="field">GitHub repository the updates come from (owner/name)
        <div class="row"><input class="grow" placeholder="e.g. yourname/arknights-auto-daily" bind:value={repo} /><button class="btn" onclick={saveRepo}>Save</button></div>
      </label>
      <p class="muted small">Updating keeps your settings, base plan, planner data and logs. MAA updates its own stage data before every job.</p>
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
  </section>
</div>

<style>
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
