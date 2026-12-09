# TCP & HTTP From Raw Sockets, Over a Hand-Routed VM Network

A from-scratch TCP/IP stack and HTTP client/server, built directly on raw
IP sockets — every IPv4 and TCP header hand-built, checksummed, and
parsed, with congestion control, loss recovery, and HTTP framing
implemented on top — running across four Linux VMs whose routing was
configured by hand rather than with DHCP or a routing daemon.

Coursework project for **COL334 (Computer Networks), IIT Delhi** —
included here as a sample of protocol-level implementation (not just
usage) of TCP and HTTP, plus manual IP routing design.

> **Source code intentionally not included in this public copy.** This
> assignment's submissions are checked against public TCP
> implementations, so publishing a complete raw-socket TCP stack here
> could itself become exactly the kind of "public implementation" a
> future cohort's plagiarism check flags. What's below describes the
> approach and architecture; see the note at the bottom for what is and
> isn't here.

## Skills demonstrated

- **Hand-built protocol headers** — constructing complete IPv4 and TCP
  headers byte-by-byte (including the Internet checksum algorithm) for
  every outgoing packet, and parsing/validating every incoming one,
  entirely without the kernel's TCP stack (`IP_HDRINCL` raw sockets, no
  `SOCK_STREAM`/`connect()`/`accept()`).
- **TCP connection management from first principles** — three-way
  handshake with retry/backoff, RST handling, and graceful teardown
  (FIN/ACK sequencing) implemented directly against the state machine
  rather than relying on the OS.
- **Reliable data transfer** — cumulative ACKs, retransmission timeouts,
  in-window out-of-order buffering, and correct behavior under induced
  packet loss and reordering.
- **Congestion control** — a Reno-style window that grows under spare
  capacity and backs off on loss, validated for fair bandwidth sharing
  against concurrent standard TCP connections (e.g. `curl`) on the same
  bottleneck link.
- **Application-layer protocol implementation** — an HTTP/1.1 client and
  server built on top of the custom TCP layer, correctly handling
  `Content-Length`, chunked transfer encoding, connection-close framing,
  status-code-driven exit behavior, and standard error responses (400/
  403/404/501).
- **Manual network design & routing** — a 4-VM topology (two hosts, two
  routers) with every interface address and route configured by hand via
  `ip`/`sysctl`, enforcing asymmetric routing paths, strict reverse-path
  filtering, and host-vs-router forwarding behavior without any dynamic
  routing protocol.
- **Packet-level verification** — validating the implementation against
  real tools (`curl`, `wget`, Wireshark/`tcpdump`) rather than only against
  itself, including `md5sum`-level correctness checks on downloaded files.

## Approach

- **Network layer (Part A)** — defined a 4-machine topology (`client` —
  `r1` — `r2` — `server`) across three LANs and a point-to-point link,
  with per-machine `ip`/`sysctl`-only configuration scripts enforcing a
  specific asymmetric routing policy (different forward/return paths),
  no default route on one router, and strict reverse-path filtering kept
  on throughout.
- **Transport layer (Part B)** — implemented TCP over `IP_HDRINCL` raw
  sockets: handshake, data transfer with a sliding/congestion window,
  retransmission on timeout, cumulative acknowledgment, and teardown —
  all driven by hand-parsed packets rather than the kernel's TCP state
  machine.
- **Application layer (Parts C/D)** — an HTTP/1.1 GET client (URL
  parsing, multiple response-framing modes, exit-code semantics) and a
  single-connection-at-a-time file-serving HTTP server (path safety,
  content-type mapping, HEAD/GET support), both running entirely over the
  custom TCP implementation from Part B.
- **Interoperation & verification (Part E)** — confirmed client ↔
  standard-server and standard-client ↔ custom-server combinations all
  produce byte-identical output (`md5sum`-verified) across the hand-
  routed network, and inspected live captures to verify retransmission,
  reordering recovery, and congestion-window behavior directly.

## Tools

`<language — C / C++ / Python standard library only>` · raw IP sockets
(`IP_HDRINCL`) · `ip` / `sysctl` · VirtualBox (4× Ubuntu 22.04 VM) ·
Wireshark / `tcpdump` · `curl` / `wget`

## Repo structure

```
.
├── README.md
├── docs/
│   └── assignment-handout.pdf
├── netcfg/
│   ├── client.sh                # per-machine ip/sysctl configuration scripts
│   ├── r1.sh
│   ├── r2.sh
│   └── server.sh
├── topology/
│   └── topology-diagram.png     # the 4-VM / 3-LAN / 1-link network layout
├── report/
│   └── report.pdf               # traceroute analysis, rp_filter rationale, capture walkthrough
└── src/                          # NOT included publicly — see note above
```

## Topology

```
client — LAN A (10.10.1.0/24) — r1 — LAN B (10.10.2.0/24) — r2 — LAN C (10.10.3.0/24) — server
                                                        \
                                                         Link D (10.10.4.0/30) — client
```

Traffic from client → server is routed through `r1` and `r2`; the return
path from server → client instead goes directly from `r2` to `client`
over the point-to-point link — an intentionally asymmetric routing
policy, configured entirely by hand with no dynamic routing protocol.

## Context

Written as a two-person team project with a graded viva component.
Report and configuration scripts are safe to share; the raw-socket TCP/
HTTP implementation itself is withheld from this public copy for the
academic-integrity reason noted above, and should only go up (if at all)
once the course is no longer reusing this assignment.
