<script>
  import { onMount } from "svelte";
  import { app, toast, call, saveSettings, startJob } from "../lib/state.svelte.js";
  import { api, img, avatar, ago, fmt } from "../lib/api.js";
  import Icon from "../lib/Icon.svelte";

  let inv = $state(null);
  let q = $state("");
  let results = $state([]);
  let showResults = $state(false);
  let hl = $state(-1);
  let op = $state(null);
  let cur = $state(null);
  let tgt = $state(null);
  let plan = $state(null);
  let planErr = $state("");
  let planning = $state(false);
  let art = $state("portrait");      // portrait -> avatar -> none

  async function loadInventory() { try { inv = await api("/api/planner/inventory"); } catch { /* ignore */ } }
  $effect(() => { app.tick.inventory; loadInventory(); });
  $effect(() => {
    app.tick.plan;
    api("/api/planner/saved").then((p) => { if (p.operator) plan = p; }).catch(() => {});
  });
  onMount(async () => {
    try {
      const p = await api("/api/planner/saved");
      if (p.operator) { await choose(p.operator.id, { current: p.current, target: p.target }); plan = p; }
    } catch { /* none */ }
  });

  let searchT;
  function onSearch() {
    clearTimeout(searchT);
    const qq = q.trim();
    if (!qq) { showResults = false; return; }
    searchT = setTimeout(async () => {
      const r = await api(`/api/planner/search?q=${encodeURIComponent(qq)}`);
      results = r.results; hl = -1; showResults = true;
    }, 140);
  }
  function onKey(e) {
    if (!showResults || !results.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); hl = (hl + (e.key === "ArrowDown" ? 1 : -1) + results.length) % results.length; }
    else if (e.key === "Enter") { e.preventDefault(); choose((results[hl] || results[0]).id); }
    else if (e.key === "Escape") showResults = false;
  }

  async function choose(id, preset) {
    showResults = false; q = "";
    op = await api(`/api/planner/operator/${encodeURIComponent(id)}`);
    art = "portrait";
    const c = preset?.current || { elite: op.owned?.elite ?? 0, level: op.owned?.level ?? 1, skill_level: 1, masteries: [0, 0, 0], modules: {} };
    const t = preset?.target || { elite: op.max_elite, level: c.elite === op.max_elite ? c.level : 1, skill_level: op.max_skill_level, masteries: [0, 0, 0], modules: {} };
    cur = { ...c, masteries: [...(c.masteries || [0, 0, 0])], modules: { ...(c.modules || {}) } };
    tgt = { ...t, masteries: [...(t.masteries || [0, 0, 0])], modules: { ...(t.modules || {}) } };
  }
  function maxAll() {
    tgt.elite = op.max_elite; tgt.level = op.max_levels[op.max_elite]; tgt.skill_level = op.max_skill_level;
    tgt.masteries = op.skills.map(() => 3);
    tgt.modules = Object.fromEntries(op.modules.map((m) => [m.id, 3]));
  }
  const norm = (s) => ({ elite: +s.elite, level: +s.level || 1, skill_level: +s.skill_level || 1,
    masteries: op.skills.map((_, i) => +s.masteries[i] || 0),
    modules: Object.fromEntries(op.modules.map((m) => [m.id, +s.modules[m.id] || 0])) });
  async function doPlan() {
    planning = true; planErr = "";
    try { plan = await call(() => api("/api/planner/plan", { id: op.id, current: norm(cur), target: norm(tgt) })); }
    catch (e) { planErr = e.message; plan = null; }
    planning = false;
  }
  async function farm(stage) {
    try {
      const r = await call(() => api("/api/planner/farm", { stage }));
      if (r) toast(`Checking your depot first, then farming what ${r.operator} still needs${stage ? ` on ${stage}` : ""}.`, "good");
    } catch (e) { toast(e.message, "bad"); }
  }
  const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
  const rar = (n) => ({ 6: "#ff8a3c", 5: "#f2c14e", 4: "#b48cff", 3: "#4c8dff" }[n] || "#9aa3b2");

  // ---------------------------------------------------------------- materials view
  let matFilter = $state("todo");
  const matKind = (m) => m.how === "enough in depot" ? "enough" : m.farm ? "farm" : m.craft ? "craft" : "other";
  const matCounts = $derived.by(() => {
    const c = { all: 0, todo: 0, farm: 0, craft: 0, enough: 0 };
    for (const m of plan?.materials || []) { c.all++; const k = matKind(m); c[k] = (c[k] || 0) + 1; if (k !== "enough") c.todo++; }
    return c;
  });
  const mats = $derived.by(() => {
    const list = [...(plan?.materials || [])].sort((a, b) => b.tier - a.tier || a.name.localeCompare(b.name));
    if (matFilter === "all") return list;
    if (matFilter === "todo") return list.filter((m) => matKind(m) !== "enough");
    return list.filter((m) => matKind(m) === matFilter);
  });
  const totalRuns = $derived((plan?.stages || []).reduce((a, s) => a + s.runs, 0));
  const pct = (have, need) => Math.min(100, Math.round((have / Math.max(1, need)) * 100));
  const itemImg = (id) => `/api/planner/image/item/${encodeURIComponent(id)}`;
  const hideBroken = (e) => { e.currentTarget.style.visibility = "hidden"; };
