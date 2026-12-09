"""IPv4/TCP headers (build, parse, checksum) and the raw socket that carries them."""

from dataclasses import dataclass
import random
import select
import socket
import struct

FIN, SYN, RST, PSH, ACK = 0x01, 0x02, 0x04, 0x08, 0x10
MSS = 1460
TCP = socket.IPPROTO_TCP


@dataclass
class Segment:
    src: str
    dst: str
    sport: int
    dport: int
    seq: int
    ack: int
    flags: int
    win: int = 65535
    payload: bytes = b""
    mss: int | None = None  # value of the MSS option, if present
    ttl: int = 64
    ip_id: int = 0

    def log_line(self, direction: str) -> str:
        mss = "-" if self.mss is None else self.mss
        return (f"{direction} {self.src}:{self.sport} > {self.dst}:{self.dport} "
                f"ttl={self.ttl} id={self.ip_id} seq={self.seq} ack={self.ack} "
                f"flags=0x{self.flags:02x} win={self.win} len={len(self.payload)} mss={mss}")


def checksum(data: bytes) -> int:
    """16-bit one's-complement Internet checksum (RFC 1071)."""
    if len(data) % 2:
        data += b"\0"
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def pseudo_header(src: bytes, dst: bytes, tcp_length: int) -> bytes:
    return src + dst + struct.pack("!BBH", 0, TCP, tcp_length)


def build(seg: Segment) -> bytes:
    """Return the complete IPv4 datagram (both headers and checksums) for seg."""
    src, dst = socket.inet_aton(seg.src), socket.inet_aton(seg.dst)
    options = b"" if seg.mss is None else struct.pack("!BBH", 2, 4, seg.mss)
    offset = (20 + len(options)) // 4
    tcp = struct.pack("!HHIIBBHHH", seg.sport, seg.dport, seg.seq, seg.ack, offset << 4,
                      seg.flags, seg.win, 0, 0) + options + seg.payload
    tcp_sum = checksum(pseudo_header(src, dst, len(tcp)) + tcp)
    tcp = tcp[:16] + struct.pack("!H", tcp_sum) + tcp[18:]
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp), seg.ip_id, 0, seg.ttl,
                     TCP, 0, src, dst)
    ip = ip[:10] + struct.pack("!H", checksum(ip)) + ip[12:]
    return ip + tcp


def parse(raw: bytes) -> Segment | None:
    """Read the header fields of an IPv4/TCP datagram; None if it is malformed.

    Checksums are checked separately (checksums_ok) so that packets of other
    connections can be skipped cheaply first.
    """
    if len(raw) < 40 or raw[0] >> 4 != 4 or raw[9] != TCP:
        return None
    ihl = (raw[0] & 0x0F) * 4
    total = struct.unpack_from("!H", raw, 2)[0]
    if ihl < 20 or not ihl + 20 <= total <= len(raw):
        return None
    tcp = raw[ihl:total]
    data_offset = (tcp[12] >> 4) * 4
    if not 20 <= data_offset <= len(tcp):
        return None
    sport, dport, seq, ack, _, flags, win = struct.unpack_from("!HHIIBBH", tcp)
    return Segment(socket.inet_ntoa(raw[12:16]), socket.inet_ntoa(raw[16:20]), sport, dport,
                   seq, ack, flags, win, tcp[data_offset:], find_mss(tcp[20:data_offset]),
                   raw[8], struct.unpack_from("!H", raw, 4)[0])


def checksums_ok(raw: bytes) -> bool:
    """Both checksums of a datagram that parse() accepted are correct."""
    ihl = (raw[0] & 0x0F) * 4
    total = struct.unpack_from("!H", raw, 2)[0]
    tcp_sum = checksum(pseudo_header(raw[12:16], raw[16:20], total - ihl) + raw[ihl:total])
    return checksum(raw[:ihl]) == 0 and tcp_sum == 0


def find_mss(options: bytes) -> int | None:
    """Return the MSS option's value; every other option is skipped."""
    i = 0
    while i < len(options) and options[i] != 0:  # kind 0 ends the list
        if options[i] == 1:  # one-byte padding
            i += 1
            continue
        if i + 1 >= len(options) or options[i + 1] < 2:
            return None  # malformed: ignore the rest
        if options[i] == 2 and options[i + 1] == 4 and i + 4 <= len(options):
            return struct.unpack_from("!H", options, i + 2)[0]
        i += options[i + 1]
    return None


class RawSocket:
    """A raw IPv4 socket; we supply the IP header ourselves (IP_HDRINCL)."""

    def __init__(self, log_path: str | None = None):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, TCP)
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
        self.next_id = random.randint(1, 0xFFFF)
        self.log = open(log_path, "w") if log_path else None

    def send(self, seg: Segment) -> None:
        seg.ip_id = self.next_id
        self.next_id = self.next_id % 0xFFFF + 1  # never 0
        if seg.flags & SYN:
            seg.mss = MSS  # SYN and SYN-ACK carry exactly one option: MSS
        self.sock.sendto(build(seg), (seg.dst, 0))
        self._log("SEND", seg)

    def receive(self, timeout: float | None, wanted) -> Segment | None:
        """Wait up to timeout seconds for one packet.

        Return it if wanted(segment) is true and its checksums are valid,
        otherwise drop it silently and return None.
        """
        ready, _, _ = select.select([self.sock], [], [], None if timeout is None else max(0, timeout))
        if not ready:
            return None
        raw = self.sock.recv(65535)
        seg = parse(raw)
        if seg is None or not wanted(seg) or not checksums_ok(raw):
            return None
        self._log("RECV", seg)
        return seg

    def _log(self, direction: str, seg: Segment) -> None:
        if self.log:
            self.log.write(seg.log_line(direction) + "\n")
            self.log.flush()
