// board/phones.js: the big screen's side of phones as controllers (issue #106, step 4). Players join from their own
// phone or tablet (web/phone.html); this module shows them how and shows the table who is playing from a phone.
//
// What it owns:
// - The presence document, table/phones ({heroes: {id: number of phones}, phones}), which the server keeps from the
//   phones' hello frames (hqgm/phones.py) and pushes here. It is kept on ui.phones; view.js asks phoneBadge(id) for
//   the mark on a hero's card (both views draw the same cards).
// - The Phones button in the view bar (with how many phones are in) and the "Join with your phone" panel: the
//   phone page's address and its QR code (/api/join: drawn on the server, so nothing more loads here), and the
//   party with who plays from a phone.
//
// What it does not own: the phone page, and any rule. A hero on a phone can still be played here with the mouse:
// presence is shown, never enforced (Dave, 18 Dec 2026).
import { $, esc, HERO_META, requestRender, S, ui } from "./core.js";

const PHONE_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3"/></svg>`;
const CLOSE_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>`;

let join = null;           // /api/join's answer, fetched when the panel opens (the address does not change while it is up)

function phonesOf(id) { return (ui.phones && ui.phones.heroes && ui.phones.heroes[id]) || 0; }

// The mark on a hero's card while a phone plays them. Empty when none does.
function phoneBadge(id) {
  const n = phonesOf(id);
  if (!n) return "";
  const t = n > 1 ? `Played from ${n} phones` : "Played from a phone";
  return `<span class="onphone" title="${t}" aria-label="${t}">${PHONE_SVG}${n > 1 ? `<b>${n}</b>` : ""}</span>`;
}

function panelOpen() { return !$("phonesPanel").hidden; }

function row(id) {
  const hm = HERO_META[id], n = phonesOf(id);
  const tag = n ? `<span class="pj-tag on">${PHONE_SVG}${n > 1 ? `On ${n} phones` : "On a phone"}</span>`
    : `<span class="pj-tag">This screen</span>`;
  return `<div class="pj-row${n ? " on" : ""}" data-hero="${esc(id)}" style="--hc:${hm.color}">
    <span class="pj-medal"><img alt="" src="portraits/${esc(id)}.webp"></span>
    <span class="pj-who"><b>${esc(hm.label)}</b><small>${esc(hm.label !== hm.type ? hm.type : (hm.role || ""))}</small></span>${tag}</div>`;
}

function renderPanel() {
  if (!panelOpen()) return;
  const qr = !join ? `<div class="pj-qr wait">Finding the address…</div>`
    : join.svg ? `<div class="pj-qr">${join.svg}</div>` : `<div class="pj-qr none">${PHONE_SVG}</div>`;
  const where = !join ? "" : join.url
    ? `<div class="pj-scan">${join.svg ? "Point your camera here" : "Open this on your phone"}</div><div class="pj-url">${esc(join.url.replace(/^https?:\/\//, ""))}</div>`
    : `<div class="pj-scan bad">${esc(join.reason || "")}</div>`;
  const order = (S && S.order) || [];
  const n = (ui.phones && ui.phones.phones) || 0;
  $("phonesPanel").innerHTML = `<div class="pj-box" role="dialog" aria-modal="true" aria-labelledby="pjTitle">
    <div class="pj-head">
      <span class="pj-medal zargon"><img alt="" src="portraits/zargon.webp"></span>
      <div class="pj-title"><h2 id="pjTitle">Join with your phone</h2><div>Each player plays their hero from their own phone or tablet</div></div>
      <button type="button" class="pj-close" id="pjClose" aria-label="Close">${CLOSE_SVG}</button>
    </div>
    <div class="pj-body">
      <div class="pj-left">${qr}${where}</div>
      <div class="pj-right">
        <div class="pj-orn">Who plays from a phone</div>
        ${order.map(row).join("")}
        <div class="pj-note">${n ? `${n === 1 ? "One phone is" : `${n} phones are`} in. ` : ""}Heroes on a phone can still be played here with the mouse.</div>
      </div>
    </div>
  </div>`;
}

async function openPhones() {
  $("phonesPanel").hidden = false;
  renderPanel();
  $("pjClose").focus();
  try {
    const r = await fetch("api/join", { cache: "no-store" });
    join = await r.json();
  } catch (e) {
    join = { url: null, svg: null, reason: "Could not reach the server for the address." };
  }
  renderPanel();
}
function closePhones() {
  $("phonesPanel").hidden = true;
  $("phonesBtn").focus();
}

// The Phones button shows how many phones are in, so the table sees a player join without opening the panel.
function renderButton() {
  const n = (ui.phones && ui.phones.phones) || 0;
  $("phonesBtn").innerHTML = `${PHONE_SVG}<span>Phones</span>${n ? `<b class="pcount">${n}</b>` : ""}`;
  $("phonesBtn").title = n ? `${n} phone${n > 1 ? "s" : ""} in. Click for the QR code players scan to join` : "Players join from their own phone: click for the QR code to scan";
}

// Called once from main.js's boot, with the connection open.
function bootPhones() {
  renderButton();
  $("phonesBtn").addEventListener("click", () => (panelOpen() ? closePhones() : openPhones()));
  $("phonesPanel").addEventListener("click", e => {
    if (e.target === $("phonesPanel") || (e.target instanceof Element && e.target.closest("#pjClose"))) closePhones();
  });
  ui.db.doc("table/phones").onSnapshot(s => {
    ui.phones = s.exists ? s.data() : { heroes: {}, phones: 0 };
    renderButton();
    renderPanel();
    requestRender();             // the hero cards' marks
  }, () => {});
}

export { bootPhones, closePhones, panelOpen as phonesOpen, phoneBadge };
