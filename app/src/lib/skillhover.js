// [ADD-ON] Hover any element with data-cid inside `node` to see that operator's base skills.
// Use as a Svelte action:  <div use:skillHover={{ nameOf }}>
import { api, avatar } from "./api.js";

const cache = {};
let card = null, hoverT = null, hoverEl = null;

function esc(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function skillsOf(cid) {
  if (!cache[cid]) cache[cid] = api(`/api/base/skills/${encodeURIComponent(cid)}`).catch(() => null);
  return cache[cid];
}
function ensureCard() {
  if (card) return card;
  card = document.createElement("div");
  card.className = "skill-card";
  card.hidden = true;
  card.setAttribute("role", "tooltip");
  document.body.appendChild(card);
  for (const ev of ["scroll", "click", "keydown"]) document.addEventListener(ev, hide, true);
  return card;
}
function hide() { clearTimeout(hoverT); hoverEl = null; if (card) card.hidden = true; }
function html(cid, d, nameOf) {
  const name = nameOf(cid);
  const own = d?.owned ? `E${d.owned.elite} Lv${d.owned.level}` : "";
  const body = !d || !d.skills.length ? '<p class="muted">No base skills.</p>' : d.skills.map((s) => `
    <div class="sk-slot">${s.options.map((op) => `
      <div class="sk${op.active ? " active" : ""}${d.owned && !op.active ? " locked" : ""}">
        <div class="sk-head"><b>${esc(op.name)}</b>
          <span class="sk-room t-${op.room_css}">${esc(op.room)}</span>
          <span class="sk-unlock">${esc(op.unlock)}${op.active ? " ✓" : ""}</span></div>
        <div class="sk-desc">${op.html}</div>
      </div>`).join("")}</div>`).join("");
  return `<div class="sk-top"><img src="${avatar(cid)}" alt=""><div><b>${esc(name || cid)}</b>
    <span class="muted small">${esc(own)}</span></div></div>${body}`;
}
function place(el) {
  const r = el.getBoundingClientRect(), w = card.offsetWidth, h = card.offsetHeight;
  let x = r.right + 10, y = r.top;
  if (x + w > innerWidth - 8) x = r.left - w - 10;
  if (x < 8) { x = Math.max(8, Math.min(innerWidth - w - 8, r.left)); y = r.bottom + 8; }
  if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
  card.style.left = `${x}px`; card.style.top = `${y}px`;
}

export function skillHover(node, params) {
  let nameOf = params?.nameOf || ((c) => c);
  const over = (e) => {
    const el = e.target.closest("[data-cid]");
    if (!el || el === hoverEl || !node.contains(el)) return;
    hoverEl = el;
    clearTimeout(hoverT);
    hoverT = setTimeout(async () => {
      const cid = el.dataset.cid;
      const d = await skillsOf(cid);
      if (hoverEl !== el) return;
      ensureCard();
      card.innerHTML = html(cid, d, nameOf);
      // an open <dialog> is in the top layer: the card must live inside it to show above
      const host = el.closest("dialog") || document.body;
      if (card.parentNode !== host) host.appendChild(card);
      card.hidden = false;
      place(el);
    }, 220);
  };
  const out = (e) => {
    const to = e.relatedTarget?.closest?.("[data-cid]");
    if (to !== hoverEl) hide();
  };
  node.addEventListener("mouseover", over);
  node.addEventListener("mouseout", out);
  return {
    update(p) { nameOf = p?.nameOf || nameOf; },
    destroy() { node.removeEventListener("mouseover", over); node.removeEventListener("mouseout", out); hide(); },
  };
}
