# The Socket Exchange — COL334 Assignment 2

A simplified trading system built directly on POSIX TCP sockets: an Exchange
Server, a Trader Client and a Market-Data Client.

## Language and toolchain

- **Language:** C++17
- **Compiler:** `c++` (clang++), as shipped with FreeBSD 14.4-RELEASE
- **Networking:** POSIX socket API only — `socket`, `bind`, `listen`, `accept`,
  `connect`, `send`, `recv`, `close`, `setsockopt`
- **I/O multiplexing:** `kqueue()` / `kevent()` (FreeBSD native)
- **No third-party libraries.** Only the C++ standard library and FreeBSD
  system headers are used.

The implementation is FreeBSD-specific: it uses `<sys/event.h>` (kqueue) and
the `SO_NOSIGPIPE` socket option.

## Build

From the root of the submission:

```sh
make
```

Or, equivalently, by hand:

```sh
c++ -std=c++17 -O2 -Wall -o exchange_server src/server.cpp
c++ -std=c++17 -O2 -Wall -o trader_client   src/client.cpp
c++ -std=c++17 -O2 -Wall -o mdclient        src/mdclient.cpp
```

This produces three binaries in the submission root. The launcher scripts in
`server/` and `client/` expect them there.

`make clean` removes them.

## Running

### Exchange Server

```sh
./server/run-server [host] [port]
```

Defaults to `127.0.0.1 5000` if no arguments are given. The server prints
`listening on <host>:<port>` once ready, then logs each accepted connection.

Example:

```sh
./server/run-server 127.0.0.1 5000
```

### Trader Client

```sh
./client/run-trader [host] [port]
```

Reads commands from standard input, one per line, and prints server responses
as they arrive. Supported commands:

```
LOGIN <username>
BUY  <instrument> <quantity> <price>
SELL <instrument> <quantity> <price>
CANCEL <order_id>
QUIT
```

Instruments are `JNST` and `IMCT`. Quantity and price must be integers in
1–2,147,483,647.

Example session:

```sh
./client/run-trader 127.0.0.1 5000
LOGIN alice
BUY JNST 100 238
QUIT
```

### Market-Data Client

```sh
./client/run-market-data [host] [port]
```

Reads commands from standard input. Supported commands:

```
SUBSCRIBE <instrument>
UNSUBSCRIBE <instrument>
QUIT
```

Once subscribed, `TRADE <instrument> <quantity> <price>` messages arrive
asynchronously whenever a matching trade occurs.

Example session:

```sh
./client/run-market-data 127.0.0.1 5000
SUBSCRIBE JNST
```

### Client roles

A connection's role is fixed by its first role-specific command. A connection
that issues `LOGIN` becomes a Trader and may not `SUBSCRIBE`; a connection that
issues `SUBSCRIBE` becomes a Market-Data client and may not `LOGIN`, `BUY`,
`SELL` or `CANCEL`. `QUIT` is available to both.

## Configuration

No configuration files, environment variables or external services are
required. The host and port are the only settings, and both are passed on the
command line.

**No system tuning is needed to build or run this submission.** `make`, the
Exchange Server, both clients and all of `experiment.py`'s scenarios run
correctly on a stock FreeBSD system with default sysctls. The tuning described
under *Bonus* below applies **only** to reproducing the 70,000-connection
scalability measurements, and is not required for anything else.

The server binds to a specific IPv4 address (not `INADDR_ANY`), so the host
argument must be a literal IPv4 address such as `127.0.0.1`.

## Running the experiments

`experiment.py` drives Experiments 1–8. It starts the Exchange Server itself
through `server/run-server`, so the server must **not** already be running.

```sh
python3 experiment.py <1-8>
```

Every experiment below assumes the working directory is the submission root and
that `make` has been run.

### Pre-flight — run before every experiment

The single most common source of wrong results is a server left over from a
previous run. `experiment.py` only probes port 5000 to decide the server is
ready, so a stale process silently serves the experiment and the connection
counter starts above 1.

```sh
pkill -f exchange_server; pkill -f bonus_server; pkill -f conn_gen
sleep 1
sockstat -4 -p 5000
```

`sockstat` must print nothing but its header line. If the harness later reports
`connection 2` or higher for the first client, a stale server is still running
and the run should be discarded.

### Terminal layout

Experiments 2–8 need a packet capture and a socket sampler running alongside
the harness. Three tmux panes:

```sh
tmux kill-session -t exp 2>/dev/null
tmux new-session -d -s exp -c "$PWD"
tmux split-window -h -t exp -c "$PWD"
tmux split-window -v -t exp.1 -c "$PWD"
tmux attach -t exp
```

