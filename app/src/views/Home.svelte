<script>
  import { onMount } from "svelte";
  import { app, startJob, saveSettings, savedPref, toast, call } from "../lib/state.svelte.js";
  import { api, hhmm, hhmmss, ago, dayTime } from "../lib/api.js";
  import Icon from "../lib/Icon.svelte";

  // ---------------------------------------------------------------- farm form
  let stage = $state("");
  let untilOut = $state(true);
  let times = $state(6);
  const saved = savedPref.get("ak.farmExtras", {});
  let extras = $state({ annihilation: false, mall: false, award: false, ...Object.fromEntries((saved.extras || []).map((e) => [e, true])) });
  let anniTimes = $state(saved.anni_times || 1);

  $effect(() => {
    savedPref.set("ak.farmExtras", { extras: Object.keys(extras).filter((k) => extras[k]), anni_times: anniTimes });
  });

  const evStages = $derived(app.events.flatMap((e) => e.stages.map((s) => ({ ...s, event: e.event }))));
  const evName = $derived(app.events[0] ? `${app.events[0].event} · until ${new Date(app.events[0].ends).toLocaleDateString([], { month: "short", day: "numeric" })}` : "");

  function farmBody(code) {
    return { kind: "farm", stage: code, times: untilOut ? null : Math.max(1, +times || 1),
             extras: Object.keys(extras).filter((k) => extras[k]), anni_times: Math.max(1, Math.min(10, +anniTimes || 1)) };
  }
  function farm(e) {
    e?.preventDefault();
    const code = stage.trim().toUpperCase();
    if (!code) { toast("Pick a stage first (or use Last stage).", "bad"); return; }
    startJob(farmBody(code));
  }

  // ---------------------------------------------------------------- sanity check
  const costs = $state({});
  let nowTick = $state(Date.now());
  onMount(() => { const t = setInterval(() => (nowTick = Date.now()), 60000); return () => clearInterval(t); });
  async function costOf(code) {
    if (!code || code in costs) return;
    costs[code] = undefined;
    try { costs[code] = (await api(`/api/stage-cost?code=${encodeURIComponent(code)}`)).ap; } catch { costs[code] = null; }
  }
  $effect(() => { costOf(stage.trim().toUpperCase()); });

  const sanityNow = $derived.by(() => {
    const s = app.sanity; nowTick;
    if (!s?.known) return null;
    const gained = Math.floor((Date.now() / 1000 - s.read_at) / s.regen_secs);
    return s.read >= s.max ? s.read : Math.min(s.max, s.read + Math.max(0, gained));
  });
  const fullAt = $derived(app.sanity?.known && sanityNow < app.sanity.max
    ? new Date((app.sanity.read_at + (app.sanity.max - app.sanity.read) * app.sanity.regen_secs) * 1000) : null);

  const POTION = 80;
  const need = $derived.by(() => {
    if (sanityNow == null) return null;
    const code = stage.trim().toUpperCase();
    const cost = costs[code];
    const n = untilOut ? 1 : Math.max(1, +times || 1);
    const anni = extras.annihilation ? 25 * Math.max(1, Math.min(10, +anniTimes || 1)) : 0;
    const farmNeed = cost ? cost * n : 0;
    const total = anni + farmNeed;
    if (!total || total <= sanityNow) return null;
    const parts = [];
    if (anni) parts.push(`Annihilation ${anni}`);
    if (farmNeed) parts.push(untilOut ? `at least 1 run of ${code} (${cost})` : `${n}× ${code} ${farmNeed}`);
    const short = total - sanityNow;
    const potions = Math.max(1, Math.ceil(short / POTION));
    const covered = app.settings.use_potions && app.settings.potion_max * POTION >= short;
    return { total, parts, short, potions, covered };
  });

  // ---------------------------------------------------------------- command
  let cmd = $state("");
  let reply = $state(null);
  let showEx = $state(false);
  async function runCmd(e) {
    e.preventDefault();
    const text = cmd.trim();
    if (!text) return;
    try {
      const r = await call(() => api("/api/command", { text, source: "typed" }));
      if (!r) return;
      reply = { text: r.reply, ok: r.ok };
      if (r.ok) cmd = "";
    } catch (err) { reply = { text: err.message, ok: false }; }
  }
  const EX = [
    ["Farm", [["farm 1-7", "until sanity runs out"], ["farm CE-6 three times", "a set number of runs"], ["farm the event stage", "current event"], ["farm last stage", "whatever is selected in game"]]],
    ["Routines", [["do my dailies", "farm, store, rewards, close"], ["collect rewards", "store, friends, missions, mail"], ["do annihilation 2 times", "current Annihilation"], ["open the game", ""], ["close the game", ""]]],
    ["Chains", [["farm 1-7 three times, then collect rewards and close the game", ""]]],
    ["Base & planner", [["next shift", "base rotation"], ["farm my plan", "last plan from the Planner"], ["scan my depot", "MAA reads depot & operators"]]],
    ["Control", [["what are you doing", "current job"], ["stop", "stops MAA, clears the queue"]]],
  ];

  // ---------------------------------------------------------------- setup check
  let checks = $state(null);
  let setupMsg = $state("");
  let setupHidden = $state(savedPref.get("ak.setupHidden", false));
  async function runChecks() {
    try { checks = await api("/api/setup-check"); } catch { checks = null; }
  }
  async function fix(kind) {
    try {
      if (kind === "resolution") setupMsg = (await api("/api/setup/fix-resolution", {})).message;
      else { await startJob({ kind: "startup" }); setupMsg = "Opening the game - check again when it's up."; }
    } catch (e) { setupMsg = e.message; }
  }
  onMount(runChecks);

  // ---------------------------------------------------------------- log
  let logEl = $state();
  let follow = $state(true);
  let logOpen = $state(savedPref.get("ak.logOpen", true));
  $effect(() => { app.log.length; if (follow && logEl) queueMicrotask(() => (logEl.scrollTop = logEl.scrollHeight)); });
  $effect(() => { savedPref.set("ak.logOpen", logOpen); });

  const QUICK = [
    { kind: "daily", title: "Daily", sub: "Farm 1-7, store, rewards, close" },
    { kind: "rewards", title: "Rewards", sub: "Store, friends, missions, mail" },
    { kind: "startup", title: "Open game", sub: "Starts the emulator if needed" },
    { kind: "close", title: "Close game", sub: "" },
  ];
