"""Assembling numbers from raw button events (decision B19).

The clickers only have the buttons 1 to 6. Every press and release reaches the server, and
this module turns the events of ONE clicker into numbers. It is a pure function: the same
events and the same `now_us` always give the same result, so results can be recomputed at
any time (for example after a late event arrives).

Rules:
 * A press is a `down` followed by the next `up` of the same button. A press of at least
   `long_us` is a long press.
 * A digit joins the running sequence if it is pressed at most `gap_us` after the previous
   digit was released (0 if the previous digit is still held).
 * A sequence ends with a long press on its last digit, or when `gap_us` passes without a
   new digit.
 * Ended by a long press: the number is all digits of the sequence, timestamp = first press.
   Ended by the timeout: only the last digit counts, timestamp = its own press.
 * A press without a matching `up` counts as short once `max_hold_us` has passed (for
   example a lost release, or firmware without release events).

All times are integers in microseconds on one consistent clock.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

LONG_US = 600_000          # default LONG_MS
GAP_US = 1_000_000         # default GAP_MS
MAX_HOLD_US = 5_000_000    # a button held longer without a release event counts as short


@dataclass(frozen=True)
class Event:
    ev: str        # "down" or "up"
    btn: int       # 1..6
    ts_us: int


@dataclass(frozen=True)
class Number:
    digits: str            # for example "123"
    ts_us: int             # the first press of the number (the last digit alone for a timeout)
    final: bool            # False while more digits or a long press may still change it

    @property
    def value(self) -> int:
        return int(self.digits)


@dataclass
class _Press:
    btn: int
    down: int
    up: int | None
    long: bool = False
    end: int = 0           # when the press ended, for the gap rule


def _presses(events: Iterable[Event], now_us: int, long_us: int, max_hold_us: int) -> list[_Press]:
    ordered = sorted(events, key=lambda e: (e.ts_us, e.ev != "down"))
    open_press: dict[int, _Press] = {}
    result: list[_Press] = []
    for e in ordered:
        if e.ev == "down":
            old = open_press.pop(e.btn, None)           # a second down without an up: the first was short
            if old is not None:
                old.up = None
            p = _Press(e.btn, e.ts_us, None)
            open_press[e.btn] = p
            result.append(p)
        elif e.ev == "up":
            p = open_press.pop(e.btn, None)
            if p is not None:                           # an up without a down is ignored
                p.up = e.ts_us
    for p in result:
        if p.up is not None:
            p.long = p.up - p.down >= long_us
            p.end = p.up
        elif now_us - p.down >= max_hold_us:            # no release for a long time: short
            p.end = p.down
        else:                                           # still held, or the release is on its way
            p.end = max(p.down, now_us)
            p.long = now_us - p.down >= long_us         # already long enough to count as long
    return result


def assemble(events: Iterable[Event], now_us: int, *, long_us: int = LONG_US, gap_us: int = GAP_US,
             max_hold_us: int = MAX_HOLD_US) -> list[Number]:
    """All numbers of one clicker, in order of their timestamp."""
    numbers: list[Number] = []
    seq: list[_Press] = []

    def close(by_long: bool, final: bool) -> None:
        if by_long:
            numbers.append(Number("".join(str(p.btn) for p in seq), seq[0].down, final))
        else:
            numbers.append(Number(str(seq[-1].btn), seq[-1].down, final))
        seq.clear()

    for p in _presses(events, now_us, long_us, max_hold_us):
        if seq:
            prev = seq[-1]
            if max(0, p.down - prev.end) > gap_us:
                close(False, True)                      # timeout: only the last digit counts
        seq.append(p)
        if p.long:
            close(True, final=p.up is not None)
    if seq:                                             # the sequence that is still running
        last = seq[-1]
        timed_out = now_us - last.end > gap_us        # a held button has end == now, so it never times out
        close(False, final=timed_out)
    numbers.sort(key=lambda n: n.ts_us)
    return numbers


def latest_choice(numbers: Iterable[Number], max_digits: int,
                  valid: Callable[[str], bool] | None = None) -> Number | None:
    """The last valid number. Numbers with too many digits, or rejected by `valid`
    (the game's list of allowed choices), are skipped so the previous choice stays."""
    choice = None
    for n in sorted(numbers, key=lambda n: n.ts_us):
        if len(n.digits) <= max_digits and (valid is None or valid(n.digits)):
            choice = n
    return choice
