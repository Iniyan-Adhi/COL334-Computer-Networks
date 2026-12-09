# The Socket Exchange — A TCP Trading System from Raw Sockets

A multi-process trading exchange simulation — an Exchange Server, Trader
Clients, and read-only Market-Data Clients — built directly on the POSIX
socket API (no event-loop or networking frameworks), to study TCP
connection handling, concurrency, and message framing from first
principles.

Coursework project for **COL334 (Computer Networks), IIT Delhi** —
included here as a sample of low-level network programming, concurrent
server design, and systems-level debugging.

## Skills demonstrated

- **Raw socket programming** — `socket`/`bind`/`listen`/`accept`/`connect`/
  `send`/`recv`/`close`/`shutdown` used directly, with no high-level
  networking framework (no `asyncio`, `libuv`, `Boost.Asio`, etc.) standing
  in for the TCP mechanics.
- **Concurrent server design** — handling 10+ simultaneous client
  connections (mixed read/write traders and read-only market-data
  subscribers) via `<concurrency approach — threads / select() / poll() /
  kqueue()>`, with reasoning about the tradeoffs of that choice.
- **Application-level protocol design & message framing** — a newline-
  delimited text protocol layered over a raw TCP byte stream, correctly
  handling partial reads, coalesced messages, and messages split across
  multiple `recv()` calls.
- **TCP internals investigated hands-on** — connection state transitions,
  orderly (FIN) vs. abrupt (RST) termination, backpressure from a slow
  reader, idle-connection behavior, and one-to-many broadcast notification
  to subscribed clients — all observed directly with `tcpdump`, `sockstat`,
  `netstat`, and `procstat` on FreeBSD rather than inferred from docs.
- **Systems-level resource analysis** *(bonus)* — scaling the server to
  tens of thousands of simultaneously idle connections and profiling
  memory, CPU, file-descriptor, and socket-buffer usage against the
  chosen I/O model.

## Approach

- Implemented an **Exchange Server** that accepts and manages concurrent
  TCP connections, distinguishes Trader vs. Market-Data clients, performs
  simple price/quantity order matching, and delivers both direct responses
  and asynchronous broadcast notifications.
- Implemented a **Trader Client** (submit/cancel orders, receive
  execution notifications) and a **Market-Data Client** (subscribe/
  unsubscribe, receive trade broadcasts) against the same protocol.
- Designed the wire protocol around explicit framing rules (newline-
  terminated messages, no assumption that one `send()` matches one
  `recv()`), since TCP only guarantees a byte stream, not message
  boundaries.
- Ran a series of structured experiments against the running system —
  inspecting listening vs. connected sockets, TCP state transitions,
  idle-client starvation, slow-consumer backpressure, and
  unexpected-disconnect detection — using FreeBSD's native network/
  system tools rather than application-level logging alone.

## Tools

`<language — C / C++ / Python socket module>` · POSIX sockets ·
`select()`/`poll()`/`kqueue()` · `tcpdump` · `sockstat` · `netstat` ·
`procstat` · `ktrace` · FreeBSD 14.4 (VM)

## Repo structure

```
.
├── README.md
├── docs/
│   └── assignment-handout.pdf
├── server/
│   └── run-server              # launcher script (exec's the actual server process)
├── client/
│   ├── run-trader               # launcher script for the Trader Client
│   └── run-market-data          # launcher script for the Market-Data Client
├── src/
│   └── ...                      # exchange server + client implementation
├── experiments/
│   ├── notes/                    # per-experiment investigation notes
│   └── figures/                   # terminal screenshots / tool output referenced in the report
└── report.pdf                    # experiment answers + implementation-decision writeup
```

> Original submission filenames were roll-number-tagged per the course's
> automated checker; renamed here for a cleaner public read. If any
> experiment screenshots show real hostnames, usernames, or VM details,
> worth a pass to confirm nothing personally identifying slipped in
> before pushing.

## Protocol at a glance

A minimal newline-delimited text protocol between clients and the
exchange:

```
BUY <instrument> <quantity> <price>
SELL <instrument> <quantity> <price>
CANCEL <order_id>
SUBSCRIBE <instrument>        # market-data clients only

ORDER_ACCEPTED <order_id>
BOUGHT / SOLD <instrument> <quantity> <price>   # private, to the trader
TRADE <instrument> <quantity> <price>            # broadcast, to subscribers
```

Two orders match only on same instrument + opposite side + identical
price; partial fills stay in the book for future matching.

## Context

Written as a two-person team project; the original submission followed a
strict directory/filename structure and included a graded viva component,
trimmed here for a cleaner public read. Since the course may reuse this
assignment in future terms, worth confirming with the instructor whether/
when publishing a full solution publicly is fine, before making this repo
public.
