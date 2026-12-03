// board/voice.js: Reading aloud: the quest story and the combat call-outs in the browser's own voice.
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { $ } from "./core.js";
import { fxWho } from "./fx.js";

let reading = null;                                   // the utterance being spoken, or null
function canRead() { return "speechSynthesis" in window && typeof SpeechSynthesisUtterance === "function"; }
function storyVoice() {
  const en = window.speechSynthesis.getVoices().filter(v => /^en(-|_|$)/i.test(v.lang));
  return en.find(v => /natural/i.test(v.name)) || en.find(v => /online|neural/i.test(v.name))
    || en.find(v => /en-GB/i.test(v.lang)) || en.find(v => v.default) || en[0] || null;
}
function startReading() {
  const lines = [...$("qnLines").children].map(li => li.textContent).join(" ");   // an ending's rewards and fallen
  const u = new SpeechSynthesisUtterance(`${$("qnTitle").textContent}. ${$("qnText").textContent} ${lines}`);
  const voice = storyVoice();
  if (voice) { u.voice = voice; u.lang = voice.lang; }
  u.rate = 0.9; u.pitch = 0.9;                        // a little slower and lower: a storyteller, not a robot
  u.onend = u.onerror = () => { if (reading === u) reading = null; };
  window.speechSynthesis.cancel();
  reading = u;
  window.speechSynthesis.speak(u);
}
function stopReading() {
  if (!reading) return;
  reading = null;
  if (canRead()) window.speechSynthesis.cancel();
}
if (canRead()) window.speechSynthesis.getVoices();    // some browsers load their voice list on first ask

// ---------- Call-outs ----------
// Short spoken lines at the big moments: monster attacks, hits, kills, a hero falling, traps, a wandering
// monster. Off by default and set per browser (localStorage), so with the board open on two screens only
// one talks. Lines are spoken when the dice land, never before. Browsers stay silent until the page has
// had a click; after the first click (a roll, a button) call-outs play by themselves.
let voiceOn = false;
try { voiceOn = localStorage.getItem("hqVoice") === "on"; } catch (e) {}
function setVoiceBtn() {
  const b = $("voiceBtn");
  b.classList.toggle("on", voiceOn); b.setAttribute("aria-pressed", String(voiceOn));
  b.title = voiceOn ? "Voice on: click to silence call-outs" : "Voice off: click to hear call-outs";
  b.setAttribute("aria-label", voiceOn ? "Voice on" : "Voice off");
  b.hidden = !canRead();
}
$("voiceBtn").addEventListener("click", () => {
  voiceOn = !voiceOn;
  try { localStorage.setItem("hqVoice", voiceOn ? "on" : "off"); } catch (e) {}
  if (!voiceOn) { stopReading(); if (canRead()) window.speechSynthesis.cancel(); }
  setVoiceBtn();
  if (voiceOn) say("Voice on.");
});
setVoiceBtn();
// The same event picks the same wording on every screen: a hash of a seed (the fx id), not a dice roll.
function pick(lines, seed) {
  let h = 0; for (const ch of String(seed)) h = (h * 31 + ch.charCodeAt(0)) | 0;
  return lines[Math.abs(h) % lines.length];
}
// Speak one call-out. The story being read aloud is never interrupted. If lines pile up (a busy Zargon
// turn) the stale ones are dropped so the voice keeps pace with the board.
function say(text) {
  if (!voiceOn || !canRead() || reading || !text) return;
  const sp = window.speechSynthesis;
  if (sp.pending) sp.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const voice = storyVoice();
  if (voice) { u.voice = voice; u.lang = voice.lang; }
  u.rate = 1.05; u.pitch = 0.9;
  sp.speak(u);
}
const NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"];
const num = n => NUM[n] || String(n);
// "the Orc", "the Barbarian", but "Sir Ragnar" and "Verag" (named figures) without "the".
function who(w, f) { return w && (w.k === "a" || w.name) ? f.label : `the ${f.label}`; }
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
// The line for a combat result, when its dice have landed. stage: "attack" (hero attack), "mattack"
// (monster's attack roll), "defend" (the defender's roll that settles it).
function combatLine(stage, e, r, seed) {
  const A = who(e.a, fxWho(e.a)), D = who(e.d, fxWho(e.d));
  if (stage === "attack") {
    if (!e.hits) return pick([`${cap(A)} misses.`, `A miss!`, `${cap(D)} is untouched.`], seed);
    if (!e.dmg) return pick([`${cap(D)} blocks the blow.`, `Blocked!`], seed);
    if (e.kill) return pick([`${cap(D)} is slain!`, `${cap(A)} destroys ${D}!`, `${cap(D)} falls!`], seed);
    return `${num(e.dmg)} ${e.dmg === 1 ? "wound" : "wounds"}! ${cap(D)} has ${num(e.left).toLowerCase()} Body left.`;
  }
  if (stage === "mattack") {
    const n = r;
    if (!n) return pick([`${cap(A)} attacks ${D}, and misses.`, `${cap(A)} swings at ${D}, but misses.`], seed);
    return `${cap(A)} attacks ${D}! ${num(n)} ${n === 1 ? "skull" : "skulls"}.`;
  }
  if (r.fell) return pick([`${cap(D)} has fallen!`, `${cap(D)} falls!`], seed);
  if (!r.dmg) return pick([`${cap(D)} blocks the blow.`, `${cap(D)} takes no damage.`], seed);
  return `${cap(D)} loses ${num(r.dmg).toLowerCase()} Body.`;
}

export { canRead, cap, combatLine, NUM, num, pick, reading, say, setVoiceBtn, startReading, stopReading, storyVoice, voiceOn, who };
