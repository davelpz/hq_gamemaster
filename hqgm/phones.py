"""Phones as controllers (issue #106): which heroes are played from a phone right now, and how a phone joins.

What it owns:

- **Presence.** A phone page (web/phone.html) says which heroes it plays with a ``hello`` frame on its socket (and
  again after every reconnect). :class:`Presence` keeps that per socket and gives it to the boards as the document
  ``table/phones``: ``{"heroes": {hero id: number of phones}, "phones": number of phones}``. It lives in memory only:
  it is not in the save, a restart forgets it, and a phone that goes away (its socket closes) is taken off at once.
  The big screen shows it on the heroes' cards and in its "Join with your phone" panel.
- **The join address and its QR code** (:func:`join_info`): what a phone on the home network opens. The QR code is
  drawn here (segno, pure Python), so the board loads nothing to show it.

What it does not own: the socket (hqgm.server routes ``hello`` here and drops a socket's entry when it closes) and
any rule. Presence changes nothing in the game: a hero on a phone can still be played with the mouse, and the
server never asks who sent an action. It is a courtesy for the table, not a lock.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from .store import Doc

log = logging.getLogger(__name__)

PATH = "table/phones"     # the document the boards subscribe to (it is not in the store)

MAX_HEROES = 8            # a phone plays one hero or two; a few more allowed, never an unbounded list
_HERO_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def clean_heroes(value: Any) -> list[str] | None:
    """The hero ids a ``hello`` frame names, or None when the frame is not a short list of ids. Not checked
    against the party: a phone may name a hero of the last quest, and it only changes what a card shows."""
    if not isinstance(value, list) or len(value) > MAX_HEROES:
        return None
    if not all(isinstance(h, str) and _HERO_ID.match(h) for h in value):
        return None
    return list(dict.fromkeys(value))           # each hero once, in the phone's order


class Presence:
    """Which socket plays which heroes. Keyed by any object that stands for one socket (hqgm.server's Client)."""

    def __init__(self) -> None:
        self._by_socket: dict[object, list[str]] = {}
        self._version = 0

    def set(self, socket: object, heroes: list[str]) -> bool:
        """``socket`` plays ``heroes`` (an empty list: a phone with no hero yet, still counted as a phone).
        True when what the boards see changed."""
        before = self.data()
        self._by_socket[socket] = heroes
        return self._changed(before)

    def drop(self, socket: object) -> bool:
        """``socket`` closed. True when what the boards see changed (it was a phone)."""
        if socket not in self._by_socket:
            return False
        before = self.data()
        del self._by_socket[socket]
        return self._changed(before)

    def data(self) -> dict[str, Any]:
        heroes: dict[str, int] = {}
        for hs in self._by_socket.values():
            for h in hs:
                heroes[h] = heroes.get(h, 0) + 1
        return {"heroes": heroes, "phones": len(self._by_socket)}

    def doc(self) -> Doc:
        """The ``table/phones`` document as the boards get it (its version counts the changes since start)."""
        return Doc(self.data(), self._version)

    def _changed(self, before: dict[str, Any]) -> bool:
        if self.data() == before:
            return False
        self._version += 1
        return True


def qr_svg(text: str) -> str | None:
    """``text`` as a QR code, an inline SVG (black on white, a quiet zone of 2 modules), or None when segno is
    not installed (a .venv from before it was added: the board then shows the address alone)."""
    try:
        import segno
    except ImportError:
        log.warning("segno is not installed, so the join panel shows no QR code: pip install -r requirements.lock")
        return None
    # Error correction M: a phone camera reads it from across the table, even off a shiny screen.
    return str(segno.make(text, error="m", micro=False).svg_inline(scale=6, border=2, dark="#000", light="#fff",
                                                                    omitsize=True))


def join_info(url: str | None) -> dict[str, Any]:
    """What the board's "Join with your phone" panel shows: the address and its QR code, or why there is none.
    ``url``: the phone page's address on the home network, None when the server only answers this computer."""
    if not url:
        return {"url": None, "svg": None,
                "reason": "The server answers only this computer. Start it for the home network "
                          "(scripts\\run.ps1, or --host 0.0.0.0) so phones can join."}
    return {"url": url, "svg": qr_svg(url), "reason": None}