```
+------------------+------------------+
|                  | pane 1  capture  |
| pane 0  harness  +------------------+
|                  | pane 2  sampler  |
+------------------+------------------+
```

Switch panes with `Ctrl-B` then an arrow key. Detach with `Ctrl-B d`, reattach
with `tmux attach -t exp`, and tear it down with `tmux kill-session -t exp`.

`tcpdump` requires root; either run the capture pane as root, or add the user
to the `network` group.

### Experiment 1 — Listening and connected sockets

No special configuration.

```sh
# pane 0
python3 experiment.py 1

# pane 1, while the client is connected and idle
sockstat -4 -p 5000
procstat -f $(pgrep exchange_server)
```

Press Ctrl-C in pane 0 when finished.

### Experiment 2 — TCP connection states

FreeBSD skips TIME_WAIT for loopback connections by default, which hides the
state this experiment asks about. As root:

```sh
sysctl net.inet.tcp.nolocaltimewait=0
sysctl net.inet.tcp.msl                 # TIME_WAIT is 2 x this value
```

```sh
# pane 1 - packet-level view
tcpdump -i lo0 -n -tttt 'tcp port 5000'

# pane 2 - socket-level view, 1 Hz, timestamped so it can be
#          correlated with the capture
while true; do date +%T; netstat -an -p tcp | grep 5000; echo; sleep 1; done

# pane 0
python3 experiment.py 2
```

Restore afterwards with `sysctl net.inet.tcp.nolocaltimewait=1`.

### Experiment 3 — TCP as a byte stream

The four writes arrive within about a second of server start, too fast to
attach a tracer by hand, so the launcher is temporarily wrapped in `ktrace`:

```sh
cp server/run-server server/run-server.orig
cat > server/run-server <<'EOF'
#!/bin/sh
exec ktrace -i -t ci -f /tmp/srv.ktr "$(dirname "$0")/../exchange_server" "$@"
EOF
chmod +x server/run-server
```

```sh
# pane 1
tcpdump -i lo0 -n -A 'tcp port 5000'

# pane 0
rm -f /tmp/srv.ktr
python3 experiment.py 3
```

Read the trace back after the run and restore the launcher:

```sh
kdump -f /tmp/srv.ktr | grep -E 'recvfrom|sendto|kevent'
mv server/run-server.orig server/run-server
```

`-t ci` traces system calls and their I/O data; `-i` follows the child process
that the launcher execs.

### Experiment 4 — One client should not stall the others

No special configuration.

```sh
# pane 1
tcpdump -i lo0 -n -A 'tcp port 5000'

# pane 0
python3 experiment.py 4

# pane 2, during the observation phase
procstat -k $(pgrep exchange_server)
netstat -an -p tcp | grep 5000
```

The server should be sleeping in `kqueue_scan`, not in `soreceive`/`sbwait`,
and both connections should show `Recv-Q 0`.

### Experiment 5 — Multiple clients and I/O multiplexing

Wrap the launcher in `ktrace` exactly as in Experiment 3, then:

```sh
# pane 0
rm -f /tmp/srv.ktr
python3 experiment.py 5

# pane 2, during the observation phase
sockstat -4 -p 5000
procstat -k $(pgrep exchange_server)
netstat -an -p tcp | grep 5000
```

```sh
kdump -f /tmp/srv.ktr | grep -E 'recvfrom|kevent'
mv server/run-server.orig server/run-server
```

The point of interest is which file descriptors appear in `recvfrom` calls, and
which never appear at all.

### Experiment 6 — FIN vs. RST

As in Experiment 2, TIME_WAIT must be observable on loopback. As root:

```sh
sysctl net.inet.tcp.nolocaltimewait=0
```

```sh
# pane 1
tcpdump -i lo0 -n -tttt 'tcp port 5000'

# pane 2
while true; do date +%T; netstat -an -p tcp | grep 5000; echo; sleep 1; done

# pane 0
python3 experiment.py 6
```

Restore with `sysctl net.inet.tcp.nolocaltimewait=1`.

### Experiment 7 — Backpressure and the slow receiver

At default buffer sizes the stall does not occur: 5000 trades x 17 bytes is
85,000 bytes, which fits inside the roughly 98 KB of default kernel buffering.
The buffers must be capped to bring the experiment into the regime the question
concerns. As root, **before starting the server**:

```sh
sysctl kern.ipc.maxsockbuf=8192
```

`net.inet.tcp.sendspace` / `recvspace` are **not** sufficient on their own: they
set only the initial buffer size and the kernel grows it during the connection
regardless. `kern.ipc.maxsockbuf` is a hard ceiling enforced in `sbreserve()`
that every allocation and every resize must pass through.

