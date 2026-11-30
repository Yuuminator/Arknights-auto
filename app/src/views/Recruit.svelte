<script>
  import { app, toast, call, savedPref } from "../lib/state.svelte.js";
  import { api, ago } from "../lib/api.js";
  import Icon from "../lib/Icon.svelte";

  const pref = savedPref.get("ak.recruit", {});
  let times = $state(pref.times || 4);
  let expedite = $state(pref.expedite ?? true);       // checked by default
  let report = $state(null);
  let busy = $state(false);


  async function load() {
    try { report = await api("/api/recruit/last"); } catch { report = null; }
  }
  $effect(() => { app.tick.recruit; load(); });

  async function run() {
    busy = true;
    try {
      const r = await call(() => api("/api/recruit", { times: Math.max(1, Math.min(999, +times || 4)), expedite }));
      if (r) toast(`Queued: ${r.job.label}`);
    } catch (e) { toast(e.message, "bad"); }
    busy = false;
  }
  const running = $derived(app.jobs.current?.kind === "recruit");
  const stars = (n) => "★".repeat(n);

  // summary first: what the batch got, then the slot list (optionally only the good ones)
  let only4 = $state(pref.only4 ?? false);
  $effect(() => { savedPref.set("ak.recruit", { times, expedite, only4 }); });
  const sum = $derived.by(() => {
    const sl = report?.slots || [];
    const left = sl.filter((x) => x.left).length;
    const r5 = sl.filter((x) => !x.left && x.level >= 5).length;
    const r4 = sl.filter((x) => !x.left && x.level === 4).length;
    const r3 = sl.filter((x) => !x.left && x.level <= 3).length;
    return { total: sl.length, r5, r4, r3, left,
      parts: [["r5", "5★", r5], ["r4", "4★", r4], ["r3", "3★", r3], ["r6", "Left for you", left]].filter((p) => p[2] > 0) };
  });
  const shown = $derived((report?.slots || []).filter((x) => !only4 || x.left || x.level >= 4));
</script>

