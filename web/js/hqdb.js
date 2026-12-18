// hqdb.js: browser client for the local HeroQuest game server.
//
// The board was first written as a claude.ai artifact and talked to the artifact database through
// window.claude.use("db"). This file gives it the same tiny API over a WebSocket to the Python server,
// so board.js needed almost no changes:
//
//   const db = HQDB.connect();
//   const snap = await db.doc("game/state").get();      // snap.exists, snap.data(), snap.version
//   await db.doc("game/state").set(obj);                  // full replace
//   await db.doc("game/state").merge(patch, {ifVersion})  // deep merge (extra, not used by board.js yet)
//   const off = db.doc("game/state").onSnapshot(cb, errCb);
//   const res = await db.act("step", {hero, to: [x, y]});   // rules action on the server (M3+), res.data = new game/state
//   db.hello({heroes: ["dwarf"]});                         // a phone says whom it plays (issue #106), kept and re-sent
//
// Wire protocol (JSON text frames, see docs/DESIGN.md section 5):
//   client -> server  {op:"get"|"set"|"merge"|"sub"|"unsub", id, path, data?, ifVersion?}
//                     {op:"act", id, action, ...args}          new_game | step | open_door
//                     {op:"hello", heroes}                     a phone page: the heroes it plays (hqgm/phones.py)
//   server -> client  {op:"ok", id, exists?, version?, data?}
//                     {op:"err", id, code, message}           code "illegal" = the rules said no,
//                                                             "server-error" = a bug on the server (logged there)
//                     {op:"doc", path, exists, version, data}     pushed for every change to a subscribed path
//
// The socket reconnects by itself with backoff. Requests made while it is down wait in a queue; a request
// already sent when the socket drops is rejected with err.code "disconnected" (its reply is lost).
// On reconnect every subscription is re-sent, so the server pushes the latest copy of each document.
"use strict";
(function () {
  function makeSnap(msg) {
    const data = msg.data === undefined ? null : msg.data;
    return {
      exists: !!msg.exists,
      version: msg.version || 0,
      // Same shape as the artifact db: hasPendingWrites is always false because writes are not applied locally.
      metadata: { hasPendingWrites: false },
      data: () => (data === null ? undefined : JSON.parse(JSON.stringify(data)))
    };
  }

  function connect(opts) {
    opts = opts || {};
    const url = opts.url || ((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    const onStatus = opts.onStatus || function () {};
    let ws = null, open = false, nextId = 1, backoff = 500, closedByUser = false;
    const waiting = new Map();          // id -> {resolve, reject}
    const outbox = [];                  // frames queued while disconnected
    const outboxIds = new Set();        // request ids of the frames in outbox (not sent yet)
    const subs = new Map();             // path -> Set of {cb, errCb}
    const lastDoc = new Map();          // path -> last snapshot message, replayed to late subscribers
    let hello = null;                   // the last hello frame: a new socket is a new phone to the server, so re-sent

    function send(frame) {
      const text = JSON.stringify(frame);
      if (open) ws.send(text);
      else { outbox.push(text); if (frame.id !== undefined) outboxIds.add(frame.id); }
    }
    function request(frame) {
      return new Promise((resolve, reject) => {
        frame.id = nextId++;
        waiting.set(frame.id, { resolve, reject });
        send(frame);
      });
    }
    function dial() {
      onStatus("Connecting…");
      ws = new WebSocket(url);
      ws.onopen = () => {
        open = true; backoff = 500; onStatus("Connected");
        if (hello) ws.send(JSON.stringify(hello));
        for (const path of subs.keys()) ws.send(JSON.stringify({ op: "sub", path }));
        while (outbox.length) ws.send(outbox.shift());
        outboxIds.clear();
      };
      ws.onmessage = ev => {
        let msg; try { msg = JSON.parse(ev.data); } catch (e) { return; }
        if (msg.op === "doc") {
          lastDoc.set(msg.path, msg);
          const set = subs.get(msg.path);
          if (set) for (const s of set) { try { s.cb(makeSnap(msg)); } catch (e) { console.error(e); } }
          return;
        }
        const w = waiting.get(msg.id);
        if (!w) return;
        waiting.delete(msg.id);
        if (msg.op === "ok") w.resolve(msg);
        else { const err = new Error(msg.message || msg.code); err.code = msg.code || "error"; err.version = msg.version; w.reject(err); }
      };
      ws.onclose = () => {
        const wasOpen = open; open = false;
        // A request already sent will never get its reply on a new socket: fail it now, so the board's
        // await returns and its busy flag clears (issue #72). Frames still in the outbox were never sent
        // and go out on reconnect.
        for (const [id, w] of waiting) {
          if (outboxIds.has(id)) continue;
          waiting.delete(id);
          const err = new Error("Lost the connection to the server"); err.code = "disconnected"; w.reject(err);
        }
        if (closedByUser) return;
        if (wasOpen) for (const set of subs.values()) for (const s of set) { try { s.errCb && s.errCb({ code: "disconnected" }); } catch (e) {} }
        onStatus("Disconnected, retrying…");
        setTimeout(dial, backoff);
        backoff = Math.min(backoff * 2, 8000);
      };
      ws.onerror = () => { /* onclose follows and handles the retry */ };
    }
    dial();

    function doc(path) {
      return {
        get: () => request({ op: "get", path }).then(makeSnap),
        set: (data, o) => request({ op: "set", path, data, ifVersion: o && o.ifVersion }),
        merge: (data, o) => request({ op: "merge", path, data, ifVersion: o && o.ifVersion }),
        onSnapshot(cb, errCb) {
          const entry = { cb, errCb };
          let set = subs.get(path);
          if (!set) { set = new Set(); subs.set(path, set); send({ op: "sub", path }); }
          else if (lastDoc.has(path)) setTimeout(() => cb(makeSnap(lastDoc.get(path))), 0);
          set.add(entry);
          return () => {
            set.delete(entry);
            if (!set.size) { subs.delete(path); lastDoc.delete(path); send({ op: "unsub", path }); }
          };
        }
      };
    }
    // Rules actions run on the server, which holds the private quest map. Rejects with err.code
    // "illegal" (and a readable err.message) when the rules do not allow it.
    function act(action, args) { return request(Object.assign({}, args || {}, { op: "act", action })); }
    // A phone page tells the server whom it plays (issue #106). Not a request (no reply): the server keeps it per
    // socket, so it is sent again on every reconnect; a newer hello replaces the old one.
    function sayHello(info) {
      hello = Object.assign({}, info || {}, { op: "hello" });
      if (open) ws.send(JSON.stringify(hello));
    }
    return { doc, act, hello: sayHello, close: () => { closedByUser = true; if (ws) ws.close(); } };
  }

  window.HQDB = { connect };
})();
