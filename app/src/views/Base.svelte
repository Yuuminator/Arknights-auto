<script>
  import { onMount } from "svelte";
  import { app, toast, call, saveSettings, askConfirm, startJob } from "../lib/state.svelte.js";
  import { api, avatar, dayTime } from "../lib/api.js";
  import { skillHover } from "../lib/skillhover.js";
  import Icon from "../lib/Icon.svelte";

  let plan = $state(null);
  let types = $state({});
  let ops = $state([]);
  let effects = $state([]);
  let problems = $state([]);
  let pickShift = $state(0);
  let touched = false;
  let msg = $state("");
  let order = $state(null);
  let loadErr = $state("");
  let sleepInfo = $state(null);

  const opById = $derived(Object.fromEntries(ops.map((o) => [o.id, o])));
  const nameOf = (c) => opById[c]?.name || c;
  const BLOCKS = [
    { title: "Command, offices & dorms", types: ["control", "meeting", "processing", "hire", "training", "dormitory"], fiammetta: true },
    { title: "Production", types: ["manufacture", "trading", "power"] },
  ];
  const ROOM_CHIPS = [["control", "CC"], ["meeting", "RR"], ["processing", "WS"], ["hire", "HR"], ["training", "TR"],
                      ["dormitory", "Dorm"], ["manufacture", "Factory"], ["trading", "TP"], ["power", "PP"]];
  const ROOM_NAMES = { control: "Control Center", meeting: "Reception Room", processing: "Workshop", hire: "Office",
                       training: "Training Room", dormitory: "Dormitory", manufacture: "Factory", trading: "Trading Post", power: "Power Plant" };
  const short = (p) => ({ "Battle Record": "EXP", "Pure Gold": "GOLD", "Originium Shard": "SHARD", "Dualchip": "CHIP", "LMD": "LMD", "Orundum": "ORUNDUM" }[p] || p);
  const slotRole = (r, i) => r.type === "training" ? (i === 0 ? "Trainer" : "Trainee") : null;

  // ---------------------------------------------------------------- load / save
  async function load() {
    try {
      const r = await call(() => api("/api/base/plan"));
      if (!r) return;
      plan = r.plan; types = r.room_types; problems = r.problems; sleepInfo = r.sleep;
      if (!touched) pickShift = nextIdx();
      refreshOrder();
      if (!ops.length) {
        const res = await api("/api/base/operators");
        ops = res.operators; effects = res.effects;
      }
      loadErr = "";
    } catch (e) { loadErr = `Couldn't load the base plan: ${e.message}`; }
  }
  $effect(() => { app.tick.base; load(); });

  let saveT;
  function save() {
    clearTimeout(saveT);
    msg = "Saving…";
    saveT = setTimeout(async () => {
      try {
        const res = await fetch("/api/base/plan", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan: $state.snapshot(plan) }) });
        const r = await res.json();
        if (!res.ok) throw new Error(r.detail || "save failed");
        plan = r.plan; problems = r.problems;
        refreshOrder();
        msg = "Saved.";
      } catch (e) { msg = `Not saved: ${e.message}`; }
    }, 400);
  }

  function nextIdx() {
    const c = plan?.state?.current;
    return c == null ? 0 : (c + 1) % plan.shifts.length;
  }
  let orderT;
  function refreshOrder() {
    clearTimeout(orderT);
    orderT = setTimeout(async () => {
      try { order = await api(`/api/base/order?shift=${pickShift || 0}`); }
      catch (e) { order = { error: e.message }; }
    }, 200);
  }

  // hours a shift stays before the next one
  const lenOf = (s) => plan.shift_hours?.[s] ?? plan.interval_hours;

  // summary of where the rotation stands (shown as figures at the top)
  const status = $derived.by(() => {
    if (!plan) return null;
    const st = plan.state;
    const last = Math.max(st.last_switch || 0, st.last_attempt || 0) * 1000;
    const next = new Date(Math.max(last + (st.current == null ? 0 : lenOf(st.current)) * 3600e3, Date.now()));
    return {
      now: st.current == null ? null : plan.shifts[st.current],
      since: st.last_switch ? dayTime(new Date(st.last_switch * 1000)) : "",
      next: plan.shifts[nextIdx()],
      at: plan.auto ? (next.getTime() <= Date.now() + 60000 ? "due now" : dayTime(next)) : null,
    };
  });
  const droneRooms = $derived(plan ? plan.rooms.filter((r) => r.type === "manufacture" || r.type === "trading") : []);
  const nth = (r) => droneRooms.filter((x) => x.type === r.type).indexOf(r) + 1;

  function dupCount(s, cid) {
    let n = 0;
    for (const r of plan.rooms) for (const c of plan.cells[r.id][s]) if (c === cid) n++;
    return n;
  }

  // ---------------------------------------------------------------- actions
  async function post(path, body, after) {
    try { const r = await call(() => api(path, body)); if (r) after?.(r); return r; }
    catch (e) { toast(e.message, "bad"); return null; }
  }
  const run = (shift) => post("/api/base/run", { shift }, (r) => toast(`Queued: base shift ${r.label}`));
  async function markDone() {
    const s = pickShift;
    const at = dayTime(new Date(Date.now() + lenOf(s) * 3600e3));
    if (!await askConfirm({ title: `Mark shift ${plan.shifts[s]} as done?`, icon: "check", ok: "Mark as done",
      text: ["Use this when you've set this shift in the game yourself.",
             `Auto-rotate turns on and does shift ${plan.shifts[(s + 1) % plan.shifts.length]} around ${at}.`] })) return;
    await post("/api/base/mark", { shift: s, auto: true }, (r) => { plan = r.plan; touched = false; pickShift = nextIdx(); msg = r.message; refreshOrder(); });
  }
  const setAuto = (v) => post("/api/base/auto", { auto: v }, (r) => { plan = r.plan; });
  const setRest = (v) => post("/api/base/rest-ops", { rest_ops: v }, (r) => { plan = r.plan; refreshOrder(); });
  const setForm = (v) => post("/api/base/formations", { formations: v }, (r) => { plan = r.plan; problems = r.problems; refreshOrder(); });
  const setDrones = (v) => post("/api/base/drones", { room: v || null }, (r) => { plan = r.plan; refreshOrder(); });
  const setSleep = (on, mins) => post("/api/base/sleep", { sleep_between: on, idle_minutes: mins ?? plan.sleep_idle_minutes },
    (r) => { plan = r.plan; sleepInfo = r.sleep; toast(r.message); });
  const checkForm = () => post("/api/base/formations/check", { shift: pickShift }, (r) => toast(`Checking formations for shift ${plan.shifts[r.shift]} (look only). See the log on Home.`));

  // ---------------------------------------------------------------- grid edits
  function copyRoomUp(r, s) { plan.cells[r.id][s] = [...plan.cells[r.id][s - 1]]; save(); }
  function copyRowUp(s) {
    for (const r of plan.rooms) plan.cells[r.id][s] = [...plan.cells[r.id][s - 1]];
    plan.fiammetta[s] = { ...plan.fiammetta[s - 1] };
    save();
  }

  // ---------------------------------------------------------------- drag & drop (mouse)
  // Press on a face and move: it follows the mouse. Release on another slot to move it there
  // (swaps if someone is there); hold Ctrl when releasing to copy. Uses mouse events, not the
  // browser's drag & drop, because the desktop window (Tauri) takes that over for file drops.
  const SEP = "|";
  let drag = $state(null);            // {ref, cid, x, y, sx, sy, moving}
  let over = $state("");
  let copyMode = $state(false);
  let dragEndedAt = 0;
  const keyOf = (r) => r.fi != null ? `fi${SEP}${r.fi}` : `${r.room}${SEP}${r.shift}${SEP}${r.slot}`;
  const refOf = (k) => { const p = k.split(SEP); return p[0] === "fi" ? { fi: +p[1] } : { room: p[0], shift: +p[1], slot: +p[2] }; };
  const getCell = (r) => r.fi != null ? (plan.fiammetta[r.fi]?.target || null) : plan.cells[r.room][r.shift][r.slot];
  function setCell(r, v) {
    if (r.fi != null) plan.fiammetta[r.fi].target = v;
    else plan.cells[r.room][r.shift][r.slot] = v;
  }
  function keyCopy(e) { copyMode = e.ctrlKey; }
  function pointerDown(e, ref) {
    if (e.button !== 0 || e.pointerType === "touch") return;     // phones: tap to use the picker
    if (e.target.closest("button")) return;                       // the little copy-up button
    const cid = getCell(ref);
    if (!cid) return;
    drag = { ref, cid, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, moving: false };
    addEventListener("pointermove", pointerMove);
    addEventListener("pointerup", pointerUp);
    addEventListener("keydown", keyCopy);
    addEventListener("keyup", keyCopy);
  }
  function pointerMove(e) {
    if (!drag) return;
    drag.x = e.clientX; drag.y = e.clientY; copyMode = e.ctrlKey;
    if (!drag.moving && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) > 6) {
      drag.moving = true;
      document.body.classList.add("dragging-op");
    }
    if (drag.moving) {
      e.preventDefault();
      const el = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-key]");
      over = el && el.dataset.key !== keyOf(drag.ref) ? el.dataset.key : "";
    }
  }
  function pointerUp(e) {
    removeEventListener("pointermove", pointerMove);
    removeEventListener("pointerup", pointerUp);
    removeEventListener("keydown", keyCopy);
    removeEventListener("keyup", keyCopy);
    document.body.classList.remove("dragging-op");
    const d = drag;
    drag = null;
    if (d?.moving) {
      dragEndedAt = performance.now();          // the click that follows must not open the picker
      if (over) {
        const dst = refOf(over);
        const a = getCell(d.ref), b = getCell(dst);
        setCell(dst, a);
        if (!e.ctrlKey) setCell(d.ref, b);
        save();
      }
    }
    over = "";
  }

  // grid size + order panel (remembered on this device)
  const SIZES = { M: 56, L: 68, XL: 82 };
  const savedSize = (localStorage.getItem("ak.baseSize") || "").replace(/"/g, "");
  let size = $state(SIZES[savedSize] ? savedSize : "L");
  let showOrder = $state(localStorage.getItem("ak.baseOrder") !== "0");
  $effect(() => { localStorage.setItem("ak.baseSize", size); localStorage.setItem("ak.baseOrder", showOrder ? "1" : "0"); });

  // ---------------------------------------------------------------- operator picker
  const CLASSES = [["Pioneer", "Vanguard"], ["Warrior", "Guard"], ["Tank", "Defender"], ["Sniper", "Sniper"],
                   ["Caster", "Caster"], ["Medic", "Medic"], ["Support", "Supporter"], ["Special", "Specialist"]];
  const RAR = { 6: "#ff8a3c", 5: "#f2c14e", 4: "#b48cff", 3: "#4c8dff", 2: "#9aa3b2", 1: "#9aa3b2" };
  const PF_DEFAULT = { owned: true, now: false, hideBusy: false, rooms: [], effects: [], stars: [], classes: [], sort: "fit" };
  let pickerEl = $state();
  let pick = $state(null);           // {room, shift, slot} | {fiammetta: shift}
  let q = $state("");
  let pf = $state({ ...PF_DEFAULT, ...JSON.parse(localStorage.getItem("ak.pickerFilters") || "{}") });
  $effect(() => { localStorage.setItem("ak.pickerFilters", JSON.stringify(pf)); });

  function openPicker(p) {
    if (performance.now() - dragEndedAt < 300) return;
    pick = p; q = "";
    pickerEl.showModal();
    setTimeout(() => pickerEl.querySelector("input[type=search]")?.focus(), 30);
  }
  const pickShiftIdx = $derived(pick ? (pick.fiammetta ?? pick.shift) : 0);
  const pickRoom = $derived(pick?.room && plan ? plan.rooms.find((x) => x.id === pick.room) : null);
  const here = $derived(pickRoom?.type || null);
  const current = $derived(pick && plan ? (pick.fiammetta != null ? plan.fiammetta[pick.fiammetta]?.target : plan.cells[pick.room][pick.shift][pick.slot]) : null);
  // who already works somewhere this shift (and where)
  const busyWhere = $derived.by(() => {
    const m = new Map();
    if (!pick || !plan) return m;
    for (const r of plan.rooms) plan.cells[r.id][pickShiftIdx].forEach((c, i) => {
      if (c && !(r.id === pick.room && i === pick.slot)) m.set(c, r.label);
    });
    return m;
  });
  const activeCount = $derived(pf.rooms.length + pf.effects.length + pf.stars.length + pf.classes.length + (pf.now ? 1 : 0) + (pf.hideBusy ? 1 : 0));
  const filtered = $derived.by(() => {
    const qq = q.trim().toLowerCase();
    const rk = pf.now ? "rooms_now" : "rooms", ek = pf.now ? "effects_now" : "effects";
    return ops.filter((o) => (!pf.owned || o.owned) && (!qq || o.name.toLowerCase().includes(qq))
      && (!pf.hideBusy || !busyWhere.has(o.id))
      && (!pf.rooms.length || o[rk].some((r) => pf.rooms.includes(r)))
      && (!pf.effects.length || pf.effects.every((e) => o[ek].includes(e)))
      && (!pf.stars.length || pf.stars.includes(o.stars))
      && (!pf.classes.length || pf.classes.includes(o.class)));
  });
  const fits = (o) => here && (pf.now ? o.rooms_now : o.rooms).includes(here);
  const sorted = $derived.by(() => {
    const byName = (a, b) => a.name.localeCompare(b.name);
    const list = [...filtered];
    if (pf.sort === "name") return list.sort(byName);
    if (pf.sort === "rarity") return list.sort((a, b) => b.stars - a.stars || byName(a, b));
    return list.sort((a, b) => (fits(b) - fits(a)) || b.stars - a.stars || byName(a, b));
  });
  const groups = $derived(pf.sort === "fit" && here
    ? [{ title: `Base skill for ${ROOM_NAMES[here]}`, list: sorted.filter(fits) }, { title: "Everyone else", list: sorted.filter((o) => !fits(o)) }]
    : [{ title: "", list: sorted }]);
  const toggleIn = (arr, v) => arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v];
  function setPick(id) {
    if (pick.fiammetta != null) plan.fiammetta[pick.fiammetta].target = id;
    else plan.cells[pick.room][pick.shift][pick.slot] = id;
    pickerEl.close();
    save();
  }

  // ---------------------------------------------------------------- room editor
  let roomsEl = $state();
  let addType = $state("control");
  function roomEdit(r, k, v) {
    if (k === "slots") {
      r.slots = Math.max(1, Math.min(types[r.type].max_slots, +v || 1));
      plan.cells[r.id] = plan.cells[r.id].map((row) => [...row, ...Array(5).fill(null)].slice(0, r.slots));
    } else r[k] = v;
    save();
  }
  function moveRoom(i, d) {
    const j = i + d;
    if (j < 0 || j >= plan.rooms.length) return;
    [plan.rooms[i], plan.rooms[j]] = [plan.rooms[j], plan.rooms[i]];
    save();
  }
  async function delRoom(i) {
    if (!await askConfirm({ title: `Remove ${plan.rooms[i].label}?`, danger: true, ok: "Remove",
      text: "The room and its operators are taken out of every shift in the plan. Nothing changes in the game." })) return;
    delete plan.cells[plan.rooms[i].id];
    plan.rooms.splice(i, 1);
    save();
  }
  // a click on the dimmed area around a window closes it (press and release both outside,
  // so dragging from inside the window to outside doesn't close it)
  let downOutside = false;
  const outside = (e, el) => {
    const r = el.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  function downAt(e) { downOutside = outside(e, e.currentTarget); }
  function closeIfOutside(e, el) {
    if (downOutside && outside(e, el)) el.close();
    downOutside = false;
  }

  function addRoom() {
    const t = addType, id = `${t}-${Date.now().toString(36)}`;
    plan.rooms.push({ id, type: t, label: types[t].label, slots: types[t].max_slots, skip: false, product: types[t].products?.[0] });
    plan.cells[id] = plan.shifts.map(() => Array(types[t].max_slots).fill(null));
    save();
  }
  function setShiftCount(v) {
    const n = Math.max(1, Math.min(12, +v || 1));
    plan.shift_hours = Array.from({ length: n }, (_, i) => plan.shift_hours?.[i] ?? plan.interval_hours);
    plan.shifts = Array.from({ length: n }, (_, i) => String(i + 1));
    for (const r of plan.rooms) plan.cells[r.id] = plan.shifts.map((_, s) => plan.cells[r.id][s] ?? Array(r.slots).fill(null));
    plan.fiammetta = plan.shifts.map((_, s) => plan.fiammetta[s] ?? { target: null, order: "pre" });
    save();
  }
  function setLength(i, v) {
    const h = Math.max(1, Math.min(72, +v || plan.interval_hours));
    plan.shift_hours = plan.shifts.map((_, s) => (s === i ? h : lenOf(s)));
    save();
  }
  async function resetPlan() {
    if (!await askConfirm({ title: "Reset the base plan?", danger: true, ok: "Reset",
      text: "The rooms go back to the default list and every shift is emptied. Nothing changes in the game." })) return;
    const r = await post("/api/base/reset", {});
    if (r) { plan = r.plan; problems = []; refreshOrder(); }
  }
</script>

{#if loadErr}
  <div class="card"><p class="note bad">{loadErr}</p></div>
{:else if !plan}
  <p class="muted">Loading the base plan…</p>
{:else}
<div class="base" use:skillHover={{ nameOf }}>
  <!-- ============================== toolbar -->
  <section class="card bar">
    <div class="bar-top">
      <div class="figs">
        <div class="fig"><span class="label">On now</span>
          <b>{status.now != null ? `Shift ${status.now}` : "No shift yet"}</b>
          <span class="muted small">{status.now != null ? `since ${status.since}` : "Run next shift starts with the first row"}</span></div>
        <div class="fig"><span class="label">Next</span>
          <b>Shift {status.next}</b>
          {#if status.at}<span class="muted small">{status.at === "due now" ? "due now" : `at ${status.at}`}</span>
          {:else}<span class="status-chip warn"><Icon name="alert" size={12} /> Auto-rotate off, won't run by itself</span>{/if}</div>
        {#if plan.sleep_between && plan.auto && sleepInfo?.next_wake}
          <div class="fig"><span class="label">PC wakes</span>
            <b>{dayTime(new Date(sleepInfo.next_wake * 1000))}</b>
            <span class="muted small">then sleeps again if unused</span></div>
        {/if}
      </div>
      <span class="muted small msg">{msg}</span>
    </div>
    <div class="row wrap">
      <button class="btn primary" onclick={() => run(null)}><Icon name="play" size={14} /> Run next shift</button>
      <select bind:value={pickShift} onchange={() => { touched = true; refreshOrder(); }} aria-label="Pick a shift">
        {#each plan.shifts as l, i}<option value={i}>Shift {l}{i === nextIdx() ? " (next)" : ""}</option>{/each}
      </select>
      <button class="btn" onclick={() => run(pickShift)}>Run this shift</button>
      <button class="btn" onclick={markDone} title="You set this shift in the game yourself: mark it done, auto-rotate continues from the next one">Mark as done <Icon name="check" size={14} /></button>
      <span class="grow"></span>
      <div class="seg" role="radiogroup" aria-label="Grid size">
        {#each Object.keys(SIZES) as k}<button role="radio" aria-checked={size === k} class:on={size === k} onclick={() => (size = k)}>{k}</button>{/each}
      </div>
      <button class="btn" onclick={() => (showOrder = !showOrder)} title="Show or hide the 'What will happen' list">{showOrder ? "Hide" : "Show"} order</button>
      <button class="btn" onclick={() => roomsEl.showModal()}>Edit rooms</button>
    </div>
    <div class="groups">
    <div class="group">
      <span class="label">Schedule</span>
      <label class="switch"><input type="checkbox" checked={plan.auto} onchange={(e) => setAuto(e.currentTarget.checked)} /> Auto-rotate</label>
      <button class="btn sm ghost" title="Change how long each shift lasts"
              onclick={() => { roomsEl.showModal(); roomsEl.querySelector(".lengths")?.scrollIntoView({ block: "center" }); }}>
        Shifts: {plan.shift_hours?.map((h) => h + " h").join(" / ")}</button>
      <label class="switch" title="Windows wakes the PC for each shift; afterwards it goes back to sleep - only if the app woke it and nobody has used the mouse/keyboard for a while. Never while you're on the PC.">
        <input type="checkbox" checked={!!plan.sleep_between} onchange={(e) => setSleep(e.currentTarget.checked)} /> Sleep between shifts</label>
      {#if plan.sleep_between}
        <label class="row small" title="Only go back to sleep if nobody touched the mouse or keyboard for this long">after
          <input type="number" min="1" max="120" value={plan.sleep_idle_minutes} style="width:54px"
                 onchange={(e) => setSleep(true, parseInt(e.currentTarget.value, 10) || 10)} /> min idle</label>
      {/if}
    </div>
    <div class="group">
      <span class="label">How shifts run</span>
      <label class="switch" title="When an automatic run finishes (auto-farm or a base shift) and nothing else is queued, close MuMu entirely. Not after jobs you start yourself."><input type="checkbox" checked={app.settings.close_emulator_after_auto !== false} onchange={(e) => saveSettings({ close_emulator_after_auto: e.currentTarget.checked })} /> Close MuMu afterwards</label>
      <label class="switch" title="Tap the game's Rest Ops button to fill the dorms instead of placing operators one by one"><input type="checkbox" checked={plan.rest_ops !== false} onchange={(e) => setRest(e.currentTarget.checked)} /> Rest Ops for dorms</label>
      <label class="switch" title="Switch work rooms with your saved in-game formations (shift 1 = Formation 1 …): one tap per room"><input type="checkbox" checked={!!plan.formations} onchange={(e) => setForm(e.currentTarget.checked)} /> In-game formations</label>
      {#if plan.formations}<button class="btn sm" onclick={checkForm} title="Opens the formation screen and reports what it would tap. Swaps nothing.">Check (look only)</button>{/if}
      <label class="row" title="Each shift MAA uses all drones on this room. Shard factories are restocked first.">Drones
        <select value={plan.drones_room || ""} onchange={(e) => setDrones(e.currentTarget.value)} aria-label="Room to use drones on">
          <option value="">Off</option>
          {#each droneRooms as r}<option value={r.id}>{r.type === "manufacture" ? "Factory" : "Trading Post"} {nth(r)} · {r.label}{r.product ? ` · ${r.product}` : ""}</option>{/each}
        </select></label>
    </div>
    </div>
    {#if plan.sleep_between}
      {#if sleepInfo?.wake_timers === false}
        <p class="note warn small">Windows has <b>wake timers turned off</b> (or set to "Important only"), so it can't wake the PC for shifts. Turn on
          Control Panel → Power Options → Change plan settings → Advanced → Sleep → <b>Allow wake timers: Enable</b>.</p>
      {:else if !plan.auto}
        <p class="note info small">Turn on auto-rotate so the app knows when to wake the PC.</p>
      {/if}
    {/if}
    {#if problems.length}
      <ul class="problems">{#each problems.slice(0, 6) as p}<li>{p}</li>{/each}{#if problems.length > 6}<li>…and {problems.length - 6} more</li>{/if}</ul>
    {/if}
  </section>

  <div class="layout" class:noorder={!showOrder} style="--slot: {SIZES[size]}px">
    <!-- ============================== grids -->
    <div class="grids">
      {#each BLOCKS as b}
        {@const rooms = plan.rooms.filter((r) => b.types.includes(r.type))}
        {#if rooms.length || b.fiammetta}
          <section class="card block">
            <div class="card-head"><h3>{b.title}</h3><span class="muted small">Click a slot to pick · drag a face to move it (hold Ctrl to copy) · empty = skipped</span></div>
            <div class="scroll">
              <table class="rota">
                <thead><tr><th class="sh"></th>
                  {#each rooms as r}
                    <th colspan={r.slots} class="rh t-{r.type}" class:skip={r.skip} title="{r.label}{r.product ? ' · ' + r.product : ''}{r.skip ? ' · skipped' : ''}">
                      <span>{r.label}</span>
                      {#if r.type === "training"}<small class="trsub"><span>TRAINER</span><span>TRAINEE</span></small>
                      {:else if r.type === "dormitory" && plan.rest_ops !== false}<small>REST OPS</small>
                      {:else if r.product}<small>{short(r.product)}</small>{/if}
                    </th>
                  {/each}
                  {#if b.fiammetta}<th class="rh t-fiammetta">FIAMMETTA<small>target</small></th>{/if}
                </tr></thead>
                <tbody>
                  {#each plan.shifts as label, s}
                    <tr class:current={plan.state.current === s}>
                      <th class="sh"><span>{label}</span>
                        {#if plan.formations}<small class="fno">{s < 3 ? "F" + (s + 1) : "no F"}</small>{/if}
                        {#if s > 0}<button class="copy" onclick={() => copyRowUp(s)} title="Copy the row above into this shift">⧉</button>{/if}
                      </th>
                      {#each rooms as r}
                        {#each plan.cells[r.id][s] as cid, i}
                          {@const role = slotRole(r, i)}
                          {@const ref = { room: r.id, shift: s, slot: i }}
                          <td class="slot t-{r.type}" class:skip={r.skip} class:dup={cid && dupCount(s, cid) > 1} class:has={!!cid}
                              class:over={over === keyOf(ref)} class:copy={over === keyOf(ref) && copyMode}
                              class:dragging={drag?.moving && keyOf(drag.ref) === keyOf(ref)}
                              data-key={keyOf(ref)} onpointerdown={(e) => pointerDown(e, ref)}
                              data-cid={drag ? undefined : cid || undefined} onclick={() => openPicker(ref)}
                              title={cid ? undefined : `${role ? role + " – " : ""}Empty – click to pick`}>
                            {#if cid}<img src={avatar(cid)} alt={nameOf(cid)} loading="lazy" draggable="false" />
                            {:else if role}<span class="role-empty">{role}</span>
                            {:else}<span class="plus">+</span>{/if}
                            {#if role}<span class="role-tag" class:trainee={role === "Trainee"}>{role.toUpperCase()}</span>{/if}
                            {#if i === 0 && s > 0}<button class="room-up" onclick={(e) => { e.stopPropagation(); copyRoomUp(r, s); }} title="Copy {r.label} from the shift above">⧉</button>{/if}
                          </td>
                        {/each}
                      {/each}
                      {#if b.fiammetta}
                        {@const f = plan.fiammetta[s] || {}}
                        {@const fref = { fi: s }}
                        <td class="slot t-fiammetta fi" data-cid={drag ? undefined : f.target || undefined} onclick={() => openPicker({ fiammetta: s })}
                            class:has={!!f.target} class:over={over === keyOf(fref)} class:dragging={drag?.moving && keyOf(drag.ref) === keyOf(fref)}
                            data-key={keyOf(fref)} onpointerdown={(e) => pointerDown(e, fref)}
                            title={f.target ? undefined : "No Fiammetta swap this shift – click to pick a target"}>
                          {#if f.target}<img src={avatar(f.target)} alt="" draggable="false" /><span class="order">{f.order === "post" ? "after" : "before"}</span>
                          {:else}<span class="plus">+</span>{/if}
                        </td>
                      {/if}
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          </section>
        {/if}
      {/each}
    </div>

    <!-- ============================== order -->
    {#if showOrder}
    <aside class="card order">
      <div class="card-head">
        <h2>What will happen · shift {order?.label ?? "–"}</h2>
        {#if order?.minutes}<span class="muted small">≈ {Math.max(1, Math.round(order.minutes))} min</span>{/if}
      </div>
      {#if order?.error}<p class="note bad">{order.error}</p>
      {:else if order}
        {@const nums = (() => { let n = 0; return order.steps.map((s) => (s.kind === "skip" ? "–" : ++n)); })()}
        <ol class="steps">
          {#each order.steps as st, k}
            <li class="ord {st.kind}" class:dim={st.kind === "skip"}>
              <span class="n">{nums[k]}</span>
              {#if st.room}<span class="sk-room t-{st.room}">{st.label || ROOM_NAMES[st.room]}{st.total > 1 ? ` ${st.num}/${st.total}` : ""}</span>{/if}
              <span class="t">{st.title}{#if st.ops.length}<small>{st.ops.map(nameOf).join(", ")}</small>{/if}</span>
              <span class="faces">{#each st.ops as c}<img src={avatar(c)} alt={nameOf(c)} data-cid={c} loading="lazy" />{/each}</span>
            </li>
          {/each}
        </ol>
      {/if}
    </aside>
    {/if}
  </div>
</div>
{/if}

<!-- ============================== drag ghost -->
{#if drag?.moving}
  <div class="drag-ghost" style="left: {drag.x}px; top: {drag.y}px">
    <img src={avatar(drag.cid)} alt="" />
    <span>{copyMode ? "Copy" : "Move"}</span>
  </div>
{/if}

<!-- ============================== operator picker -->
<dialog bind:this={pickerEl} class="picker" use:skillHover={{ nameOf }} onpointerdown={downAt} onclick={(e) => closeIfOutside(e, pickerEl)}>
  {#if pick && plan}
    <header class="ph">
      <div class="pt">
        {#if pick.fiammetta != null}
          <span class="sk-room t-fiammetta">FIAMMETTA</span><b>Target</b>
        {:else}
          <span class="sk-room t-{pickRoom.type}">{pickRoom.label}</span>
          <b>{slotRole(pickRoom, pick.slot) || `Slot ${pick.slot + 1}`}</b>
        {/if}
        <span class="muted">· shift {plan.shifts[pickShiftIdx]}</span>
      </div>
      {#if current}
        <div class="curop">
          <img src={avatar(current)} alt="" data-cid={current} />
          <span>Now: <b>{nameOf(current)}</b></span>
          <button class="btn sm" onclick={() => setPick(null)}>Remove</button>
        </div>
      {/if}
      <button class="btn ghost icon" onclick={() => pickerEl.close()} aria-label="Close"><Icon name="x" /></button>
    </header>

    <div class="pbody">
      <aside class="pfil">
        <div class="fsec">
          <label class="switch"><input type="checkbox" bind:checked={pf.owned} /> Owned only</label>
          <label class="switch" title="Uses your operator scan: only skills they've unlocked"><input type="checkbox" bind:checked={pf.now} /> Skills they have now</label>
          <label class="switch"><input type="checkbox" bind:checked={pf.hideBusy} /> Hide busy this shift</label>
        </div>
        <div class="fsec">
          <p class="sub">Base skill room</p>
          <div class="fchips">
            {#each ROOM_CHIPS as [t, label]}
              <button class="fchip t-{t}" class:on={pf.rooms.includes(t)} class:here={t === here}
                      title={t === here ? "This slot's room" : ROOM_NAMES[t]} onclick={() => (pf.rooms = toggleIn(pf.rooms, t))}>{label}</button>
            {/each}
          </div>
        </div>
        <div class="fsec">
          <p class="sub">Effect</p>
          <div class="fchips">
            {#each effects as e}
              <button class="fchip eff" class:on={pf.effects.includes(e.key)} onclick={() => (pf.effects = toggleIn(pf.effects, e.key))}>{e.label}</button>
            {/each}
          </div>
        </div>
        <div class="fsec">
          <p class="sub">Rarity</p>
          <div class="fchips">
            {#each [6, 5, 4, 3, 2, 1] as n}
              <button class="fchip rar" style="--rar: {RAR[n]}" class:on={pf.stars.includes(n)} onclick={() => (pf.stars = toggleIn(pf.stars, n))}>{n}★</button>
            {/each}
          </div>
        </div>
        <div class="fsec">
          <p class="sub">Class</p>
          <div class="fchips">
            {#each CLASSES as [k, label]}
              <button class="fchip eff" class:on={pf.classes.includes(k)} onclick={() => (pf.classes = toggleIn(pf.classes, k))}>{label}</button>
            {/each}
          </div>
        </div>
        <button class="btn sm" disabled={!activeCount} onclick={() => (pf = { ...PF_DEFAULT, owned: pf.owned, sort: pf.sort })}>Clear filters{activeCount ? ` (${activeCount})` : ""}</button>
      </aside>

      <section class="pmain">
        <div class="psearch">
          <input type="search" placeholder="Search operators…" bind:value={q} aria-label="Search operators"
                 onkeydown={(e) => { if (e.key === "Enter" && sorted[0]) setPick(groups.find((g) => g.list.length)?.list[0].id); }} />
          <select bind:value={pf.sort} aria-label="Sort">
            <option value="fit">Best for this room</option>
            <option value="rarity">Rarity</option>
            <option value="name">Name</option>
          </select>
          <span class="muted small">{filtered.length}</span>
        </div>
        <div class="pgrid">
          {#each groups as g}
            {#if g.title && g.list.length}<p class="ghead">{g.title} <span class="muted">{g.list.length}</span></p>{/if}
            {#each g.list.slice(0, 300) as o (o.id)}
              <button class="pk" class:busy={busyWhere.has(o.id)} class:cur={o.id === current} class:nomaa={!o.maa}
                      style="--rar: {RAR[o.stars]}" data-cid={o.id} onclick={() => setPick(o.id)} aria-label={o.name}>
                <span class="av"><img src={avatar(o.id)} alt="" loading="lazy" /></span>
                <span class="nm">{o.name}</span>
                <span class="meta">
                  <span class="st">{o.stars}★</span>
                  {#each (pf.now ? o.rooms_now : o.rooms).slice(0, 4) as rm}<i class="rd t-{rm}" title={ROOM_NAMES[rm]}></i>{/each}
                </span>
                {#if busyWhere.has(o.id)}<span class="where">in {busyWhere.get(o.id)}</span>{/if}
                {#if o.id === current}<span class="where now">here now</span>{/if}
              </button>
            {/each}
          {/each}
          {#if !filtered.length}
            {#if !ops.length}
              <p class="empty muted">The operator list hasn't loaded. MAA's data may still be downloading; try again in a minute.</p>
            {:else if pf.owned && !ops.some((o) => o.owned)}
              <div class="empty scan">
                <p><b>Your operators haven't been scanned yet</b>, so the app doesn't know who you own.</p>
                <p class="muted">"Scan depot & operators" opens the game and reads your operator list (takes about a minute).</p>
                <div class="row wrap">
                  <button class="btn primary sm" onclick={() => { startJob({ kind: "scan" }); pickerEl.close(); }}><Icon name="refresh" size={13} /> Scan my operators</button>
                  <button class="btn sm" onclick={() => (pf = { ...pf, owned: false })}>Show all operators for now</button>
                </div>
              </div>
            {:else}
              <p class="empty muted">No operator matches. Try clearing a filter.</p>
            {/if}
          {/if}
        </div>
      </section>
    </div>

    <footer class="pfoot">
      {#if pick.fiammetta != null}
        <label class="row small">Swap <select bind:value={plan.fiammetta[pick.fiammetta].order} onchange={save}><option value="pre">before</option><option value="post">after</option></select> the shift change</label>
      {:else}
        <span class="muted small">Enter picks the first one · hover a face for its base skills · faded = working in another room this shift</span>
      {/if}
      <span class="grow"></span>
      <button class="btn" onclick={() => setPick(null)}>Empty this slot</button>
    </footer>
  {/if}
</dialog>

<!-- ============================== room editor -->
<dialog bind:this={roomsEl} class="rooms" onpointerdown={downAt} onclick={(e) => closeIfOutside(e, roomsEl)}>
  {#if plan}
    <div class="card-head"><h2>Rooms</h2><button class="btn ghost icon" onclick={() => roomsEl.close()} aria-label="Close"><Icon name="x" /></button></div>
    <p class="muted small">Same order as in the game (left to right). "Skip" = MAA never touches that room.</p>
    <table class="plain">
      <thead><tr><th>Label</th><th>Type</th><th>Slots</th><th>Product</th><th>Skip</th><th></th></tr></thead>
      <tbody>
        {#each plan.rooms as r, i (r.id)}
          <tr>
            <td><input value={r.label} onchange={(e) => roomEdit(r, "label", e.currentTarget.value)} style="width:120px" /></td>
            <td>{types[r.type]?.label} <span class="muted small">{r.type}</span></td>
            <td><input type="number" min="1" max={types[r.type]?.max_slots} value={r.slots} onchange={(e) => roomEdit(r, "slots", e.currentTarget.value)} style="width:56px" /></td>
            <td>{#if types[r.type]?.products}<select value={r.product} onchange={(e) => roomEdit(r, "product", e.currentTarget.value)}>{#each types[r.type].products as p}<option>{p}</option>{/each}</select>{:else}–{/if}</td>
            <td><input type="checkbox" checked={r.skip} onchange={(e) => roomEdit(r, "skip", e.currentTarget.checked)} /></td>
            <td class="nowrap">
              <button class="btn sm ghost" onclick={() => moveRoom(i, -1)} title="Move up"><Icon name="up" size={13} /></button>
              <button class="btn sm ghost" onclick={() => moveRoom(i, 1)} title="Move down"><Icon name="down" size={13} /></button>
              <button class="btn sm ghost" onclick={() => delRoom(i)} title="Remove"><Icon name="x" size={13} /></button>
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    <div class="row wrap" style="margin-top:10px">
      <select bind:value={addType}>{#each Object.entries(types) as [t, v]}<option value={t}>{v.label} ({t})</option>{/each}</select>
      <button class="btn" onclick={addRoom}>Add room</button>
      <span class="grow"></span>
      <label class="row small">Shifts <input type="number" min="1" max="12" value={plan.shifts.length} onchange={(e) => setShiftCount(e.currentTarget.value)} style="width:56px" /></label>
      <button class="btn danger" onclick={resetPlan}>Reset</button>
    </div>
    <div class="lengths">
      <span class="label">How long each shift lasts</span>
      <div class="row wrap">
        {#each plan.shifts as s, i}
          <label class="row small">Shift {s}
            <input type="number" min="1" max="72" value={lenOf(i)} onchange={(e) => setLength(i, e.currentTarget.value)} style="width:56px" /> h</label>
        {/each}
      </div>
      <p class="muted small">Auto-rotate switches to the next shift when the current one's time is up. One full cycle: {plan.shifts.reduce((a, _, i) => a + lenOf(i), 0)} h.</p>
    </div>
  {/if}
</dialog>

<style>
  .base { display: flex; flex-direction: column; gap: var(--gap); }
  .bar { gap: 9px; }
  .bar-top { display: flex; align-items: center; gap: 10px; }
  .figs { display: flex; flex-wrap: wrap; gap: 8px 32px; flex: 1; }
  .fig { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
  .fig .label, .group .label { font-size: 10.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
  .fig b { font-size: 18px; font-weight: 650; }
  .lengths { display: flex; flex-direction: column; gap: 6px; margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--line); }
  .lengths .label { font-size: 10.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
  .msg { align-self: flex-end; }
  .status-chip { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 650;
    border: 1px solid var(--line); }
  .status-chip.warn { background: color-mix(in srgb, var(--meter-warn) 16%, transparent); border-color: color-mix(in srgb, var(--meter-warn) 35%, transparent); }
  .status-chip.warn :global(svg) { color: var(--meter-warn); }
  .groups { display: flex; flex-wrap: wrap; gap: 10px 28px; }
  .group { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; padding-left: 12px; border-left: 2px solid var(--line); }
  .group .label { flex-basis: 100%; }
  .switches { gap: 8px 18px; padding-top: 2px; }
  .seg { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); }
  .seg button { border: 0; background: transparent; color: var(--muted); font: inherit; font-weight: 700; font-size: 12px; padding: 4px 10px; border-radius: 7px; cursor: pointer; }
  .seg button.on { background: var(--accent); color: var(--accent-ink); }
  .problems { margin: 0; padding-left: 18px; color: var(--warn); font-size: 12.5px; }

  .layout { display: grid; grid-template-columns: minmax(0, 1fr) 330px; gap: var(--gap); align-items: start; }
  .layout.noorder { grid-template-columns: minmax(0, 1fr); }
  @media (max-width: 1250px) { .layout { grid-template-columns: 1fr; } }
  .grids { display: flex; flex-direction: column; gap: var(--gap); min-width: 0; }
  .scroll { overflow-x: auto; padding-bottom: 4px; }
  .order { position: sticky; top: 0; max-height: calc(100vh - 90px); overflow: auto; }

  .rota { border-collapse: separate; border-spacing: 2px; }
  .rota th.sh { position: sticky; left: 0; z-index: 2; background: var(--solid); border-radius: 6px; min-width: 50px; font-size: 13px; text-align: center; padding: 0 4px; z-index: 4; }
  .rota th.sh span { display: block; font-weight: 750; }
  .rota tr.current th.sh span { color: var(--accent); }
  .rota tr.current th.sh span::after { content: " ◀"; font-size: 9px; }
  .fno { display: block; font-size: 9.5px; font-weight: 700; color: var(--addon); }
  .copy { background: none; border: 0; color: var(--muted); cursor: pointer; font-size: 12px; padding: 0; }
  .copy:hover { color: var(--text); }
  .rh { font-size: calc(var(--slot) * .17); font-weight: 800; letter-spacing: .04em; color: #141414; padding: 3px 6px; border-radius: 6px 6px 0 0;
    white-space: nowrap; text-align: center; background: var(--rc); }
  .rh small { display: block; font-size: calc(var(--slot) * .14); font-weight: 700; opacity: .7; }
  .rh.skip { opacity: .45; text-decoration: line-through; }
  .trsub { display: flex !important; justify-content: space-around; gap: 4px; }
  .slot { width: var(--slot); min-width: var(--slot); height: var(--slot); padding: 0; border-radius: 8px; cursor: pointer; text-align: center; vertical-align: middle;
    background: color-mix(in srgb, var(--rc) 26%, var(--glass-2)); position: relative; overflow: hidden; transition: transform .1s, opacity .1s; }
  .slot img { width: var(--slot); height: var(--slot); object-fit: cover; display: block; }
  .slot .plus { color: color-mix(in srgb, var(--rc) 70%, var(--muted)); font-size: calc(var(--slot) * .34); }
  .slot:hover { outline: 2px solid var(--rc); outline-offset: -2px; }
  .slot.dragging { opacity: .35; }
  .slot.over { outline: 3px solid var(--accent); outline-offset: -3px; transform: scale(1.06); z-index: 3; }
  .slot.over.copy { outline-style: dashed; }
  .slot.skip { opacity: .4; }
  .slot.dup { outline: 2px solid var(--bad); outline-offset: -2px; }
  .role-tag { position: absolute; left: 0; right: 0; top: 0; font-size: 8px; font-weight: 800; letter-spacing: .05em; background: rgba(0,0,0,.55); color: #fff; line-height: 12px; }
  .role-tag.trainee { background: rgba(60, 20, 10, .65); }
  .role-empty { display: block; padding-top: 12px; font-size: 10px; font-weight: 700; color: color-mix(in srgb, var(--rc) 75%, var(--text)); }
  .room-up { position: absolute; left: 2px; bottom: 2px; width: 20px; height: 20px; padding: 0; border: 0; border-radius: 5px; font-size: 11px;
    line-height: 18px; cursor: pointer; background: rgba(10,12,15,.7); color: #fff; opacity: .3; }
  .rota tr:hover .room-up { opacity: .8; }
  .room-up:hover { opacity: 1; background: var(--accent); color: var(--accent-ink); }
  .fi .order { position: absolute; left: 0; right: 0; bottom: 0; font-size: 9px; font-weight: 800; background: rgba(0,0,0,.6); color: #fff; }

  .steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 3px; }
  .ord { display: flex; align-items: center; gap: 8px; padding: 5px 8px; background: var(--glass-2); border-radius: 9px; font-size: 12px; min-height: 34px; }
  .ord.dim { opacity: .45; background: transparent; border: 1px dashed var(--line); }
  .ord.fiammetta { box-shadow: inset 3px 0 0 #ff8f73; }
  .ord.restops, .ord.formation, .ord.formations { box-shadow: inset 3px 0 0 var(--addon); }
  .ord.drones, .ord.restock { box-shadow: inset 3px 0 0 var(--maa); }
  .n { width: 20px; height: 20px; flex: none; border-radius: 50%; display: grid; place-items: center; font-size: 10.5px; font-weight: 800; background: var(--field); }
  .t { flex: 1; min-width: 0; }
  .t small { display: block; color: var(--muted); font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .faces { display: flex; gap: 2px; flex: none; }
  .faces img { width: 26px; height: 26px; border-radius: 6px; object-fit: cover; }

  /* drag */
  .slot.has { cursor: grab; user-select: none; touch-action: auto; }
  .slot img { -webkit-user-drag: none; user-select: none; pointer-events: none; }
  .drag-ghost { position: fixed; z-index: 3000; pointer-events: none; transform: translate(-50%, -60%) rotate(-4deg);
    display: flex; flex-direction: column; align-items: center; gap: 3px; }
  .drag-ghost img { width: 64px; height: 64px; border-radius: 10px; box-shadow: 0 12px 28px rgba(0,0,0,.5); outline: 2px solid var(--accent); }
  .drag-ghost span { font-size: 10.5px; font-weight: 800; padding: 1px 7px; border-radius: 6px; background: var(--accent); color: var(--accent-ink); }
  :global(body.dragging-op), :global(body.dragging-op *) { cursor: grabbing !important; }
  :global(body.dragging-op .skill-card) { display: none !important; }

  /* picker */
  .picker { width: min(1100px, 96vw); height: min(800px, 92vh); padding: 0; overflow: hidden; }
  .picker[open] { display: flex; flex-direction: column; }
  .ph { display: flex; align-items: center; gap: 14px; padding: 12px 14px; border-bottom: 1px solid var(--line); }
  .pt { display: flex; align-items: center; gap: 8px; font-size: 15px; flex: 1; min-width: 0; }
  .pt .sk-room { font-size: 11px; padding: 2px 8px; }
  .curop { display: flex; align-items: center; gap: 8px; padding: 3px 4px 3px 3px; border-radius: 10px; background: var(--glass-2); border: 1px solid var(--line); font-size: 12.5px; }
  .curop img { width: 30px; height: 30px; border-radius: 7px; }
  .pbody { flex: 1; min-height: 0; display: grid; grid-template-columns: 236px 1fr; }
  .pfil { border-right: 1px solid var(--line); padding: 12px; overflow: auto; display: flex; flex-direction: column; gap: 14px; background: color-mix(in srgb, var(--glass-2) 50%, transparent); }
  .fsec { display: flex; flex-direction: column; gap: 7px; }
  .fsec .switch { font-size: 12.5px; }
  .fchips { display: flex; flex-wrap: wrap; gap: 5px; }
  .fchip { border: 1px solid var(--line); background: var(--glass-2); color: var(--text); font: inherit; font-size: 11.5px; font-weight: 650;
    padding: 3px 9px; border-radius: 999px; cursor: pointer; transition: background .12s, border-color .12s; }
  .fchip:hover { border-color: var(--line-2); }
  .fchip[class*="t-"] { border-color: color-mix(in srgb, var(--rc) 55%, var(--line)); }
  .fchip[class*="t-"].here { box-shadow: 0 0 0 2px color-mix(in srgb, var(--rc) 45%, transparent); }
  .fchip.on[class*="t-"] { background: var(--rc); color: #141414; }
  .fchip.eff.on { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }
  .fchip.rar { color: var(--rar); border-color: color-mix(in srgb, var(--rar) 50%, var(--line)); }
  .fchip.rar.on { background: var(--rar); color: #141414; }
  .pmain { display: flex; flex-direction: column; min-height: 0; min-width: 0; }
  .psearch { display: flex; gap: 8px; align-items: center; padding: 12px 14px 8px; }
  .psearch input { flex: 1; min-height: 38px; font-size: 14px; }
  .pgrid { flex: 1; overflow: auto; padding: 4px 14px 14px; display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 7px; align-content: start; }
  .ghead { grid-column: 1 / -1; font-size: 11px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--text); margin: 6px 0 0; }
  .empty { grid-column: 1 / -1; padding: 30px; text-align: center; }
  .empty.scan { display: flex; flex-direction: column; align-items: center; gap: 8px; }
  .empty.scan p { margin: 0; max-width: 460px; }
  .pk { position: relative; display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 7px 4px 6px; border-radius: 11px; cursor: pointer;
    background: var(--glass-2); border: 1px solid var(--line); color: var(--text); font: inherit; transition: transform .08s, border-color .12s; }
  .pk:hover { border-color: var(--accent); transform: translateY(-1px); }
  .pk .av { width: 60px; height: 60px; border-radius: 10px; overflow: hidden; box-shadow: inset 0 -3px 0 var(--rar); background: var(--field); }
  .pk img { width: 60px; height: 60px; object-fit: cover; display: block; }
  .pk .nm { font-size: 11.5px; font-weight: 600; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pk .meta { display: flex; align-items: center; gap: 3px; height: 12px; }
  .pk .st { font-size: 10px; font-weight: 800; color: var(--rar); margin-right: 2px; }
  .rd { width: 8px; height: 8px; border-radius: 50%; background: var(--rc); display: inline-block; }
  .pk .where { position: absolute; top: 4px; right: 4px; font-size: 9px; font-weight: 800; padding: 0 5px; border-radius: 5px;
    background: rgba(10, 12, 15, .75); color: #fff; max-width: 70%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pk .where.now { background: var(--accent); color: var(--accent-ink); }
  .pk.busy { opacity: .45; }
  .pk.busy:hover { opacity: .85; }
  .pk.cur { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 12%, var(--glass-2)); }
  .pk.nomaa { outline: 1px dashed var(--bad); }
  .pfoot { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-top: 1px solid var(--line); }
  @media (max-width: 760px) {
    .pbody { grid-template-columns: 1fr; grid-template-rows: auto 1fr; }
    .pfil { border-right: 0; border-bottom: 1px solid var(--line); max-height: 34vh; }
    .curop span { display: none; }
  }
  .rooms { width: min(720px, calc(100% - 24px)); }
  .nowrap { white-space: nowrap; display: flex; gap: 2px; }
</style>
