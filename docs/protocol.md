# Protocols

This document describes how a button press travels from a clicker to the server, and the
guarantees of each hop. Hop 1 and 2 are implemented by the firmware (repository
`espnow-wireless-buttons`, whose README is authoritative for them). Hop 3 and 4 are defined here.

```
clicker --(1) ESP-NOW--> master --(2) USB serial--> bridge --(3) WebSocket--> server
```

## Guarantee: no lost presses

Every hop keeps a message until the next hop has confirmed it:

| Hop | Keeps the message in | Until |
| --- | --- | --- |
| clicker | RAM queue (64) | the master sends `ACK` |
| master | RAM queue (512 lines) | the bridge sends `ack` |
| bridge | SQLite queue on disk | the server sends `ack` |
| server | SQLite database | permanent |

Each hop may deliver a message more than once. Every receiver removes duplicates.

The master confirms to the clicker only after the bridge confirmed the line (`ACK_AFTER_BRIDGE 1`).
The bridge confirms to the master as soon as the line is stored on its own disk, not after the
server confirmed it. A server outage therefore never makes clickers resend.

## Hop 2: master to bridge (USB serial, 115200 baud)

One JSON object per line. See the firmware README for all fields. Summary:

| Direction | Message | Meaning |
| --- | --- | --- |
| master to bridge | `ready` | master started, new `mboot` |
| master to bridge | `time` | master clock in µs, once per second, or a reply to a `time` query |
| master to bridge | `hello` | a clicker announced itself |
| master to bridge | `press` | a button event |
| master to bridge | `warn`, `ok`, `err` | diagnostics |
| bridge to master | `ack` (`mboot`, `id`) | the line is stored |
| bridge to master | `led`, `time` | LED colour, clock query (`q`) |

**Event direction `ev`.** Firmware version 2 reports only the press (`ev` is absent, read as
`"down"`). Later firmware adds `"ev":"down"` and `"ev":"up"`; a release has its own `seq`.

**Identity of a press:** `(mac, boot, seq)`. **Identity of a master line:** `(mboot, id)`.
Timestamps (`ts`, µs) are only comparable within one `mboot`: a master restart resets its clock.

## Hop 3: bridge to server (WebSocket, JSON text frames)

The bridge always opens the connection (outgoing), so it works behind a router or a tunnel.

| Direction | Message | Meaning |
| --- | --- | --- |
| bridge to server | `{"t":"hello_bridge","bridge_id":"<uuid>","name":"..."}` | first message after connecting |
| bridge to server | `{"t":"line","qseq":n,"line":{...}}` | a stored `press` or `hello` line, unchanged |
| server to bridge | `{"t":"ack","qseq":n}` | the line is committed to the database |
| server to bridge | `{"t":"to_master","msg":{"t":"led",...}}` | a command for the master; the bridge forwards only `led` commands |
| bridge to server | `{"t":"master_ready","line":{...}}`, `{"t":"master_warn","line":{...}}` | diagnostics, not queued |
| bridge to server | `{"t":"clock_req","b0":us}` | clock measurement request |
| server to bridge | `{"t":"clock_resp","b0":us,"s1":us}` | reply with the server clock |
| bridge to server | `{"t":"clock","mboot":n,"master_us":n,"server_us":n,"rtt_us":n}` | one master-to-server clock sample |

`qseq` is a number assigned by the bridge to each stored line. It increases and survives restarts.
On every (re)connect the bridge sends all lines that are not yet acknowledged, in `qseq` order.
The server acknowledges only after the database commit, and acknowledges duplicates too.
A line that cannot be parsed is acknowledged and logged, so it cannot block the queue.

## Clock mapping

A press carries its time on the master clock (µs since the master started). The server needs
server time to decide whether a press falls inside an action. Two measurements are chained,
both like NTP (`offset = t_remote - (t_send + t_receive) / 2`):

1. **Master to bridge:** the bridge sends `{"t":"time","q":n}` to the master and measures the round
   trip on its own monotonic clock.
2. **Bridge to server:** `clock_req` / `clock_resp`.

The bridge combines them into a sample `(master_us, server_us, rtt_us)` for one `mboot`.
The server keeps the samples and maps a master time with the sample of lowest round trip
close to that time. The mapping is only needed to place presses relative to actions;
the order between clickers always uses the master time itself.
