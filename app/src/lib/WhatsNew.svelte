<script>
  // "What's new" window: opens once after an update (state.svelte.js checkWhatsNew),
  // or from Settings -> Updates. Notes come from CHANGELOG.json.
  import { app } from "./state.svelte.js";
  import Icon from "./Icon.svelte";

  let el = $state();
  let okBtn = $state();
  const d = $derived(app.whatsNew);
  const close = () => (app.whatsNew = null);

  $effect(() => {
    if (!el) return;
    if (d && !el.open) { el.showModal(); queueMicrotask(() => okBtn?.focus()); }
    else if (!d && el.open) el.close();
  });
</script>

<dialog bind:this={el} class="news" oncancel={(e) => { e.preventDefault(); close(); }}
        onclick={(e) => { if (e.target === el) close(); }} aria-labelledby="news-title">
  {#if d}
    <div class="box">
      <div class="head">
        <span class="ic"><Icon name="check" size={20} /></span>
        <div>
          <h2 id="news-title">What's new{d.from ? ` in ${d.to}` : ""}</h2>
          {#if d.from}<p class="sub">Updated from {d.from}</p>{/if}
        </div>
      </div>
      <div class="list">
        {#each d.versions as v (v.version)}
          <section>
            <h3>{v.version}{#if v.date}<span>{v.date}</span>{/if}</h3>
            <ul>{#each v.items as it}<li>{it}</li>{/each}</ul>
          </section>
        {:else}
          <p class="sub">Nothing to show.</p>
        {/each}
      </div>
      <div class="actions"><button class="btn primary" bind:this={okBtn} onclick={close}>Got it</button></div>
    </div>
  {/if}
</dialog>

<style>
  .news { padding: 0; border: 0; background: transparent; width: 100%; max-width: min(560px, calc(100vw - 32px));
    margin: auto; color: var(--text); overflow: visible; }
  .news::backdrop { background: rgba(5, 7, 10, .55); backdrop-filter: blur(3px); animation: fade .15s ease; }
  .box { background: var(--solid); border: 1px solid var(--line-2); border-radius: 16px; box-shadow: 0 24px 60px rgba(0, 0, 0, .45);
    padding: 20px 22px 18px; display: flex; flex-direction: column; gap: 14px; animation: pop .16s ease;
    max-height: min(640px, calc(100vh - 48px)); }
  .head { display: flex; align-items: center; gap: 12px; }
  .ic { flex: none; width: 38px; height: 38px; border-radius: 12px; display: grid; place-items: center;
    background: color-mix(in srgb, var(--good) 16%, transparent); color: var(--good); }
  h2 { margin: 0; font-size: 18px; font-weight: 700; }
  .sub { margin: 2px 0 0; font-size: 12.5px; color: var(--muted); }
  .list { overflow: auto; display: flex; flex-direction: column; gap: 14px; padding-right: 4px; min-height: 0; }
  h3 { margin: 0 0 6px; font-size: 13px; font-weight: 700; letter-spacing: .02em; display: flex; align-items: baseline; gap: 8px; }
  h3 span { font-weight: 500; color: var(--muted); font-size: 12px; }
  ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 6px; }
  li { font-size: 13.5px; line-height: 1.45; color: var(--text); }
  li::marker { color: var(--accent); }
  .actions { display: flex; justify-content: flex-end; }
  .actions .btn { min-width: 110px; }
  @keyframes pop { from { opacity: 0; transform: translateY(6px) scale(.98); } }
  @keyframes fade { from { opacity: 0; } }
</style>
