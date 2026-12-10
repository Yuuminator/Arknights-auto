<script>
  import { onMount } from "svelte";
  import { app, startJob, saveSettings, savedPref, toast, call } from "../lib/state.svelte.js";
  import { api, hhmm, hhmmss, ago, dayTime } from "../lib/api.js";
  import Icon from "../lib/Icon.svelte";
  import { friendly } from "../lib/errors.js";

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
  const ticked = $derived(Object.keys(extras).filter((k) => extras[k]));
  // no stage but boxes ticked: the button just does those (e.g. only Annihilation)
  const noFarm = $derived(!stage.trim() && ticked.length > 0);
  const goLabel = $derived.by(() => {
    if (!noFarm) return "Farm";
    const n = Math.max(1, Math.min(10, +anniTimes || 1));
    const parts = [];
    if (extras.annihilation) parts.push(`Annihilation ×${n}`);
    if (extras.mall) parts.push("credit store");
    if (extras.award) parts.push("rewards");
    const s = parts.join(" + ");
    return s[0].toUpperCase() + s.slice(1);
  });
  // Annihilation tile: every run still left this week, in one go
  function anniAll() {
    const left = anni?.left || 0;
    if (left) startJob({ kind: "farm", stage: "", times: null, extras: ["annihilation"], anni_times: left, no_farm: true });
  }
  function farm(e) {
    e?.preventDefault();
    const code = stage.trim().toUpperCase();
    if (noFarm) { startJob({ ...farmBody(""), no_farm: true }); return; }
    if (!code) { toast("Pick a stage, or tick Annihilation to run just that.", "bad"); return; }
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
  // meter severity: near the cap, regen is about to be wasted
  const sanityLevel = $derived(sanityNow == null ? "ok"
    : sanityNow >= app.sanity.max ? "full" : sanityNow >= app.sanity.max * 0.85 ? "high" : "ok");
  const fullAt = $derived(app.sanity?.known && sanityNow < app.sanity.max
    ? new Date((app.sanity.read_at + (app.sanity.max - app.sanity.read) * app.sanity.regen_secs) * 1000) : null);

  // ---------------------------------------------------------------- today / this week
  const daily = $derived(app.progress?.daily);
  const anni = $derived(app.progress?.annihilation);
  function untilText(t) {
    const m = Math.max(0, Math.round((t * 1000 - nowTick) / 60000));
    const d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60);
    return d ? `${d}d ${h}h` : h ? `${h}h ${m % 60}m` : `${m}m`;
  }
  // base rotation, for the Today strip
  let base = $state(null);
  async function loadBase() {
    try { base = (await api("/api/base/plan")).plan; } catch { base = null; }
  }
  $effect(() => { app.tick.base; loadBase(); });
  const baseNow = $derived.by(() => {
    const p = base;
    if (!p || !p.shifts?.length) return null;
    const st = p.state || {};
    const cur = st.current == null ? null : p.shifts[st.current];
    const nextIdx = st.current == null ? 0 : (st.current + 1) % p.shifts.length;
    const last = Math.max(st.last_switch || 0, st.last_attempt || 0);
    const len = st.current == null ? 0 : (p.shift_hours?.[st.current] ?? p.interval_hours);
    const due = last ? Math.max(last + len * 3600, nowTick / 1000) : nowTick / 1000;
    return { cur, next: p.shifts[nextIdx], due, auto: !!p.auto };
  });

  // auto-farm: once a day at a set time
  let af = $state(null);
  let afMsg = $state("");
  async function loadAf() { try { af = await api("/api/autofarm"); } catch { af = null; } }
  $effect(() => { app.tick.autofarm; loadAf(); });
  async function saveAf(changes) {
    afMsg = "";
    try { af = await api("/api/autofarm", changes); return true; }
    catch (e) { afMsg = e.message || String(e); loadAf(); return false; }
  }
  const afNext = $derived(af?.enabled && af.next_run
    ? (af.next_run * 1000 <= nowTick + 60000 ? "due now" : dayTime(new Date(af.next_run * 1000))) : "");

  const anniTooMany = $derived(extras.annihilation && anni && (+anniTimes || 1) > anni.left);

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
    { kind: "close", title: "Close game", sub: "Closes Arknights in the emulator" },
  ];
