<script>
  // The app's own confirmation window (replaces the browser's plain confirm()).
  // Open it with askConfirm({...}) from state.svelte.js; it resolves true/false.
  import { app, answerConfirm } from "./state.svelte.js";
  import Icon from "./Icon.svelte";

  let el = $state();
  let okBtn = $state();
  const d = $derived(app.confirm);

  $effect(() => {
    if (!el) return;
    if (d && !el.open) {
      el.showModal();
      queueMicrotask(() => okBtn?.focus());
    } else if (!d && el.open) {
      el.close();
    }
  });
</script>

<dialog bind:this={el} class="confirm" class:danger={d?.danger}
        oncancel={(e) => { e.preventDefault(); answerConfirm(false); }}
        onclick={(e) => { if (e.target === el) answerConfirm(false); }}
        aria-labelledby="confirm-title">
  {#if d}
    <div class="box">
      <div class="head">
        <span class="ic"><Icon name={d.icon || (d.danger ? "alert" : "info")} size={20} /></span>
        <h2 id="confirm-title">{d.title}</h2>
      </div>
      {#if d.text}
        <div class="body">
          {#each [].concat(d.text) as p}<p>{p}</p>{/each}
        </div>
      {/if}
      <div class="actions">
        <button class="btn" onclick={() => answerConfirm(false)}>{d.cancel || "Cancel"}</button>
        <button class="btn {d.danger ? 'danger' : 'primary'}" bind:this={okBtn} onclick={() => answerConfirm(true)}>{d.ok || "OK"}</button>
      </div>
    </div>
  {/if}
</dialog>

<style>
  .confirm { padding: 0; border: 0; background: transparent; max-width: min(460px, calc(100vw - 32px)); width: 100%;
    margin: auto; color: var(--text); overflow: visible; }
  .confirm::backdrop { background: rgba(5, 7, 10, .55); backdrop-filter: blur(3px); animation: fade .15s ease; }
  .box { background: var(--solid); border: 1px solid var(--line-2); border-radius: 16px; box-shadow: 0 24px 60px rgba(0, 0, 0, .45);
    padding: 20px 22px 18px; display: flex; flex-direction: column; gap: 12px; animation: pop .16s ease; }
  .head { display: flex; align-items: center; gap: 12px; }
  .ic { flex: none; width: 38px; height: 38px; border-radius: 12px; display: grid; place-items: center;
    background: color-mix(in srgb, var(--accent) 16%, transparent); color: var(--accent); }
  .danger .ic { background: color-mix(in srgb, var(--bad) 16%, transparent); color: var(--bad); }
  h2 { margin: 0; font-size: 17px; font-weight: 700; line-height: 1.3; text-wrap: balance; }
  .body { display: flex; flex-direction: column; gap: 8px; padding-left: 50px; }
  .body p { margin: 0; font-size: 13.5px; line-height: 1.5; color: var(--muted); }
  .actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 6px; }
  .actions .btn { min-width: 96px; justify-content: center; }
  .actions .btn.danger { background: var(--bad); color: #fff; border-color: transparent; }
  .actions .btn.danger:hover { background: color-mix(in srgb, var(--bad) 88%, #fff); }
  @keyframes pop { from { opacity: 0; transform: translateY(6px) scale(.98); } }
  @keyframes fade { from { opacity: 0; } }
  @media (max-width: 480px) { .body { padding-left: 0; } .actions .btn { flex: 1; } }
</style>