</script>

<div class="home">
  {#if checks && (!checks.ok) && !setupHidden}
    <section class="card setup">
      <div class="card-head">
        <h2><Icon name="alert" size={16} /> Setup check</h2>
        <div class="row">
          <button class="btn sm" onclick={runChecks}>Check again</button>
          <button class="btn sm ghost" onclick={() => { setupHidden = true; savedPref.set("ak.setupHidden", true); }}>Hide</button>
        </div>
      </div>
      <ul class="checks">
        {#each checks.checks as c}
          <li class={c.ok === true ? "ok" : c.ok === false ? "bad" : "opt"}>
            <span class="ic">{c.ok === true ? "✓" : c.ok === false ? "!" : "–"}</span>
            <span class="grow">{c.label}{#if c.detail}<small>{c.detail}</small>{/if}</span>
            {#if c.fix === "resolution" && app.me.local}<button class="btn sm" onclick={() => fix("resolution")}>Fix</button>{/if}
            {#if c.fix === "startup"}<button class="btn sm" onclick={() => fix("startup")}>Open game</button>{/if}
          </li>
        {/each}
      </ul>
      {#if setupMsg}<p class="small">{setupMsg}</p>{/if}
    </section>
  {/if}

  <!-- ============================== FARM -->
  <section class="card farm">
    <div class="card-head">
      <h2>Farm</h2>
      <span class="badge maa">MAA</span>
    </div>
    <div class="sanity">
      {#if sanityNow != null}
        <div class="bar"><i style="width: {Math.min(100, (sanityNow / app.sanity.max) * 100)}%"></i></div>
        <span><Icon name="bolt" size={13} /> <b>≈ {sanityNow}</b> / {app.sanity.max}</span>
        <span class="muted small">read {ago(app.sanity.read_at)}{fullAt ? ` · full ${dayTime(fullAt)}` : " · full"}</span>
      {:else}
        <span class="muted small">Sanity: not read yet. MAA reads it the next time it farms.</span>
      {/if}
    </div>

    <form onsubmit={farm} class="farm-form">
      <div class="stage-row">
        <input class="stage" placeholder="Stage, e.g. 1-7" bind:value={stage} autocomplete="off" spellcheck="false" aria-label="Stage" />
        <span class="muted small cost">{costs[stage.trim().toUpperCase()] ? `${costs[stage.trim().toUpperCase()]} sanity / run` : ""}</span>
      </div>
      <div class="chips">
        {#each app.info.presets as p}
          <button type="button" class="chip" class:sel={stage.toUpperCase() === p.code} onclick={() => (stage = p.code)}><b>{p.code}</b><small>{p.note}</small></button>
        {/each}
      </div>
      {#if evStages.length}
        <div class="sub-row"><span class="sub">Event</span><span class="muted small">{evName}</span></div>
        <div class="chips">
          {#each evStages as s}
            <button type="button" class="chip event" class:sel={stage.toUpperCase() === s.code} onclick={() => (stage = s.code)}><b>{s.code}</b><small>{s.note}</small></button>
          {/each}
        </div>
      {/if}

      <div class="opts">
        <label class="switch"><input type="checkbox" bind:checked={untilOut} /> Until sanity runs out</label>
        {#if !untilOut}<label class="row small">Runs <input type="number" min="1" max="999" bind:value={times} /></label>{/if}
        <span class="grow"></span>
        <label class="switch"><input type="checkbox" checked={app.settings.use_potions} onchange={(e) => saveSettings({ use_potions: e.currentTarget.checked })} /> Sanity Potions</label>
        <label class="row small" class:off={!app.settings.use_potions}>up to <input type="number" min="1" max="99" value={app.settings.potion_max} disabled={!app.settings.use_potions}
          onchange={(e) => saveSettings({ potion_max: parseInt(e.currentTarget.value, 10) || 1 })} /></label>
      </div>

      <div class="also">
        <span class="sub">Also do</span>
        <label class="toggle" title="Runs the current Annihilation first (needs a 400-kill clear once for auto-deploy). 25 sanity a run.">
          <input type="checkbox" bind:checked={extras.annihilation} /> Annihilation
          <input type="number" class="mini" min="1" max="10" bind:value={anniTimes} aria-label="Annihilation runs" />×</label>
        <label class="toggle" title="After farming: visit friends for credits, then shop"><input type="checkbox" bind:checked={extras.mall} /> Credit store</label>
        <label class="toggle" title="At the end: daily + weekly mission rewards and mail"><input type="checkbox" bind:checked={extras.award} /> Daily & weekly rewards</label>
      </div>

      {#if need}
        <div class="note {need.covered ? 'good' : 'warn'}">
          This needs <b>{need.total}</b> sanity ({need.parts.join(" + ")}) but you have about <b>{sanityNow}</b>.
          {#if need.covered}
            Sanity Potions are on (up to {app.settings.potion_max}), that should cover it.
          {:else}
            Short by {need.short}. A potion usually restores 80–120, so about <b>{need.potions}</b> should do it.
            <button type="button" class="btn sm" onclick={() => saveSettings({ use_potions: true, potion_max: Math.max(need.potions, app.settings.use_potions ? app.settings.potion_max : 0) })}>
              Use up to {need.potions} potion{need.potions > 1 ? "s" : ""}</button>
          {/if}
        </div>
      {/if}

      <div class="row">
        <button class="btn primary grow" type="submit"><Icon name="play" size={14} /> Farm</button>
        <button class="btn" type="button" onclick={() => startJob(farmBody(""))} title="Farm whatever stage is selected in the game">Last stage</button>
      </div>
      <p class="muted small">Originite Prime is never used · 6× multi-runs when possible</p>
    </form>
  </section>

  <!-- ============================== NOW + QUICK -->
  <div class="col">
    <section class="card">
      <div class="card-head"><h2>Now</h2><span class="badge addon">ADD-ON</span></div>
      {#if app.jobs.current}
        {@const j = app.jobs.current}
        <div>
          <p class="big">{j.label}</p>
          <p class="step">{j.step || j.state}</p>
        </div>
        <div class="stats">
          <div><dt>Runs</dt><dd>{j.runs}</dd></div>
          <div><dt>Sanity</dt><dd>{j.sanity || "–"}</dd></div>
          <div><dt>Started</dt><dd>{j.started ? hhmm(j.started) : "–"}</dd></div>
        </div>
        {#if app.jobs.queue.length}<p class="muted small">Next: {app.jobs.queue.map((q) => q.label).join(", ")}</p>{/if}
      {:else}
        <p class="big idle">Idle</p>
        <p class="muted small">Pick something to do. Jobs run one at a time.</p>
      {/if}
    </section>

    <section class="card">
      <div class="card-head"><h2>Quick</h2><span class="badge maa">MAA</span></div>
      <div class="quick">
        {#each QUICK as q}
          <button class="btn tile" onclick={() => startJob({ kind: q.kind })}><b>{q.title}</b>{#if q.sub}<small>{q.sub}</small>{/if}</button>
        {/each}
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Recent</h2></div>
      <ul class="hist">
        {#each app.jobs.history.slice(0, 6) as j}
          <li>
            <span class="grow">{j.label}{j.runs ? ` · ${j.runs} runs` : ""}
              {#if j.message && j.message !== "Finished"}<small class="muted">{j.message}</small>{/if}</span>
            <span class="state {j.state}">{j.state}<small class="muted">{j.ended ? hhmm(j.ended) : ""}</small></span>
          </li>
        {:else}
          <li class="muted">No jobs yet.</li>
        {/each}
      </ul>
    </section>
  </div>

  <!-- ============================== COMMAND -->
  <section class="card cmd">
    <div class="card-head"><h2>Command</h2><span class="badge addon">ADD-ON</span></div>
    <form class="row" onsubmit={runCmd}>
      <input class="grow" placeholder="farm 1-7 x3 · do my dailies · stop" bind:value={cmd} autocomplete="off" aria-label="Command" />
      <button class="btn primary" type="submit">Go</button>
    </form>
    {#if reply}<p class="reply" class:good={reply.ok} class:bad={!reply.ok}>{reply.text}</p>{/if}
    <button class="btn ghost sm exbtn" onclick={() => (showEx = !showEx)}>
      <Icon name="chevron" size={14} /> {showEx ? "Hide examples" : "What can I type?"}</button>
    {#if showEx}
      <div class="ex">
        {#each EX as [group, items]}
          <p class="sub">{group}</p>
          {#each items as [text, hint]}
            <div class="exrow"><button type="button" onclick={() => { cmd = text; reply = { text: "Press Go to run it.", ok: true }; }}>{text}</button>
              {#if hint}<span class="muted small">{hint}</span>{/if}</div>
          {/each}
        {/each}
      </div>
    {/if}
  </section>

  <!-- ============================== LOG -->
  <section class="card log-card">
    <div class="card-head">
      <button class="btn ghost sm" onclick={() => (logOpen = !logOpen)}><Icon name="log" size={14} /> Live log</button>
      {#if logOpen}<label class="toggle small"><input type="checkbox" bind:checked={follow} /> Follow</label>{/if}
    </div>
    {#if logOpen}
      <ol class="log" bind:this={logEl}>
        {#each app.log as ev, i (i)}
          <li><time>{hhmmss(ev.t)}</time><span class="src {ev.source}">{ev.source}</span><span class={ev.level}>{ev.text}</span></li>
        {/each}
      </ol>
    {/if}
  </section>
</div>

<style>
  .home { display: grid; gap: var(--gap); grid-template-columns: minmax(340px, 1.25fr) minmax(260px, 1fr) minmax(260px, 1fr); align-items: start; }
  .setup, .log-card { grid-column: 1 / -1; }
  .col { display: flex; flex-direction: column; gap: var(--gap); min-width: 0; }
  @media (max-width: 1180px) { .home { grid-template-columns: minmax(320px, 1.2fr) 1fr; } .cmd { grid-column: 1 / -1; } }
  @media (max-width: 760px) { .home { grid-template-columns: 1fr; } }

  .sanity { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .sanity span { display: inline-flex; align-items: center; gap: 4px; }
  .sanity b { color: var(--accent); font-variant-numeric: tabular-nums; }
  .bar { flex: 1 1 100%; height: 6px; border-radius: 6px; background: var(--glass-2); overflow: hidden; }
  .bar i { display: block; height: 100%; background: linear-gradient(90deg, var(--accent), color-mix(in srgb, var(--accent) 60%, #fff)); }

  .farm-form { display: flex; flex-direction: column; gap: 10px; }
  .stage-row { display: flex; align-items: center; gap: 10px; }
  .stage { font-size: 20px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; min-height: 44px; width: 180px; }
  .cost { margin-left: auto; }
  .sub-row { display: flex; align-items: baseline; gap: 8px; }
  .opts { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 8px 10px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); }
  .opts .off { opacity: .45; }
  .opts input[type=number] { width: 60px; min-height: 28px; padding: 2px 6px; }
  .also { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; }
  .also .mini { width: 46px; min-height: 26px; padding: 1px 5px; }

  .big { font-size: 17px; font-weight: 700; }
  .big.idle { color: var(--muted); }
  .step { color: var(--accent); font-weight: 600; font-size: 13px; }
  .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin: 0; }
  .stats div { background: var(--glass-2); border-radius: 9px; padding: 6px 9px; }
  .stats dt { font-size: 10.5px; color: var(--muted); }
  .stats dd { margin: 0; font-size: 16px; font-weight: 700; font-variant-numeric: tabular-nums; }

  .quick { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .tile { flex-direction: column; align-items: flex-start; text-align: left; gap: 1px; padding: 9px 11px; white-space: normal; }
  .tile small { color: var(--muted); font-weight: 400; font-size: 11px; }

  .hist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
  .hist li { display: flex; gap: 8px; padding: 6px 9px; background: var(--glass-2); border-radius: 9px; font-size: 12.5px; }
  .hist small { display: block; font-size: 11px; }
  .state { font-size: 11.5px; font-weight: 700; text-align: right; }
  .state.done { color: var(--good); } .state.failed { color: var(--bad); }
  .state.stopped { color: var(--muted); } .state.running, .state.queued { color: var(--accent); }

  .reply { font-size: 13px; }
  .reply.good { color: var(--good); } .reply.bad { color: var(--bad); }
  .exbtn { align-self: flex-start; }
  .ex { display: flex; flex-direction: column; gap: 3px; max-height: 360px; overflow: auto; }
  .ex .sub { margin-top: 6px; }
  .exrow { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
  .exrow button { font: 12px var(--mono); color: var(--text); background: var(--glass-2); border: 1px solid var(--line); border-radius: 7px; padding: 3px 7px; cursor: pointer; text-align: left; }
  .exrow button:hover { border-color: var(--addon); }

  .log { list-style: none; margin: 0; padding: 8px 10px; border-radius: 10px; background: var(--field); border: 1px solid var(--line);
    height: 210px; overflow: auto; font: 12px/1.5 var(--mono); }
  .log li { display: flex; gap: 8px; white-space: pre-wrap; word-break: break-word; }
  .log time { color: var(--muted); flex: none; }
  .log .src { flex: none; font-size: 9.5px; font-weight: 750; padding: 0 5px; border-radius: 4px; align-self: flex-start; margin-top: 2px; }
  .log .src.MAA { color: var(--maa); background: color-mix(in srgb, var(--maa) 14%, transparent); }
  .log .src:not(.MAA) { color: var(--addon); background: color-mix(in srgb, var(--addon) 14%, transparent); }
  .log .WARN { color: var(--warn); } .log .ERROR { color: var(--bad); }

  .setup { border-color: color-mix(in srgb, var(--warn) 45%, var(--line)); }
  .checks { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); }
  .checks li { display: flex; gap: 9px; align-items: flex-start; padding: 7px 9px; background: var(--glass-2); border-radius: 9px; font-size: 12.5px; }
  .checks small { display: block; color: var(--muted); }
  .ic { flex: none; width: 18px; height: 18px; border-radius: 50%; display: grid; place-items: center; font-size: 11px; font-weight: 800; color: #111; }
  .ok .ic { background: var(--good); } .bad .ic { background: var(--bad); } .opt .ic { background: var(--muted); }
</style>
