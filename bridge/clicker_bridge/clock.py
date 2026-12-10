"""Chained NTP-style clock measurement: master -> bridge -> server.

All times are integers in microseconds. The bridge uses its own monotonic clock as the
middle step, so only differences on one clock are ever compared.
"""

from __future__ import annotations


class ClockSync:
    """Collects the two measurements and combines them into master-to-server samples."""

    def __init__(self) -> None:
        self._master_pending: dict[int, int] = {}      # q -> bridge time when the query was sent
        self._master: tuple[int, int, int] | None = None  # (bridge_mid, master_us, rtt)
        self._server: tuple[int, int] | None = None    # (offset bridge->server, rtt)
        self._next_q = 1
        self._mboot: int | None = None

    # master side
    def new_master_query(self, bridge_now_us: int) -> int:
        q = self._next_q
        self._next_q += 1
        self._master_pending[q] = bridge_now_us
        if len(self._master_pending) > 16:                # drop queries that never got a reply
            del self._master_pending[min(self._master_pending)]
        return q

    def on_master_reply(self, q: int, mboot: int, master_us: int, bridge_now_us: int) -> None:
        sent = self._master_pending.pop(q, None)
        if sent is None:
            return
        if mboot != self._mboot:                           # master restarted: old pairs are invalid
            self._mboot = mboot
            self._master = None
        rtt = bridge_now_us - sent
        if self._master is None or rtt <= self._master[2]:  # keep the lowest round trip
            self._master = ((sent + bridge_now_us) // 2, master_us, rtt)

    # server side
    def on_server_reply(self, b0: int, s1: int, bridge_now_us: int) -> None:
        rtt = bridge_now_us - b0
        offset = s1 - (b0 + bridge_now_us) // 2
        if self._server is None or rtt <= self._server[1]:
            self._server = (offset, rtt)

    def reset_server(self) -> None:
        self._server = None

    def master_to_bridge(self, mboot: int, master_us: int) -> int | None:
        """Bridge time of a master time, or None if the master clock is not measured yet."""
        if self._master is None or self._mboot != mboot:
            return None
        bridge_mid, ref_master_us, _ = self._master
        return bridge_mid + (master_us - ref_master_us)

    def sample(self) -> dict | None:
        """A combined sample, or None until both measurements exist."""
        if self._master is None or self._server is None or self._mboot is None:
            return None
        bridge_mid, master_us, rtt_m = self._master
        offset, rtt_s = self._server
        return {
            "t": "clock",
            "mboot": self._mboot,
            "master_us": master_us,
            "server_us": bridge_mid + offset,
            "rtt_us": rtt_m + rtt_s,
        }

    def restart_round(self) -> None:
        """Start a fresh round so slow drift is followed: forget the best-so-far values."""
        self._master = None
        self._server = None
