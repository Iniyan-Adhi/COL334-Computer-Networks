"""TCP over a raw socket: handshake, reliable transfer, Reno congestion control, close."""

import random
import socket
import time

from packet import ACK, FIN, MSS, PSH, RST, SYN, RawSocket, Segment

WINDOW = 65535           # T11: fixed advertised window
HANDSHAKE_RETRY = 0.75   # T7: resend SYN / SYN-ACK within 1 s ...
HANDSHAKE_LIMIT = 6.5    # ... and keep trying for at least 6 s
MIN_RTO, MAX_RTO = 0.2, 1.0  # T10: retransmission timeout of at most 1 s
GIVE_UP = 10.0           # T10: give up after 10 s without any new ACK
FIN_RETRY, FIN_LIMIT = 0.5, 2.0  # T9
# Multiplicative decrease for this Reno-style controller: retain 62.5% on loss.
# The former 70% setting took too much bandwidth against competing CUBIC flows.
BETA = 0.625


class TCPError(Exception):
    pass


class TCPTimeout(TCPError):
    pass


class TCPReset(TCPError):
    pass


def unwrap(wire: int, near: int) -> int:
    """Turn a 32-bit sequence number into the full number closest to `near`.

    Internally sequence numbers are plain integers that never wrap around;
    only the copies on the wire are taken modulo 2**32.
    """
    return near + (wire - near + 2**31) % 2**32 - 2**31


def matcher(local_ip, local_port, remote_ip, remote_port):
    """T5: a test for 'this packet belongs to our connection'."""
    return lambda s: (s.src, s.sport, s.dst, s.dport) == (remote_ip, remote_port, local_ip, local_port)


