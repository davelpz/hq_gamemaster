// board/stats.js: the stat icons (Attack, Defend, Body, Mind, Move) with their numbers, on the hero rail, the monster
// cards and the phone's monster card (phone/foe.js). Markup only, our own line drawings; it touches no page when it
// loads, so the phone can use it (hud.js needs the big screen's page). The style sheets give each its color.

// The stats on a rail card: Body (heart), Mind (a star), Attack (sword), Defend (shield), and a monster's Move (a boot).
const STAT = {
  body: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 21s-8-5.2-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 5.8-8 11-8 11z"/></svg>`,
  mind: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="m12 2 2.6 6.9L22 9.3l-5.8 4.6 2 7.1L12 17l-6.2 4 2-7.1L2 9.3l7.4-.4z"/></svg>`,
  atk: `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M14.5 3.5h6v6L10 20l-3.5-3.5z"/><path d="m5 13 6 6M3 21l3-3"/></svg>`,
  def: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5z"/></svg>`,
  move: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M7 3h7v9l5 3c1.5.8 2 2 2 4v1H7zM3 6h3v2H3zM2 10h4v2H2zM3 14h3v2H3z"/></svg>`,
};
function statHtml(kind, value, title, max) {
  return `<span class="stat ${kind}" title="${title}">${STAT[kind]}<span>${value}${max != null ? `<small>/${max}</small>` : ""}</span></span>`;
}

export { statHtml, STAT };
