// board/target.js: choosing a spell's or an item's target on the big screen (issue #180), in two steps. Pick the card and
// the map lights up who it can be used on; click one and the bar asks ("Ball of Flame on Goblin 2?"). Nothing is spent
// until Cast it, and clicking another one changes the choice.
//
// What it owns: ``ui.aim`` while that goes on (start, cast, cancel, dropping it when it is no longer possible) and the
// bar at the bottom, which stands in for the action buttons. What it does not own: who can be chosen, the words and the
// marks on the 2D map (aim.js), the marks in 3D (board3d/aim.js), or the click on a figure (view.js in 2D, view3d.js in
// 3D; both call aim.js chooseAim).
import { $, act, esc, lastActError, requestRender, S, ui } from "./core.js";
import { aimIntent, aimList, aimNobody, aimWords, chooseAim, newAim } from "./aim.js";
import { cardFace } from "./cards.js";
import { heroArt, monsterArt } from "../phone/art.js";

// Start choosing. Returns "" when the map is lit, or why there is nobody to choose (the spell picker or the hero popup
// shows it and stays open).
function startAim(hero, kind, name) {
  const aim = newAim(hero, kind, name), list = aimList(aim);
  if (!list || !list.length) return aimNobody(aim);
  ui.aim = aim;
  ui.selected = null;                       // the attack's gold ring would look like a choice
  requestRender();
  return "";
}
function cancelAim() { ui.aim = null; requestRender(); }
async function castAim() {
  const aim = ui.aim;
  if (!aim || !aim.chosen || aim.sending) return;
  aim.sending = true; aim.msg = "";
  requestRender();
  const ok = await act(...aimIntent(aim));
  aim.sending = false;
  if (!ok) aim.msg = lastActError;
  else if (ui.aim === aim) ui.aim = null;
  requestRender();
}

// With every redraw, before anything draws: stop when the card can no longer be used (the turn ended from a phone, say) or
// nobody is left to use it on, and forget a chosen target that has gone.
function checkAim() {
  if (!ui.aim) return;
  const list = aimList(ui.aim);
  if (!list || !list.length) ui.aim = null;
  else if (ui.aim.chosen && !list.some(t => t.key === ui.aim.chosen)) ui.aim.chosen = null;
}

// ---------- the bar ----------
const face = art => `<img src="${esc(art.src)}"${art.alt ? ` data-alt="${esc(art.alt)}"` : ""} alt="" draggable="false">`;
function barHtml(aim, list) {
  const w = aimWords(aim, list, "Click"), t = list.find(x => x.key === aim.chosen);
  const sub = [w.sub, w.count ? `${w.count.who} can see ${w.count.n}.` : "", t && t.m && !w.sub ? `${t.m.body} of ${t.m.maxBody} Body left.` : ""].filter(Boolean).join(" ");
  // Heroes can stand four to a square on the stairs, or out of the 3D view: they can be picked in the bar too.
  const heroes = list.filter(x => x.kind === "hero");
  const chips = heroes.length ? `<div class="ab-heroes">${heroes.map(x => `<button type="button" class="ab-hero${x === t ? " on" : ""}" data-aim="${esc(x.key)}" aria-pressed="${x === t}">${face(heroArt(x.id))}<span>${esc(x.name)}</span></button>`).join("")}</div>` : "";
  const pic = t && t.m ? `<span class="ab-pt">${face(monsterArt(t.m))}${t.n ? `<b>${t.n}</b>` : ""}</span>` : "";
  const cast = t ? `<button type="button" class="ab-cast" data-do="cast" ${aim.sending ? "disabled" : ""}>${aim.kind === "spell" ? "Cast it" : "Use it"}</button>` : "";
  return `<div class="ab-card">${cardFace(aim.name, aim.kind === "spell" ? "spells" : null, "")}</div>${pic}
    <div class="ab-text"><div class="ab-title">${esc(w.title)}</div>
      ${aim.msg ? `<div class="ab-msg" role="alert">${esc(aim.msg)}</div>` : sub ? `<div class="ab-sub">${esc(sub)}</div>` : ""}${chips}</div>
    <div class="ab-btns"><button type="button" data-do="cancel">Cancel</button>${cast}</div>`;
}
// Drawn with the sidebar or the HUD (view.js renderSide); an unchanged bar is left alone, so a button keeps its focus.
let drawn = "";
function renderAimBar() {
  const box = $("aimBar"), list = ui.aim && S ? aimList(ui.aim) : null;
  box.hidden = !list;
  document.body.classList.toggle("aiming", !!list);
  const html = list ? barHtml(ui.aim, list) : "";
  if (html !== drawn) { box.innerHTML = html; drawn = html; }
}
$("aimBar").addEventListener("click", e => {
  const b = e.target instanceof Element ? e.target.closest("button") : null;
  if (!b || !ui.aim) return;
  if (b.dataset.do === "cancel") cancelAim();
  else if (b.dataset.do === "cast") castAim();
  else if (b.dataset.aim) { chooseAim(ui.aim, b.dataset.aim); requestRender(); }
});
$("aimBar").addEventListener("error", e => {          // a picture that is not there: the monster's type, else none
  const img = e.target;
  if (!(img instanceof HTMLImageElement)) return;
  if (img.dataset.alt) { img.src = img.dataset.alt; delete img.dataset.alt; } else img.remove();
}, true);
// Enter casts once a target is chosen (Escape cancels: main.js), unless it would press a button in the bar or something
// is open over the board.
document.addEventListener("keydown", e => {
  if (e.key !== "Enter" || e.repeat || !ui.aim || !ui.aim.chosen) return;
  if (e.target instanceof Element && e.target.closest("#aimBar button, input, textarea")) return;
  if (document.querySelector(".modal-back:not([hidden]), #qnote:not([hidden]), #cardView:not([hidden]), #title:not([hidden])")) return;
  e.preventDefault();
  castAim();
});

export { cancelAim, castAim, checkAim, renderAimBar, startAim };