```sh
# pane 1
tcpdump -i lo0 -n 'tcp port 5000'

# pane 2
while true; do date +%T; netstat -an -p tcp | grep 5000; echo; sleep 1; done

# pane 0
python3 experiment.py 7

# pane 2, once the harness stops making progress
procstat -k $(pgrep exchange_server)
```

The server should be in `sbwait` under `sosend_generic`, in contrast to the
`kqueue_scan` seen in Experiments 4 and 5.

Restore the default afterwards — leaving this set will distort every later
experiment and the bonus measurements:

```sh
sysctl kern.ipc.maxsockbuf=2097152
```

Confirm the cap was live during the run by checking that every SYN in the
capture advertises `win 512, wscale 0`.

### Experiment 8 — Unexpected client disconnection

No special configuration.

```sh
# pane 1 - capture to a file, since the terminations must be
#          extracted afterwards
tcpdump -i lo0 -n -w /tmp/exp8.pcap 'tcp port 5000'

# pane 2
while true; do date +%T; sockstat -4 -p 5000; echo; sleep 2; done

# pane 0
python3 experiment.py 8
```

Stop the capture with Ctrl-C, then extract the terminations:

```sh
tcpdump -r /tmp/exp8.pcap -n -tttt | grep -E 'Flags \[F|Flags \[R'
tcpdump -r /tmp/exp8.pcap -n -tttt | grep -c 'Flags \[R'
```

`sockstat` is used rather than `netstat` here because it attributes sockets to
processes, which makes the killed client's disappearance directly visible.

### Cleaning up after an experiment

```sh
pkill -f exchange_server
pkill -f tcpdump
tmux kill-session -t exp
```

If a temporary `ktrace` launcher was installed, confirm the original is back:

```sh
cat server/run-server
```

It should contain no reference to `ktrace`.

### Restoring all defaults

```sh
sysctl net.inet.tcp.nolocaltimewait=1
sysctl kern.ipc.maxsockbuf=2097152
```

None of the runtime `sysctl` settings persist across a reboot, so rebooting
also restores them.

## Bonus — connection scalability

`bonus/` contains a variant of the server plus the client-generation program
used for the 70,000-connection scalability measurements.

- `bonus/server.cpp` — the Exchange Server with a larger `listen()` backlog
  (4096), a batched `accept()` loop, and a `-q` flag that suppresses
  per-connection logging
- `bonus/conn_gen.cpp` — opens and holds N simultaneous idle TCP connections

Build:

```sh
make bonus
```

or

```sh
c++ -std=c++17 -O2 -Wall -o bonus_server bonus/server.cpp
c++ -std=c++17 -O2 -Wall -o conn_gen     bonus/conn_gen.cpp
```

Run:

```sh
limits -n 300000 ./bonus_server 127.0.0.1 5000 -q
limits -n 200000 ./conn_gen 70000
```

`conn_gen` accepts `<count> [host] [port] [src_ip,src_ip,...]` and defaults to
`127.0.0.1 5000` with source addresses `127.0.0.1,127.0.0.2,127.0.0.3`.

Reaching 70,000 connections requires system tuning, because on loopback every
connection consumes two sockets and two file descriptors. In
`/boot/loader.conf` (these are boot-time tunables and need a reboot):

```
kern.maxfiles="300000"
kern.ipc.maxsockets="400000"
kern.ipc.nmbclusters="250000"
```

and at runtime, as root:

```sh
sysctl kern.maxfiles=300000 kern.maxfilesperproc=300000
sysctl kern.ipc.somaxconn=4096
sysctl net.inet.ip.portrange.first=1024
ifconfig lo0 alias 127.0.0.2/32
ifconfig lo0 alias 127.0.0.3/32
```

The additional loopback aliases are required because all connections share the
fixed server endpoint, so uniqueness of the TCP four-tuple depends solely on
the client's ephemeral port. Extra source addresses give the allocator more
four-tuples to draw from.

Two notes on applying these:

- The reboot is unavoidable. `kern.ipc.maxsockets` is a read-only boot-time
  tunable (`RDTUN`), sized from the boot-time value of `kern.maxfiles`; raising
  `kern.maxfiles` at runtime does not move it. Without the reboot the run stops
  at roughly 32,200 connections with `ENOBUFS` from `socket()`.
- The runtime `sysctl` settings and the `lo0` aliases do **not** persist across
  a reboot and must be reapplied in each session. Only the `/boot/loader.conf`
  entries persist.

Both processes are started under `limits -n` so their `RLIMIT_NOFILE` is taken
from the tuned system rather than inherited from a login shell that started
before the tuning was applied.