<div class="recruit">
  <section class="card setup">
    <div class="card-head"><h2>Recruitment</h2><span class="badge maa">MAA</span></div>
    <ul class="rules">
      <li><b class="r5">★★★★★</b> If any tag combination guarantees a 5★, it picks that.</li>
      <li><b>★★★–★★★★</b> Otherwise it takes the best combination there is (9:00 timer).</li>
      <li><b class="r6">★★★★★★</b> <b>Top Operator</b> tag: it <b>leaves that slot alone</b> and warns you, so you pick it yourself.</li>
      <li><b class="muted">★</b> Robot tag: the slot is left alone too.</li>
      <li>Finished recruitments are collected first.</li>
    </ul>
    <div class="opts">
      <label class="row">Recruit <input type="number" min="1" max="999" bind:value={times} aria-label="How many recruitments" /> times</label>
      <label class="switch"><input type="checkbox" bind:checked={expedite} /> Use Expedited Plans</label>
    </div>
    <p class="muted small">
      {#if expedite}With Expedited Plans: once all slots are busy, it finishes one instantly and starts the next, until {times} recruitment{times > 1 ? "s are" : " is"} done.
      {:else}Without them it fills your empty slots (up to {times}) and leaves the timers running.{/if}
    </p>
    <button class="btn primary" onclick={run} disabled={busy || running}><Icon name="play" size={14} /> {running ? "Recruiting…" : "Start recruitment"}</button>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>Last recruitment</h2>
      {#if report?.t}<span class="muted small">{ago(report.t)}</span>{/if}
    </div>
    {#if report?.warnings?.length}
      <div class="note warn"><Icon name="alert" size={15} />
        {#each report.warnings as w}<p>{w}</p>{/each}
      </div>
    {/if}
    {#if report?.slots?.length}
      <div class="summary">
        <div class="figs">
          <div class="fig"><span class="label">Recruitments</span><b>{sum.total}</b></div>
          {#each sum.parts as [cls, name, n]}
            <div class="fig"><span class="label"><i class="sw {cls}"></i>{name}</span><b>{n}</b></div>
          {/each}
        </div>
        <div class="split" role="img" aria-label="{sum.r5} 5-star, {sum.r4} 4-star, {sum.r3} 3-star, {sum.left} left for you">
          {#each sum.parts as [cls, name, n]}<i class={cls} style="flex: {n}" title="{name}: {n}"></i>{/each}
        </div>
      </div>
      <div class="filter" role="group" aria-label="Show">
        <button class:on={!only4} onclick={() => (only4 = false)}>All {sum.total}</button>
        <button class:on={only4} onclick={() => (only4 = true)}>4★ and up {sum.r5 + sum.r4 + sum.left}</button>
      </div>
      {#if !shown.length}<p class="muted small">No 4★ or better in this batch.</p>{/if}
      <ul class="slots">
        {#each shown as s, i}
          <li class:top={s.level >= 6} class:hi={!s.left && s.level === 5} class:left={s.left}>
            <span class="lv r{Math.min(6, s.level)}">{stars(s.level)}</span>
            <div class="body">
              <div class="tags">
                {#each s.tags as t}
                  <span class="tag" class:picked={s.picked.includes(t)} class:special={/Top Operator|Senior Operator/.test(t)}>{t}</span>
                {/each}
              </div>
              <span class="what">
                {#if s.left}<b class="r6">Left for you to pick</b>
                {:else if s.picked.length}Picked {s.picked.join(" + ")}
                {:else}<span class="muted">No tag picked</span>{/if}
              </span>
            </div>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="muted">No recruitment yet. Start one and the tags MAA sees show up here.</p>
    {/if}
  </section>
</div>

<style>
  .recruit { display: grid; grid-template-columns: minmax(300px, 420px) 1fr; gap: var(--gap); align-items: start; }
  @media (max-width: 900px) { .recruit { grid-template-columns: 1fr; } }
  .rules { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; font-size: 13px; }
  .rules b { letter-spacing: 1px; }
  .r5 { color: var(--accent); } .r6 { color: #ff7a3d; } .r4 { color: #b48cff; } .r3 { color: var(--maa); }
  .opts { display: flex; flex-wrap: wrap; gap: 10px 18px; align-items: center; padding: 9px 11px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); }
  .opts input[type=number] { width: 58px; }
  .slots { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
  .slots li { display: grid; grid-template-columns: 78px minmax(0, 1fr); gap: 10px; align-items: center; padding: 8px 10px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); }
  .body { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .slots li.top { border-color: color-mix(in srgb, #ff7a3d 60%, transparent); background: color-mix(in srgb, #ff7a3d 10%, var(--glass-2)); }
  .lv { font-size: 12px; letter-spacing: 1px; white-space: nowrap; }
  .tags { display: flex; flex-wrap: wrap; gap: 4px; }
  .tag { font-size: 12px; padding: 2px 8px; border-radius: 7px; background: var(--field); border: 1px solid var(--line); }
  .tag.picked { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 18%, var(--field)); font-weight: 650; }
  .tag.special { color: #ff7a3d; font-weight: 700; }
  .what { font-size: 12px; color: var(--muted); }
  .note { display: flex; gap: 8px; align-items: flex-start; }
  .slots li.hi { border-color: color-mix(in srgb, var(--accent) 55%, transparent); }

  /* batch summary: figures beside a thin split bar (no text on the bar) */
  .summary { display: flex; flex-direction: column; gap: 8px; }
  .figs { display: flex; flex-wrap: wrap; gap: 6px 22px; }
  .fig { display: flex; flex-direction: column; gap: 1px; }
  .fig .label { display: inline-flex; align-items: center; gap: 5px; font-size: 10.5px; font-weight: 700; letter-spacing: .07em;
    text-transform: uppercase; color: var(--muted); }
  .fig b { font-size: 20px; font-weight: 650; color: var(--text); }
  .sw { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }
  .split { display: flex; gap: 2px; height: 8px; }
  .split i { border-radius: 4px; min-width: 4px; }
  .sw.r5, .split .r5 { background: var(--accent); } .sw.r4, .split .r4 { background: #b48cff; }
  .sw.r3, .split .r3 { background: var(--maa); } .sw.r6, .split .r6 { background: #ff7a3d; }
  .filter { display: inline-flex; align-self: flex-start; padding: 3px; gap: 2px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); }
  .filter button { appearance: none; border: 0; background: transparent; color: var(--muted); font: inherit; font-size: 12.5px; font-weight: 600;
    padding: 4px 10px; border-radius: 7px; cursor: pointer; }
  .filter button.on { background: var(--solid); color: var(--text); }
  .filter button:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
</style>
