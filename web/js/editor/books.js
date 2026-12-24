// The custom quest books (issue #183, phase 6b), on the quest editor's list screen: a book is a title and custom
// quests in playing order, for a campaign with a storyline (Dave, 23 Dec 2026). A campaign picks one on the board's
// New campaign screen and plays it like the Quest Book: each quest won before the next opens.
//
// What it owns: drawing the books (booksHtml) and turning each button into a new list of books, which is saved whole
// at once (PUT /api/editor/books, hqgm/editor.py save_books, which checks it again). What it does not own: the file
// (data/quests/custom/books.json, read by hqgm/sets.py), the campaigns that play a book, or the custom quests.

const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);

let asking = null;               // the id of the book whose Delete was pressed: it asks first, in the page

// The books section. ``books``: the saved books; ``quests``: the custom quests ({n, name}), for names and the Add list.
export function booksHtml(books, quests) {
  const name = n => (quests.find(q => q.n === n) || {}).name;
  const book = b => {
    const rows = b.quests.map((n, i) => {
      const nm = name(n);
      return `<li><span class="qn">${i + 1}</span><span class="bq">${nm ? `<a href="#/custom/${n}">${esc(nm)}</a>` : `<span class="bad">Custom quest ${n} is missing</span>`}`
        + `<span class="dim"> (custom quest ${n})</span></span><span class="bmv">`
        + `<button class="btn small" data-bact="up|${esc(b.id)}|${i}" title="Earlier in the book"${i === 0 ? " disabled" : ""}>&#x2191;</button>`
        + `<button class="btn small" data-bact="down|${esc(b.id)}|${i}" title="Later in the book"${i === b.quests.length - 1 ? " disabled" : ""}>&#x2193;</button>`
        + `<button class="btn small" data-bact="drop|${esc(b.id)}|${i}" title="Take it out of the book">&#x2715;</button></span></li>`;
    }).join("");
    const del = asking === b.id
      ? `<span class="ask">Delete this book? A campaign playing it cannot go on.</span><button class="btn danger" data-bact="del-yes|${esc(b.id)}">Delete it</button><button class="btn" data-bact="del-no|${esc(b.id)}">Keep it</button>`
      : `<button class="btn" data-bact="del|${esc(b.id)}">Delete book</button>`;
    const add = quests.length
      ? `<select data-badd="${esc(b.id)}">${quests.map(q => `<option value="${q.n}">${q.n}: ${esc(q.name || "(unreadable)")}</option>`).join("")}</select>`
        + `<button class="btn" data-bact="add|${esc(b.id)}">Add</button>`
      : `<span class="dim">Make a custom quest first.</span>`;
    return `<div class="qbook" data-qbook="${esc(b.id)}"><div class="bookhead"><label class="namefield">Title <input data-btitle="${esc(b.id)}" maxlength="80" value="${esc(b.title)}"></label>${del}</div>`
      + `<ol class="bquests">${rows || `<li class="dim">No quests yet: add them in the order they are played.</li>`}</ol>`
      + `<div class="pair">${add}</div></div>`;
  };
  return `<section class="book custom books" data-book="books"><div class="bookhead"><h2>Custom quest books</h2>`
    + `<button class="btn" data-bact="new">New book</button></div>`
    + `<p class="dim">A book is custom quests in playing order, for a campaign with a story. Start one from the board's New campaign screen.</p>`
    + (books.map(book).join("") || `<p class="dim">None yet.</p>`) + `<p class="said" id="bsaid"></p></section>`;
}

// A button of the books section, as the new list of books (a copy), or null when nothing changes. ``read(id)``:
// the value of the book's Add list.
export function booksAfter(books, action, read) {
  const [what, id, at] = action.split("|"), next = books.map(b => ({ ...b, quests: [...b.quests] }));
  const b = next.find(x => x.id === id), i = +at;
  asking = null;
  if (what === "new") {
    const used = new Set(books.map(x => x.id));
    let k = 1;
    while (used.has(`book-${k}`)) k++;
    return [...next, { id: `book-${k}`, title: `A new quest book`, quests: [] }];
  }
  if (!b) return null;
  if (what === "add") b.quests.push(+read(id));
  else if (what === "up" && i > 0) [b.quests[i - 1], b.quests[i]] = [b.quests[i], b.quests[i - 1]];
  else if (what === "down" && i < b.quests.length - 1) [b.quests[i + 1], b.quests[i]] = [b.quests[i], b.quests[i + 1]];
  else if (what === "drop") b.quests.splice(i, 1);
  else if (what === "del") { asking = id; return books; }
  else if (what === "del-yes") return next.filter(x => x.id !== id);
  else if (what === "del-no") return books;
  else return null;
  return next;
}

// A title typed into a book: the new list of books, or null when it is empty (the old title stays).
export function retitled(books, id, title) {
  const t = title.trim();
  if (!t) return null;
  return books.map(b => (b.id === id ? { ...b, title: t } : b));
}