### Step-by-step measurement procedure

Everything below runs as **root**. `limits -n` cannot raise a hard limit
otherwise, and an unprivileged user gets
`limits: setrlimit openfiles: Operation not permitted`.

**1. Check what is already in effect.**

```sh
sysctl kern.ipc.maxsockets kern.ipc.nmbclusters kern.maxfiles
sysctl kern.ipc.maxsockbuf net.inet.tcp.nolocaltimewait
ifconfig lo0 | grep 'inet '
```

- `maxsockets` around 400000 means `/boot/loader.conf` is in effect and no
  reboot is needed; around 64433 means it is not, and the loader.conf entries
  plus a reboot are required first.
- `maxsockbuf` must be back at its default (2097152). If Experiment 7 was run
  in this boot it will still read 8192, which caps every socket buffer and
  invalidates the memory figures.

**2. Apply the runtime tuning** (the sysctl and `ifconfig` block above).

**3. Clear the port and build.**

```sh
cd <submission root>
pkill -f bonus_server; pkill -f exchange_server; pkill -f conn_gen; sleep 1
sockstat -4 -p 5000
make bonus
```

**4. Open three panes.**

```sh
tmux kill-session -t bonus 2>/dev/null
tmux new-session -d -s bonus -c "$PWD"
tmux split-window -h -t bonus -c "$PWD"
tmux split-window -v -t bonus.1 -c "$PWD"
tmux attach -t bonus
```

```
+------------------+------------------+
|                  | pane 1  metrics  |
| pane 0  server   +------------------+
|                  | pane 2  conn_gen |
+------------------+------------------+
```

**5. Start the server** in pane 0 and leave it running for all counts:

```sh
limits -n 300000 ./bonus_server 127.0.0.1 5000 -q
```

Wait for `listening on 127.0.0.1:5000`.

**6. Generate connections** in pane 2, one count at a time:

```sh
limits -n 200000 ./conn_gen 10000
```

Wait for `pid NNNN holding 10000 idle connections` before measuring.

**7. Measure** in pane 1 while pane 2 holds the connections:

```sh
SRV=$(pgrep bonus_server)
netstat -an -p tcp | awk '$4 ~ /\.5000$/ && $NF=="ESTABLISHED"' | wc -l
ps -o rss,vsz,%cpu,time -p $SRV
procstat -f $SRV | wc -l
sysctl kern.openfiles kern.maxfiles kern.ipc.numopensockets kern.ipc.maxsockets
netstat -m | head -4
vmstat -z | head -1; vmstat -z | grep -iE 'socket|tcpcb|inpcb'
netstat -anL | grep 5000
```

`procstat -f | wc -l` counts the server's descriptors; `kern.openfiles` counts
them system-wide and should be roughly twice as large, since both endpoints of
every loopback connection live on this host.

**8. Release and repeat.** Ctrl-C in pane 2, wait for
`releasing N connections`, then allow about 10 seconds for TIME_WAIT to drain
before the next count. Skipping this inflates four-tuple pressure and produces
establishment times tens of seconds too high, which is a measurement artifact
rather than a scaling limit.

Repeat steps 6–8 for 20000, 30000, 40000, 50000, 60000 and 70000.

**9. Compare against the unmodified server.** Stop `bonus_server`, then:

```sh
limits -n 300000 ./exchange_server 127.0.0.1 5000 > /dev/null &
limits -n 200000 ./conn_gen 10000
netstat -anL | grep 5000
netstat -sp tcp | grep -i -A1 'listen queue'
```

The original stops after roughly 25 connections with
`Connection reset by peer`, and `netstat -anL` shows a backlog of `0/0/16`
against the modified server's `0/0/4096`.

**10. Clean up.**

```sh
pkill -f bonus_server; pkill -f exchange_server; pkill -f conn_gen
tmux kill-session -t bonus
```

Only a smaller run is needed to confirm the bonus code works. Without root or
system tuning:

```sh
./bonus_server 127.0.0.1 5000 -q &
sleep 1
./conn_gen 1000
```

Details and measurements are in `report.pdf`.

## Directory layout

```
server/run-server           launcher for the Exchange Server
client/run-trader           launcher for the Trader Client
client/run-market-data      launcher for the Market-Data Client
src/server.cpp              Exchange Server
src/client.cpp              Trader Client
src/mdclient.cpp            Market-Data Client
bonus/server.cpp            scalability variant of the server
bonus/conn_gen.cpp          client-generation program
bonus/client.cpp            unchanged copy, so bonus/ builds standalone
bonus/mdclient.cpp          unchanged copy
Makefile
README.md
report.pdf
```