</script>

{#snippet anniBar(a)}
  <div class="anni" title="Annihilation gives up to {a.orundum_cap} Orundum a week (about {a.max} full 400-kill runs). Counts runs done through this app.">
    <div class="anni-head">
      <span>Annihilation this week</span>
      <b>{a.runs} / {a.max} runs</b>
      <span class="muted small">{a.left ? `${a.left} left` : ""}{a.left ? " · " : ""}{a.orundum}/{a.orundum_cap} Orundum · resets in {untilText(a.resets_at)}</span>
      {#if !a.left}<span class="flag good"><Icon name="check" size={12} /> All done this week</span>{/if}
    </div>
    <div class="anni-bar" class:full={!a.left} role="meter" aria-label="Annihilation runs this week" aria-valuemin="0"
         aria-valuemax={a.max} aria-valuenow={a.runs} aria-valuetext="{a.runs} of {a.max} runs, {a.orundum} of {a.orundum_cap} Orundum">
      {#each Array(a.max) as _, i}<i class:on={i < a.runs}></i>{/each}
    </div>
  </div>
{/snippet}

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

  <!-- ============================== TODAY: the summary first -->
  <section class="card today-strip" aria-label="Today">
    <div class="cell" title="Counts what ran through this app: the Daily button, or MAA claiming the daily rewards. Resets 04:00 server time.">
      <span class="label">Daily</span>
      {#if daily}
        <span class="value">{#if daily.done}<span class="status-chip good"><Icon name="check" size={12} /> Done</span>{:else}<span class="status-chip warn"><Icon name="alert" size={12} /> Not done</span>{/if}</span>
        <span class="muted small">{daily.done ? (daily.daily_at ? `Daily ran ${hhmm(daily.daily_at)}` : `Rewards claimed ${hhmm(daily.rewards_at)}`) : `Resets in ${untilText(daily.resets_at)}`}</span>
        {#if af?.enabled && af.award && afNext}<span class="muted small">Auto-farm {afNext === "due now" ? "is due now" : afNext}</span>{/if}
      {:else}<span class="muted small">…</span>{/if}
    </div>

    <div class="cell" title="Your sanity: the last number MAA read in the game, plus 1 every 6 minutes">
      <span class="label">Sanity</span>
      {#if sanityNow != null}
        <span class="value"><b>≈ {sanityNow}</b><span class="of">/ {app.sanity.max}</span>
          {#if sanityLevel !== "ok"}<span class="flag warn"><Icon name="alert" size={12} /> {sanityLevel === "full" ? "Full, regen wasted" : "Almost full"}</span>{/if}</span>
        <div class="meter {sanityLevel}" role="meter" aria-label="Sanity" aria-valuemin="0" aria-valuemax={app.sanity.max}
             aria-valuenow={sanityNow} aria-valuetext="about {sanityNow} of {app.sanity.max}">
          <i style="width: {Math.min(100, (sanityNow / app.sanity.max) * 100)}%"></i></div>
        <span class="muted small">{fullAt ? `Full ${dayTime(fullAt)}` : "Full"} · read {ago(app.sanity.read_at)}</span>
      {:else}<span class="muted small">Not read yet. MAA reads it the next time it farms.</span>{/if}
    </div>

    <div class="cell" title="Annihilation gives up to {anni?.orundum_cap ?? 1800} Orundum a week (about {anni?.max ?? 5} full 400-kill runs). Counts runs done through this app.">
      <span class="label">Annihilation this week</span>
      {#if anni}
        <span class="value"><b>{anni.runs}</b><span class="of">/ {anni.max} runs</span>
          {#if !anni.left}<span class="flag good"><Icon name="check" size={12} /> All done</span>
          {:else}<button class="btn sm anni-all" onclick={anniAll}
                  title="Runs the {anni.left} Annihilation run{anni.left === 1 ? '' : 's'} left this week ({25 * anni.left} sanity{anni.left > 1 ? ', 25 each' : ''}). It stops early if sanity runs out.">
            <Icon name="play" size={12} /> Do {anni.left === 1 ? "the last one" : `all ${anni.left}`}</button>{/if}</span>
        <div class="anni-bar" class:full={!anni.left} role="meter" aria-label="Annihilation runs this week" aria-valuemin="0"
             aria-valuemax={anni.max} aria-valuenow={anni.runs} aria-valuetext="{anni.runs} of {anni.max} runs, {anni.orundum} of {anni.orundum_cap} Orundum">
          {#each Array(anni.max) as _, i}<i class:on={i < anni.runs}></i>{/each}
        </div>
        <span class="muted small">{anni.orundum} / {anni.orundum_cap} Orundum · resets in {untilText(anni.resets_at)}</span>
      {:else}<span class="muted small">…</span>{/if}
    </div>

    <div class="cell">
      <span class="label">Base</span>
      {#if baseNow}
        <span class="value"><b>{baseNow.cur != null ? `Shift ${baseNow.cur}` : "No shift yet"}</b>
          {#if !baseNow.auto}<span class="status-chip">Auto-rotate off</span>{/if}</span>
        <span class="muted small">{baseNow.auto ? `Shift ${baseNow.next} ${baseNow.due * 1000 <= nowTick + 60000 ? "is due now" : `at ${dayTime(new Date(baseNow.due * 1000))}`}` : "Turn it on in the Base tab"}</span>
      {:else}<span class="muted small">No base plan yet</span>{/if}
    </div>
  </section>

  <!-- ============================== FARM -->
  <section class="card farm">
    <div class="card-head">
      <h2>Farm</h2>
      <span class="badge maa">MAA</span>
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
        {#if app.settings.use_potions}
          <label class="row small">up to <input type="number" min="1" max="99" value={app.settings.potion_max}
            onchange={(e) => saveSettings({ potion_max: parseInt(e.currentTarget.value, 10) || 1 })} /></label>
        {/if}
      </div>

      <div class="also">
        <span class="sub">Also do</span>
        <label class="toggle" title="Runs the current Annihilation first (needs a 400-kill clear once for auto-deploy). 25 sanity a run.">
          <input type="checkbox" bind:checked={extras.annihilation} /> Annihilation
          <input type="number" class="mini" min="1" max="10" bind:value={anniTimes} aria-label="Annihilation runs" />×</label>
        <label class="toggle" title="After farming: visit friends for credits, then shop"><input type="checkbox" bind:checked={extras.mall} /> Credit store</label>
        <label class="toggle" title="At the end: daily + weekly mission rewards and mail"><input type="checkbox" bind:checked={extras.award} /> Daily & weekly rewards</label>
      </div>
      {#if anni}
        {#if anniTooMany}
          <p class="note warn small">Only <b>{anni.left}</b> Annihilation run{anni.left === 1 ? "" : "s"} still give Orundum this week{anni.left ? "" : " - more runs only give the small drops"}.</p>
        {/if}
      {/if}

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
        <button class="btn primary grow" type="submit" title={noFarm ? "No stage picked: only does the ticked boxes" : ""}><Icon name="play" size={14} /> {goLabel}</button>
        <button class="btn" type="button" onclick={() => startJob(farmBody(""))} title="Farm whatever stage is selected in the game">Last stage</button>
      </div>
      <p class="muted small">{noFarm ? "No stage picked, so it only does what's ticked above · " : ""}Originite Prime is never used · 6× multi-runs when possible</p>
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
        {#if anni && /Annihilation/.test(j.label)}{@render anniBar(anni)}{/if}
        {#if app.jobs.queue.length}<p class="muted small">Next: {app.jobs.queue.map((q) => q.label).join(", ")}</p>{/if}
      {:else}
        <p class="big idle">Idle</p>
        <p class="muted small">Nothing running. Jobs run one at a time, in the order you start them.</p>
      {/if}
    </section>

    <section class="card autofarm">
      <div class="card-head"><h2>Auto-farm</h2><span class="badge addon">ADD-ON</span></div>
      {#if af}
        <div class="af-row">
          <label class="switch"><input type="checkbox" checked={af.enabled}
            onchange={async (e) => { const el = e.currentTarget;
              if (!(await saveAf({ enabled: el.checked, stage: af.stage || stage.trim().toUpperCase() }))) el.checked = af.enabled; }} />
            Every day at</label>
          <input type="time" class="af-time" value={af.time} aria-label="Time of day"
                 onchange={(e) => e.currentTarget.value && saveAf({ time: e.currentTarget.value })} />
        </div>
        <div class="af-row">
          <label class="row small">Stage
            <input class="af-stage" value={af.stage} placeholder="1-7" spellcheck="false" autocomplete="off" aria-label="Auto-farm stage"
                   onchange={(e) => saveAf({ stage: e.currentTarget.value })} /></label>
          {#if stage.trim() && stage.trim().toUpperCase() !== af.stage}
            <button class="btn sm" onclick={() => saveAf({ stage: stage.trim().toUpperCase() })}>Use {stage.trim().toUpperCase()}</button>
          {/if}
        </div>
        <div class="also">
          <label class="toggle" title="Before the stage: the Annihilation runs still missing this week (up to 5 for the 1800 Orundum, 25 sanity each). Uses the game's auto-deploy, so clear the current map with 400 kills by hand once."><input type="checkbox" checked={af.anni} onchange={(e) => saveAf({ anni: e.currentTarget.checked })} /> Annihilation</label>
          <label class="toggle" title="After farming: visit friends for credits, then shop"><input type="checkbox" checked={af.mall} onchange={(e) => saveAf({ mall: e.currentTarget.checked })} /> Credit store</label>
          <label class="toggle" title="At the end: daily + weekly mission rewards and mail"><input type="checkbox" checked={af.award} onchange={(e) => saveAf({ award: e.currentTarget.checked })} /> Daily & weekly rewards</label>
          <label class="toggle" title="First thing, before farming: recruitments with the best tags (5★ when possible; Top Operator slots are left for you). The daily mission wants 3.">
            <input type="checkbox" checked={af.recruit} onchange={(e) => saveAf({ recruit: e.currentTarget.checked })} /> Recruitment
            <input type="number" class="mini" min="1" max="10" value={af.recruit_times} aria-label="Recruitments per day"
                   onchange={(e) => saveAf({ recruit_times: parseInt(e.currentTarget.value, 10) || 3 })} />×</label>
          {#if af.recruit}
            <label class="toggle" title="If all recruitment slots are still busy, finish them with Expedited Plans so the new recruitments can start">
              <input type="checkbox" checked={af.recruit_expedite} onchange={(e) => saveAf({ recruit_expedite: e.currentTarget.checked })} /> Use Expedited Plans</label>
          {/if}
          <label class="toggle" title="Every run uses exactly this many Sanity Potions: it farms the sanity you have, then uses them one by one and farms those too. Originite Prime is never used.">
            <input type="checkbox" checked={af.potions_on} onchange={(e) => saveAf({ potions_on: e.currentTarget.checked })} /> Use
            <input type="number" class="mini" min="1" max="99" value={af.potions} aria-label="Sanity Potions per run"
                   onchange={(e) => saveAf({ potions: parseInt(e.currentTarget.value, 10) || 1 })} /> Sanity Potions</label>
        </div>
        <label class="switch" title="When an automatic run finishes (auto-farm or a base shift) and nothing else is queued, close MuMu entirely. Not after jobs you start yourself."><input type="checkbox" checked={app.settings.close_emulator_after_auto !== false} onchange={(e) => saveSettings({ close_emulator_after_auto: e.currentTarget.checked })} /> Close MuMu afterwards</label>
        <div class="af-row">
          <label class="switch" title="Windows wakes the PC for the run. Afterwards it goes back to sleep - only if the app woke it and nobody has used the mouse/keyboard for a while. Never while you're on the PC.">
            <input type="checkbox" checked={af.sleep} onchange={(e) => saveAf({ sleep: e.currentTarget.checked })} /> Sleep until then (wakes the PC)</label>
          {#if af.sleep}
            <label class="row small" title="Only go back to sleep if nobody touched the mouse or keyboard for this long">after
              <input type="number" min="1" max="120" value={af.sleep_idle_minutes} class="af-min"
                     onchange={(e) => saveAf({ sleep_idle_minutes: parseInt(e.currentTarget.value, 10) || 10 })} /> min idle</label>
          {/if}
        </div>
        {#if af.sleep && af.wake_timers === false}
          <p class="note warn small">Windows has <b>wake timers turned off</b> (or set to "Important only"), so it can't wake the PC. Turn on Control Panel → Power Options →
            Change plan settings → Advanced → Sleep → <b>Allow wake timers: Enable</b>.</p>
        {/if}
        {#if afMsg}<p class="small bad">{afMsg}</p>{/if}
        <p class="muted small">{af.enabled
          ? `Next: ${afNext}. ${[af.recruit && `recruits ${af.recruit_times}×`, af.anni && "does this week's missing Annihilation runs", "farms"].filter(Boolean).join(", then ").replace(/^./, (c) => c.toUpperCase())} ${af.stage} until sanity runs out${af.potions_on ? `, then uses ${af.potions} Sanity Potion${af.potions === 1 ? "" : "s"}` : app.settings.use_potions ? ` (up to ${app.settings.potion_max} potions)` : ""}. If the PC is off then, it runs when the app starts later that day.`
          : "Off. Pick a stage and a time, then turn it on."}</p>
      {:else}<p class="muted small">…</p>{/if}
    </section>

    <section class="card">
      <div class="card-head"><h2>Quick</h2><span class="badge maa">MAA</span></div>
      <div class="quick">
        {#each QUICK as q}
          <button class="btn tile" onclick={() => startJob({ kind: q.kind })}><b>{q.title}</b>{#if q.sub}<small>{q.sub}</small>{/if}</button>
        {/each}
      </div>
    </section>

  </div>

  <!-- ============================== COMMAND + RECENT -->
  <div class="col side">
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

    <section class="card">
      <div class="card-head"><h2>Recent</h2></div>
      <ul class="hist">
        {#each app.jobs.history.slice(0, 15) as j}
          <li>
            <span class="grow">{j.label}{j.runs ? ` · ${j.runs} runs` : ""}
              {#if j.message && j.message !== "Finished"}
                {@const f = friendly(j.message)}
                <small class="muted">{f.text}</small>
                {#if f.detail}<details class="why"><summary>details</summary><code>{f.detail}</code></details>{/if}
              {/if}</span>
            <span class="state {j.state}">{j.state}<small class="muted">{j.ended ? hhmm(j.ended) : ""}</small></span>
          </li>
        {:else}
          <li class="muted">No jobs yet.</li>
        {/each}
      </ul>
    </section>
  </div>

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
  .setup, .log-card, .today-strip { grid-column: 1 / -1; }

  /* Today strip: four status cells on one surface, split by hairlines (not four more cards) */
  .today-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; padding: 12px 4px; }
  .cell { display: flex; flex-direction: column; gap: 5px; padding: 2px 16px; min-width: 0; }
  .cell + .cell { border-left: 1px solid var(--line); }
  .cell .label { font-size: 10.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
  .cell .value { display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; min-height: 24px; }
  .cell .value b { font-size: 19px; font-weight: 650; color: var(--text); }
  .cell .of { color: var(--muted); font-size: 13px; }
  .anni-all { margin-left: auto; align-self: center; }
  .status-chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 650;
    background: var(--glass-2); color: var(--text); border: 1px solid var(--line); }
  .status-chip.good { background: color-mix(in srgb, var(--meter-good) 16%, transparent); border-color: color-mix(in srgb, var(--meter-good) 35%, transparent); }
  .status-chip.good :global(svg) { color: var(--meter-good); }
  .status-chip.warn { background: color-mix(in srgb, var(--meter-warn) 16%, transparent); border-color: color-mix(in srgb, var(--meter-warn) 35%, transparent); }
  .status-chip.warn :global(svg) { color: var(--meter-warn); }
  @media (max-width: 1180px) { .today-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 12px; }
    .cell:nth-child(3) { border-left: 0; } }
  @media (max-width: 560px) { .today-strip { grid-template-columns: 1fr; } .cell + .cell { border-left: 0; border-top: 1px solid var(--line); padding-top: 10px; } }
  .col { display: flex; flex-direction: column; gap: var(--gap); min-width: 0; }
  @media (max-width: 1180px) { .home { grid-template-columns: minmax(320px, 1.2fr) 1fr; } .side { grid-column: 1 / -1; } }
  @media (max-width: 760px) { .home { grid-template-columns: 1fr; } }

  .anni-head b { color: var(--text); font-weight: 650; }
  .flag { display: inline-flex; align-items: center; gap: 4px; font-size: 11.5px; font-weight: 600; color: var(--text); }
  .flag.warn :global(svg) { color: var(--meter-warn); }
  .flag.good :global(svg) { color: var(--meter-good); }
  /* meter: solid fill; the track is a faint step of the same colour, so the whole bar reads as one gauge */
  .meter { --fill: var(--meter); flex: none; height: 8px; border-radius: 4px; overflow: hidden;
    background: color-mix(in srgb, var(--fill) 20%, transparent); }
  .meter.high, .meter.full { --fill: var(--meter-warn); }
  .meter i { display: block; height: 100%; border-radius: 4px; background: var(--fill); }

  .anni { display: flex; flex-direction: column; gap: 5px; }
  .anni-head { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; font-size: 12.5px; }
  .anni-bar { --fill: var(--meter); flex: none; display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 2px; height: 8px; }
  .anni-bar.full { --fill: var(--meter-good); }
  .anni-bar i { border-radius: 4px; background: color-mix(in srgb, var(--fill) 20%, transparent); }
  .anni-bar i.on { background: var(--fill); }
  .farm-form { display: flex; flex-direction: column; gap: 10px; }
  .stage-row { display: flex; align-items: center; gap: 10px; }
  .stage { font-size: 22px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; min-height: 50px;
    flex: 1 1 auto; width: auto; max-width: 300px; min-width: 0; padding: 6px 14px; }
  .stage::placeholder { text-transform: none; letter-spacing: 0; font-weight: 500; font-size: 18px; }
  .cost { margin-left: auto; }
  .sub-row { display: flex; align-items: baseline; gap: 8px; }
  .opts { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 8px 10px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); }
  .opts input[type=number] { width: 60px; min-height: 28px; padding: 2px 6px; }
  .also { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; }
  .af-time { min-height: 30px; padding: 2px 8px; font-weight: 650; }
  .af-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .af-min { width: 54px; min-height: 28px; padding: 2px 6px; }
  .af-stage { width: 110px; min-height: 30px; padding: 2px 8px; font-weight: 700; text-transform: uppercase; letter-spacing: .03em; }
  .bad { color: var(--bad); }
  .also .mini { width: 46px; min-height: 26px; padding: 1px 5px; }

  .big { font-size: 17px; font-weight: 700; }
  .big.idle { color: var(--muted); }
  .step { color: var(--accent); font-weight: 600; font-size: 13px; }
  .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin: 0; }
  .stats div { background: var(--glass-2); border-radius: 9px; padding: 6px 9px; }
  .stats dt { font-size: 10.5px; color: var(--muted); }
  .stats dd { margin: 0; font-size: 16px; font-weight: 650; }

  .quick { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .tile { flex-direction: column; align-items: flex-start; text-align: left; gap: 1px; padding: 9px 11px; white-space: normal; }
  .tile small { color: var(--muted); font-weight: 400; font-size: 11px; }

  .hist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
  .hist li { display: flex; gap: 8px; padding: 6px 9px; background: var(--glass-2); border-radius: 9px; font-size: 12.5px; }
  .hist small { display: block; font-size: 11px; }
  .hist .grow { min-width: 0; }
  .why summary { font-size: 11px; color: var(--muted); cursor: pointer; width: fit-content; }
  .why summary:hover { color: var(--text); }
  .why code { display: block; margin-top: 4px; padding: 6px 8px; border-radius: 7px; background: var(--field); font: 11px/1.4 var(--mono);
    white-space: pre-wrap; word-break: break-word; max-height: 140px; overflow: auto; color: var(--muted); }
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