class Connection:
    def __init__(self, sock: RawSocket, local_ip, local_port, remote_ip, remote_port,
                 iss: int, irs: int, peer_mss: int | None, peer_win: int):
        self.sock = sock
        self.local_ip, self.local_port = local_ip, local_port
        self.remote_ip, self.remote_port = remote_ip, remote_port
        self.mine = matcher(local_ip, local_port, remote_ip, remote_port)
        self.mss = min(MSS, peer_mss or 536)  # 536 is the default without the option

        # Sending: snd_una = oldest unacknowledged byte, snd_nxt = next byte to
        # send, snd_max = highest byte sent so far (snd_nxt drops back after a timeout).
        self.snd_una = self.snd_nxt = self.snd_max = iss + 1  # the SYN used one number
        self.peer_win = peer_win
        self.data, self.base = b"", self.snd_una  # buffer being sent; base = seq of data[0]
        self.fin_sent = False
        self.timer = None  # retransmission deadline while data is unacknowledged
        self.last_progress = time.monotonic()
        self.rto, self.srtt, self.rttvar = MAX_RTO, None, 0.0
        self.timing = None  # (seq, time sent) of one segment being timed for RTT

        # Reno congestion control, in bytes.
        self.cwnd = 2 * self.mss
        self.ssthresh = WINDOW
        self.dupacks = 0
        self.recover = None  # snd_max when fast recovery began; None outside it

        # Receiving.
        self.rcv_nxt = irs + 1
        self.received = bytearray()  # in-order bytes not yet read by HTTP
        self.out_of_order = {}       # seq -> payload, for segments after a gap
        self.peer_fin = False

    # ---- sending segments -------------------------------------------------

    def _send(self, seq: int, flags: int, payload: bytes = b"") -> None:
        self.sock.send(Segment(self.local_ip, self.remote_ip, self.local_port, self.remote_port,
                               seq % 2**32, self.rcv_nxt % 2**32, flags, WINDOW, payload))

    def _send_data(self, seq: int) -> int:
        start = seq - self.base
        chunk = self.data[start:start + self.mss]
        self._send(seq, ACK | PSH, chunk)
        return len(chunk)

    def _retransmit(self) -> None:
        self._send_data(self.snd_una)
        self.timer = time.monotonic() + self.rto
        self.timing = None  # Karn: never time a retransmitted segment

    def send_all(self, data: bytes) -> None:
        """Send data and return once the peer has acknowledged all of it."""
        self.data, self.base = data, self.snd_una
        end = self.base + len(data)
        self.last_progress = time.monotonic()
        while self.snd_una < end:
            # T10: in flight never exceeds the congestion or the peer's window.
            while self.snd_nxt < end:
                size = min(self.mss, end - self.snd_nxt)
                if self.snd_nxt + size - self.snd_una > min(self.cwnd, self.peer_win):
                    break
                now = time.monotonic()
                if self.snd_nxt == self.snd_max and self.timing is None:
                    self.timing = (self.snd_nxt + size, now)
                self.snd_nxt += self._send_data(self.snd_nxt)
                self.snd_max = max(self.snd_max, self.snd_nxt)
                if self.timer is None:
                    self.timer = now + self.rto
            now = time.monotonic()
            if now - self.last_progress >= GIVE_UP:
                raise TCPTimeout("nothing acknowledged for 10 s")
            if self.timer is not None and now >= self.timer:
                self._on_timeout()
                continue
            wake = self.last_progress + GIVE_UP
            if self.timer is not None:
                wake = min(wake, self.timer)
            self._wait(wake - now)

    def _on_timeout(self) -> None:
        # Shrink the threshold, restart slow start, and go back to the oldest
        # unacknowledged byte (the send loop resends from there).
        self.ssthresh = max(int((self.snd_max - self.snd_una) * BETA), 2 * self.mss)
        self.cwnd = self.mss
        self.recover, self.dupacks, self.timing = None, 0, None
        self.snd_nxt = self.snd_una
        self.timer = None
        self.rto = min(2 * self.rto, MAX_RTO)  # back off

    # ---- receiving segments ------------------------------------------------

    def _wait(self, timeout: float) -> None:
        """Wait for one packet of this connection and process it."""
        seg = self.sock.receive(timeout, self.mine)
        if seg is None:
            return
        if seg.flags & RST:
            raise TCPReset("connection reset by peer")  # T8
        if seg.flags & SYN:
            # A repeated SYN-ACK means our handshake ACK was lost: send it again.
            if seg.flags & ACK:
                self._send(self.snd_nxt, ACK)
            return
        if seg.flags & ACK:
            self._on_ack(seg)
        if seg.payload or seg.flags & FIN:
            self._on_data(seg)

    def _on_ack(self, seg: Segment) -> None:
        ack = unwrap(seg.ack, self.snd_una)
        if not self.snd_una <= ack <= self.snd_max:
            return  # acknowledges something we never sent
        duplicate = (ack == self.snd_una < self.snd_max and not self.fin_sent
                     and not seg.payload and not seg.flags & FIN and seg.win == self.peer_win)
        self.peer_win = seg.win
        if ack > self.snd_una:
            self._on_new_ack(ack)
        elif duplicate:
            self._on_duplicate_ack()

    def _on_new_ack(self, ack: int) -> None:
        acked = ack - self.snd_una
        now = time.monotonic()
        self.snd_una = ack
        self.snd_nxt = max(self.snd_nxt, ack)  # after a timeout the peer may already have more
        self.dupacks = 0
        self.last_progress = now
        self.timer = now + self.rto if self.snd_una < self.snd_max else None
        if self.timing and ack >= self.timing[0]:
            self._update_rto(now - self.timing[1])
            self.timing = None

        if self.recover is not None:
            if ack >= self.recover:  # everything sent before the loss is acked
                self.cwnd = self.ssthresh
                self.recover = None
            else:  # partial ACK: the next segment was lost too (NewReno)
                self._retransmit()
                self.cwnd = max(self.cwnd - acked + self.mss, self.mss)
        elif self.cwnd < self.ssthresh:
            self.cwnd += min(acked, 2 * self.mss)  # slow start: doubles each round trip
        else:
            self.cwnd += max(1, self.mss * acked // self.cwnd)  # about +1 MSS per round trip

    def _on_duplicate_ack(self) -> None:
        self.dupacks += 1
        if self.recover is not None:
            self.cwnd += self.mss  # each duplicate means a segment has left the network
        elif self.dupacks == 3:  # fast retransmit, then fast recovery
            self.ssthresh = max(int((self.snd_max - self.snd_una) * BETA), 2 * self.mss)
            self.cwnd = self.ssthresh + 3 * self.mss
            self.recover = self.snd_max
            self._retransmit()

    def _update_rto(self, rtt: float) -> None:
        # RFC 6298 smoothed round-trip time, clamped to [MIN_RTO, MAX_RTO].
        if self.srtt is None:
            self.srtt, self.rttvar = rtt, rtt / 2
        else:
            self.rttvar = 0.75 * self.rttvar + 0.25 * abs(self.srtt - rtt)
            self.srtt = 0.875 * self.srtt + 0.125 * rtt
        self.rto = min(MAX_RTO, max(MIN_RTO, self.srtt + 4 * self.rttvar))

    def _on_data(self, seg: Segment) -> None:
        seq = unwrap(seg.seq, self.rcv_nxt)
        if seg.payload:
            if seq <= self.rcv_nxt:  # in order (old bytes, if any, are skipped)
                self._deliver(seg.payload[self.rcv_nxt - seq:])
                # The gap may now be filled: move buffered segments across.
                for start in sorted(self.out_of_order):
                    if start > self.rcv_nxt:
                        break
                    self._deliver(self.out_of_order.pop(start)[self.rcv_nxt - start:])
            elif seq < self.rcv_nxt + WINDOW:  # T12: keep out-of-order data
                self.out_of_order[seq] = seg.payload
        if seg.flags & FIN and seq + len(seg.payload) == self.rcv_nxt:
            self.rcv_nxt += 1  # the FIN uses one sequence number
            self.peer_fin = True
        self._send(self.snd_nxt, ACK)  # T11: ACK every segment, even duplicates

    def _deliver(self, data: bytes) -> None:
        self.received += data
        self.rcv_nxt += len(data)

    def recv(self, timeout: float) -> bytes:
        """Return the bytes received so far, b'' once the peer has closed."""
        deadline = time.monotonic() + timeout
        while not self.received and not self.peer_fin:
            if time.monotonic() >= deadline:
                raise TCPTimeout("receive timed out")
            self._wait(deadline - time.monotonic())
        data = bytes(self.received)
        self.received.clear()
        return data

    def close(self) -> None:
        """T9: send FIN until acknowledged and wait for the peer's FIN; at most 2 s."""
        fin_seq = self.snd_nxt
        self.snd_nxt = self.snd_max = fin_seq + 1  # FIN uses one sequence number
        self.fin_sent = True
        deadline = time.monotonic() + FIN_LIMIT
        resend = 0.0
        while True:
            now = time.monotonic()
            fin_acked = self.snd_una == self.snd_max
            if (fin_acked and self.peer_fin) or now >= deadline:
                return
            if not fin_acked and now >= resend:
                self._send(fin_seq, FIN | ACK)
                resend = now + FIN_RETRY
            self._wait((deadline if fin_acked else min(deadline, resend)) - now)


def _handshake(sock: RawSocket, first: Segment, mine, deadline: float) -> Segment | None:
    """Send `first` (a SYN or SYN-ACK) every HANDSHAKE_RETRY seconds until a
    packet of this connection arrives or the deadline passes (T7)."""
    while time.monotonic() < deadline:
        sock.send(first)
        retry = min(time.monotonic() + HANDSHAKE_RETRY, deadline)
        while time.monotonic() < retry:
            reply = sock.receive(retry - time.monotonic(), mine)
            if reply:
                return reply
    return None


def connect(sock: RawSocket, remote_ip: str, remote_port: int) -> Connection:
    """Client side of the three-way handshake."""
    # Ask the routing table which local address reaches the server. Connecting a
    # UDP socket only performs the route lookup; it sends nothing.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((remote_ip, remote_port))
        local_ip = probe.getsockname()[0]
    local_port = random.randint(61000, 65535)  # T13
    iss = random.getrandbits(32)                # T6
    mine = matcher(local_ip, local_port, remote_ip, remote_port)
    syn = Segment(local_ip, remote_ip, local_port, remote_port, iss, 0, SYN)
    deadline = time.monotonic() + HANDSHAKE_LIMIT
    while reply := _handshake(sock, syn, mine, deadline):
        if reply.flags & RST:
            raise TCPReset("connection refused")
        if reply.flags & (SYN | ACK) == SYN | ACK and reply.ack == (iss + 1) % 2**32:
            conn = Connection(sock, local_ip, local_port, remote_ip, remote_port,
                              iss, reply.seq, reply.mss, reply.win)
            conn._send(conn.snd_nxt, ACK)
            return conn
    raise TCPTimeout("no answer to SYN")


def accept(sock: RawSocket, port: int) -> Connection:
    """Server side: wait for a SYN to `port` and complete the handshake."""
    while True:
        syn = sock.receive(None, lambda s: s.dport == port and s.flags & (SYN | ACK | RST) == SYN)
        if syn is None:
            continue
        # Reply from the address the SYN was sent to.
        iss = random.getrandbits(32)
        mine = matcher(syn.dst, port, syn.src, syn.sport)
        syn_ack = Segment(syn.dst, syn.src, port, syn.sport, iss, (syn.seq + 1) % 2**32, SYN | ACK)
        deadline = time.monotonic() + HANDSHAKE_LIMIT
        while reply := _handshake(sock, syn_ack, mine, deadline):
            if reply.flags & RST:
                break  # give up on this client
            if reply.flags & (SYN | ACK) == ACK and reply.ack == (iss + 1) % 2**32:
                conn = Connection(sock, syn.dst, port, syn.src, syn.sport,
                                  iss, syn.seq, syn.mss, reply.win)
                if reply.payload or reply.flags & FIN:
                    conn._on_data(reply)  # the request may ride on the final ACK
                return conn
            # Anything else (e.g. a repeated SYN): send the SYN-ACK again.