</script>

<div class="planner">
  <!-- ============================== operator -->
  <section class="card col-op">
    <div class="card-head"><h2>Operator</h2><span class="badge addon">ADD-ON</span></div>
    <div class="search">
      <Icon name="planner" size={15} />
      <input type="search" placeholder="Search operator (e.g. Texas)" bind:value={q} oninput={onSearch} onkeydown={onKey} autocomplete="off" aria-label="Search operator" />
      {#if showResults}
        <ul class="results" role="listbox">
          {#each results as r, i (r.id)}
            <li role="option" aria-selected={i === hl} class:hl={i === hl} onmousedown={() => choose(r.id)}>
              <span class="who"><img class="ava" src={avatar(r.id)} alt="" loading="lazy" />{r.name} <span class="muted small">{r.class}</span></span>
              <span class="stars">{"★".repeat(r.stars)}</span></li>
          {:else}<li class="muted">No operator found</li>{/each}
        </ul>
      {/if}
    </div>

    {#if op && cur && tgt}
      <div class="hero" style="--rar: {rar(op.stars)}">
        {#if art !== "none"}
          <img class:square={art === "avatar"} src={img(art, op.id)} alt={op.name} onerror={() => (art = art === "portrait" ? "avatar" : "none")} />
        {/if}
        <div class="info" class:noart={art === "none"}>
          <p class="st">{"★".repeat(op.stars)}</p>
          <p class="nm">{op.name}</p>
          <p class="cl">{op.class}</p>
          <p class="own">{op.owned ? `E${op.owned.elite} · Lv ${op.owned.level}` : "Not in your last scan"}</p>
        </div>
      </div>

      <div class="levels">
        <div class="lh"><span></span><span>Now</span><span></span><span>Goal</span></div>
        <div class="lr"><span>Elite</span>
          <select bind:value={cur.elite}>{#each range(0, op.max_elite) as e}<option value={e}>E{e}</option>{/each}</select><i>→</i>
          <select bind:value={tgt.elite}>{#each range(0, op.max_elite) as e}<option value={e}>E{e}</option>{/each}</select></div>
        <div class="lr"><span>Level</span>
          <input type="number" min="1" max="90" bind:value={cur.level} /><i>→</i><input type="number" min="1" max="90" bind:value={tgt.level} /></div>
        {#if op.max_skill_level > 1}
          <div class="lr"><span>Skill level</span>
            <select bind:value={cur.skill_level}>{#each range(1, op.max_skill_level) as e}<option value={e}>{e}</option>{/each}</select><i>→</i>
            <select bind:value={tgt.skill_level}>{#each range(1, op.max_skill_level) as e}<option value={e}>{e}</option>{/each}</select></div>
        {/if}
        {#if op.max_elite >= 2}
          {#each op.skills as name, i}
            <div class="lr"><span title={name}><b class="tag">S{i + 1}</b>{name}</span>
              <select bind:value={cur.masteries[i]}>{#each [0, 1, 2, 3] as m}<option value={m}>{m ? "M" + m : "–"}</option>{/each}</select><i>→</i>
              <select bind:value={tgt.masteries[i]}>{#each [0, 1, 2, 3] as m}<option value={m}>{m ? "M" + m : "–"}</option>{/each}</select></div>
          {/each}
        {/if}
        {#each op.modules as m, i}
          <div class="lr"><span title={m.name}><b class="tag mod">MOD</b>{m.type || i + 1}</span>
            <select bind:value={cur.modules[m.id]}>{#each [0, 1, 2, 3] as v}<option value={v}>{v ? "Lv" + v : "–"}</option>{/each}</select><i>→</i>
            <select bind:value={tgt.modules[m.id]}>{#each [0, 1, 2, 3] as v}<option value={v}>{v ? "Lv" + v : "–"}</option>{/each}</select></div>
        {/each}
      </div>
      <div class="row">
        <button class="btn" onclick={maxAll} title="Elite 2, max level, skill 7, M3 everywhere, modules Lv3">Max all</button>
        <button class="btn primary grow" onclick={doPlan} disabled={planning}>{planning ? "Planning…" : "Plan"}</button>
      </div>
    {:else}
      <p class="muted small">Search an operator to plan their upgrades.</p>
    {/if}

    <div class="inv">
      <span class="muted small grow">
        {#if inv?.depot_updated}Depot {ago(inv.depot_updated)} · {inv.depot_kinds} items · {inv.operators_owned} operators
        {:else}Not scanned yet. Scan so the plan knows what you have.{/if}
      </span>
      <button class="btn sm" onclick={() => startJob({ kind: "scan" })} title="MAA opens your Depot and Operator screens and reads them (read only)">Scan <span class="badge maa">MAA</span></button>
    </div>
  </section>

  <!-- ============================== plan -->
  <section class="card col-plan">
    <div class="card-head"><h2>Plan</h2><span class="badge addon">ADD-ON</span></div>
    {#if planErr}<p class="note bad">{planErr}</p>
    {:else if !plan?.operator}
      <div class="empty"><Icon name="planner" size={28} /><p>Pick an operator and a goal, then press <b>Plan</b>.</p>
        <p class="muted small">You'll see the sanity it costs, which stages to farm, and every material.</p></div>
    {:else}
      <div class="tiles">
        <div class="tile who"><img src={avatar(plan.operator.id)} alt="" /><div><dt>For</dt><dd>{plan.operator.name}</dd></div></div>
        <div class="tile"><dt>Sanity</dt><dd>{fmt(plan.total_sanity)}</dd></div>
        <div class="tile"><dt>Runs</dt><dd>{fmt(totalRuns)}</dd></div>
        <div class="tile"><dt>Days*</dt><dd>{(plan.total_sanity / 240).toFixed(1)}</dd></div>
      </div>

      <div class="sec-head"><span class="sub">Farm</span><span class="badge maa">MAA</span></div>
      <ul class="stages">
        {#each plan.stages as s}
          <li>
            <span class="code">{s.stage}<small>{s.ap} sanity</small></span>
            <span class="drops">
              {#each Object.entries(s.drops || {}) as [id, n]}
                <span class="drop" title={plan.materials.find((m) => m.id === id)?.name || id}><img src={itemImg(id)} alt="" onerror={hideBroken} /><b>×{n}</b></span>
              {/each}
              <span class="what">{s.items.join(", ")}<small>~{s.runs} runs · {fmt(s.sanity)} sanity</small></span>
            </span>
            <button class="btn sm" onclick={() => farm(s.stage)}><Icon name="play" size={12} /> Farm</button>
          </li>
        {:else}
          <li class="done"><Icon name="check" size={16} /> Nothing to farm. You have everything (or can craft it).</li>
        {/each}
      </ul>
      {#if plan.stages.length}
        <div class="farmbar">
          <label class="switch"><input type="checkbox" checked={app.settings.use_potions} onchange={(e) => saveSettings({ use_potions: e.currentTarget.checked })} /> Potions</label>
          <label class="row small" class:off={!app.settings.use_potions}>up to <input type="number" min="1" max="99" value={app.settings.potion_max} disabled={!app.settings.use_potions} onchange={(e) => saveSettings({ potion_max: parseInt(e.currentTarget.value, 10) || 1 })} /></label>
          <button class="btn primary grow" onclick={() => farm(null)}><Icon name="play" size={14} /> Farm all of it</button>
        </div>
        <p class="muted small">MAA re-scans your depot first, then farms only what's still missing. Press it again each day. Originite Prime is never used.</p>
      {/if}
      {#if plan.unfarmable.length}
        <p class="note warn">Can't be farmed (shops / missions): {plan.unfarmable.map((u) => `${u.name} ×${u.count}`).join(", ")}</p>
      {/if}
      <details class="how">
        <summary class="muted small">How this is worked out</summary>
        <ul class="notes muted small">
          <li>{plan.inventory?.depot_updated ? `Uses your depot from ${ago(plan.inventory.depot_updated)}.` : "No depot scan yet, so this assumes you have nothing."}</li>
          {#each plan.notes as n}<li>{n}</li>{/each}
          <li>*Days assume ~240 sanity a day (natural regen).</li>
        </ul>
      </details>
    {/if}
  </section>

  <!-- ============================== materials -->
  <section class="card col-mats">
    <div class="card-head">
      <h2>Materials {#if plan?.materials}<span class="muted small">{plan.materials.length}</span>{/if}</h2>
      {#if plan?.materials?.length}
        <div class="seg">
          {#each [["todo", "Missing"], ["farm", "Farm"], ["craft", "Craft"], ["enough", "Have"], ["all", "All"]] as [k, l]}
            <button class:on={matFilter === k} onclick={() => (matFilter = k)}>{l}{#if matCounts[k]}<i>{matCounts[k]}</i>{/if}</button>
          {/each}
        </div>
      {/if}
    </div>
    {#if !plan?.materials}
      <div class="empty"><Icon name="info" size={26} /><p class="muted small">Materials show up here after you plan.</p></div>
    {:else}
      <div class="extra">
        {#if plan.exp.need}
          <div class="xp"><img src={itemImg("2004")} alt="" onerror={hideBroken} />
            <b>EXP</b><span class="muted small">{fmt(plan.exp.need)} needed</span>
            {#if plan.exp.short}<span class="status-chip warn"><Icon name="alert" size={12} /> Short {fmt(plan.exp.short)}</span>
            {:else}<span class="status-chip good"><Icon name="check" size={12} /> Enough records</span>{/if}</div>
        {/if}
        {#if plan.lmd.need}
          <div class="xp"><img src={itemImg("4001")} alt="" onerror={hideBroken} />
            <b>LMD</b><span class="muted small">{fmt(plan.lmd.need)} needed · have {fmt(plan.lmd.have)}</span>
            {#if plan.lmd.short}<span class="status-chip warn"><Icon name="alert" size={12} /> Short {fmt(plan.lmd.short)}</span>
            {:else}<span class="status-chip good"><Icon name="check" size={12} /> Enough</span>{/if}</div>
        {/if}
      </div>
      <div class="mgrid">
        {#each mats as m (m.id)}
          {@const k = matKind(m)}
          <div class="mat {k}" title="{m.name} · T{m.tier}">
            <span class="icon t{m.tier}"><img src={itemImg(m.id)} alt="" loading="lazy" onerror={hideBroken} /><i>T{m.tier}</i></span>
            <span class="mi">
              <b>{m.name}</b>
              <span class="bar"><i style="width: {pct(m.have, m.need)}%"></i></span>
              <small>{fmt(m.have)} / {fmt(m.need)}</small>
            </span>
            <span class="how">{k === "enough" ? "✓" : k === "farm" ? `Farm ×${m.farm}` : k === "craft" ? `Craft ×${m.craft}` : m.how}</span>
          </div>
        {:else}
          <p class="muted small">Nothing here.</p>
        {/each}
      </div>
    {/if}
  </section>
</div>

<style>
  .planner { display: grid; grid-template-columns: 360px minmax(0, 1fr) minmax(0, 1fr); gap: var(--gap); align-items: start; }
  @media (max-width: 1400px) { .planner { grid-template-columns: 340px minmax(0, 1fr); } .col-op { grid-row: span 2; } .col-mats { grid-column: 2; } }
  @media (max-width: 860px) { .planner { grid-template-columns: 1fr; } .col-op { grid-row: auto; position: static; } .col-mats { grid-column: auto; } }
  .col-op { position: sticky; top: 0; }

  /* search */
  .search { position: relative; display: flex; align-items: center; gap: 8px; padding: 0 10px; border-radius: 10px; background: var(--field); border: 1px solid var(--line); color: var(--muted); }
  .search:focus-within { border-color: var(--maa); }
  .search input { flex: 1; border: 0; background: transparent; min-height: 38px; padding: 0; outline: none; }
  .results { position: absolute; z-index: 5; left: 0; right: 0; top: calc(100% + 4px); list-style: none; margin: 0; padding: 4px;
    background: var(--solid); border: 1px solid var(--line-2); border-radius: 10px; max-height: 340px; overflow: auto; box-shadow: var(--shade); }
  .results li { padding: 6px 8px; border-radius: 8px; cursor: pointer; display: flex; justify-content: space-between; gap: 8px; align-items: center; color: var(--text); }
  .results li:hover, .results li.hl { background: var(--glass-2); }
  .who { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .ava { width: 30px; height: 30px; border-radius: 7px; object-fit: cover; flex: none; }

  /* hero */
  .hero { --rar: #f2c14e; position: relative; height: 168px; border-radius: 13px; overflow: hidden; isolation: isolate;
    border: 1px solid color-mix(in srgb, var(--rar) 35%, var(--line));
    background: radial-gradient(110% 90% at 15% 20%, color-mix(in srgb, var(--rar) 40%, transparent), transparent 60%),
                linear-gradient(160deg, color-mix(in srgb, var(--rar) 16%, var(--glass-2)), var(--glass) 85%); }
  .hero::before { content: ""; position: absolute; inset: 0; z-index: -1; opacity: .07; background: repeating-linear-gradient(-55deg, var(--text) 0 1px, transparent 1px 14px); }
  .hero img { position: absolute; left: 0; top: 2px; height: 290px; width: auto; filter: drop-shadow(0 6px 14px rgba(0,0,0,.45)); }
  .hero img.square { top: 22px; height: 124px; left: 16px; border-radius: 12px; }
  .info { position: absolute; z-index: 1; left: 150px; right: 12px; bottom: 14px; display: flex; flex-direction: column; gap: 1px; }
  .info.noart { left: 16px; }
  .st { color: var(--rar); letter-spacing: 2px; font-size: 12px; }
  .nm { font-size: 23px; font-weight: 800; line-height: 1.1; text-shadow: 0 2px 10px rgba(0,0,0,.45); overflow-wrap: anywhere; }
  .cl { font-size: 12px; font-weight: 600; opacity: .85; }
  .own { align-self: flex-start; margin-top: 6px; font-size: 11px; padding: 2px 8px; border-radius: 999px; background: rgba(10,12,15,.6); color: #fff; }

  /* level rows */
  .levels { display: flex; flex-direction: column; gap: 4px; }
  .lh, .lr { display: grid; grid-template-columns: minmax(0, 1fr) 78px 14px 78px; gap: 6px; align-items: center; }
  .lh span { font-size: 10.5px; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: .06em; }
  .lr > span:first-child { font-size: 12.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lr i { color: var(--muted); font-style: normal; text-align: center; font-size: 12px; }
  .lr select, .lr input { width: 100%; min-height: 30px; padding: 3px 6px; font-size: 13px; }
  .tag { font-size: 9.5px; font-weight: 800; padding: 1px 5px; border-radius: 5px; margin-right: 6px; background: var(--glass-2); color: var(--text); border: 1px solid var(--line); }
  .tag.mod { color: var(--maa); }
  .inv { display: flex; align-items: center; gap: 8px; padding-top: 8px; border-top: 1px solid var(--line); }

  /* plan */
  .empty { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 8px; padding: 34px 12px; color: var(--muted); }
  .empty p { max-width: 320px; }
  .tiles { display: grid; grid-template-columns: 1.6fr 1fr 1fr 1fr; gap: 6px; }
  .tile { background: var(--glass-2); border: 1px solid var(--line); border-radius: 10px; padding: 7px 10px; min-width: 0; }
  .tile dt { font-size: 10.5px; color: var(--muted); }
  .tile dd { margin: 0; font-size: 18px; font-weight: 750; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tile.who { display: flex; align-items: center; gap: 8px; }
  .tile.who img { width: 34px; height: 34px; border-radius: 8px; }
  .tile.who dd { font-size: 15px; }
  .sec-head { display: flex; align-items: center; gap: 8px; margin-top: 2px; }
  .stages { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
  .stages li { display: flex; align-items: center; gap: 12px; padding: 8px 10px; background: var(--glass-2); border: 1px solid var(--line); border-radius: 11px; }
  .stages li.done { color: var(--good); gap: 8px; }
  .code { font-weight: 800; font-size: 16px; min-width: 64px; display: flex; flex-direction: column; line-height: 1.15; }
  .code small { font-size: 10.5px; font-weight: 600; color: var(--muted); }
  .drops { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; }
  .drop { position: relative; flex: none; }
  .drop img { width: 40px; height: 40px; display: block; }
  .drop b { position: absolute; right: -4px; bottom: -3px; font-size: 10.5px; padding: 0 4px; border-radius: 5px; background: var(--solid); border: 1px solid var(--line-2); }
  .what { min-width: 0; font-size: 12.5px; }
  .what small { display: block; color: var(--muted); font-size: 11.5px; }
  .farmbar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 6px 6px 6px 12px; border-radius: 12px; background: var(--glass-2); border: 1px solid var(--line); }
  .farmbar .off { opacity: .45; }
  .farmbar input[type=number] { width: 54px; min-height: 28px; }
  .notes { margin: 0; padding-left: 16px; }

  /* materials */
  .seg { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); flex-wrap: wrap; }
  .seg button { display: inline-flex; align-items: center; gap: 5px; border: 0; background: transparent; color: var(--muted); font: inherit; font-weight: 650; font-size: 11.5px; padding: 3px 9px; border-radius: 7px; cursor: pointer; }
  .seg button i { font-style: normal; font-size: 10px; opacity: .8; }
  .seg button.on { background: var(--accent); color: var(--accent-ink); }
  /* EXP / LMD: one slim status line each, not a lone card */
  .extra { display: flex; flex-wrap: wrap; gap: 4px 28px; padding-bottom: 8px; border-bottom: 1px solid var(--line); }
  .xp { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
  .xp img { width: 26px; height: 26px; }
  .status-chip { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 650; border: 1px solid var(--line); }
  .status-chip.good { background: color-mix(in srgb, var(--meter-good) 16%, transparent); border-color: color-mix(in srgb, var(--meter-good) 35%, transparent); }
  .status-chip.good :global(svg) { color: var(--meter-good); }
  .status-chip.warn { background: color-mix(in srgb, var(--meter-warn) 16%, transparent); border-color: color-mix(in srgb, var(--meter-warn) 35%, transparent); }
  .status-chip.warn :global(svg) { color: var(--meter-warn); }
  .how summary { cursor: pointer; }
  .how[open] summary { margin-bottom: 4px; }
  .mgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 6px; }
  .mat { display: flex; align-items: center; gap: 10px; padding: 6px 9px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); border-left: 3px solid var(--muted); min-width: 0; }
  .mat.farm { border-left-color: var(--maa); }
  .mat.craft { border-left-color: var(--addon); }
  .mat.enough { border-left-color: var(--good); opacity: .8; }
  .icon { position: relative; width: 42px; height: 42px; flex: none; border-radius: 9px; background: var(--field); display: grid; place-items: center; }
  .icon img { width: 40px; height: 40px; }
  .icon i { position: absolute; left: -3px; top: -4px; font-style: normal; font-size: 9px; font-weight: 800; padding: 0 4px; border-radius: 4px; background: var(--solid); border: 1px solid var(--line-2); color: var(--muted); }
  .icon.t5 i { color: #f2c14e; } .icon.t4 i { color: #b48cff; } .icon.t3 i { color: #4c8dff; }
  .mi { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .mi b { font-size: 12.5px; font-weight: 650; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .mi small { font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }
  .bar { height: 4px; border-radius: 4px; background: var(--field); overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--good); }
  .how { flex: none; font-size: 11px; font-weight: 750; padding: 2px 7px; border-radius: 6px; background: var(--field); white-space: nowrap; }
  .mat.farm .how { color: var(--maa); } .mat.craft .how { color: var(--addon); } .mat.enough .how { color: var(--good); }
</style>
