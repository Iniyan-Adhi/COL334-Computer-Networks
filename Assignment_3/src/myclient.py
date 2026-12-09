#!/usr/bin/env python3

import argparse
import socket
import sys
import re
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..","src"))
from packet import RawSocket
from rawtcp import connect, TCPError

RECV_TIMEOUT = 10.0
MAX_HEADER_BYTES = 65536
HEX = b"0123456789abcdefABCDEF"


class ResponseError(Exception):
    """The server's answer is malformed or ended before it was complete."""

def fail(message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


# ---- command line and URL ---------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(prog="run-client")
    p.add_argument("url", help="http://HOST[:PORT][/PATH]")
    p.add_argument("-o", dest="outfile", metavar="OUTFILE", help="where to save the body")
    p.add_argument("--log", dest="logfile", metavar="LOGFILE", help="packet log file")
    return p.parse_args()


def parse_url(url):
    # Preserve the authority and request target exactly as written in the URL.
    match = re.fullmatch(
        r"http://(([^/?#:@\s\[\]]+)(?::([0-9]+))?)([/?][^#\s]*)?(?:#[^\s]*)?",
        url, re.IGNORECASE,
    )
    if not match:
        fail(f"URL must look like http://HOST[:PORT][/PATH], got {url!r}")
    authority, host, port_text, target = match.group(1, 2, 3, 4)
    try:
        port = int(port_text) if port_text is not None else 80
    except ValueError:
        fail(f"invalid port in {url!r}")
    if not 1 <= port <= 65535:
        fail(f"invalid port in {url!r}")
    if not target or target.startswith("?"):
        target = "/" + (target or "")
    return host, port, target, authority


def parse_head(head: bytes):
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    parts = status_line.split(None, 2)
    if (len(parts) < 2 or not parts[0].startswith("HTTP/")
            or not (len(parts[1]) == 3 and parts[1].isascii() and parts[1].isdigit())):
        raise ResponseError(f"bad status line: {status_line!r}")
    headers = {}
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if sep:
            headers[name.strip().lower()] = value.strip()
    return status_line, int(parts[1]), headers


class ChunkedDecoder:

    def __init__(self):
        self.buf = bytearray()
        self.out = bytearray()
        self.state = "size"
        self.remaining = 0
        self.done = False

    def feed(self, data: bytes) -> None:
        self.buf += data
        while not self.done:
            if self.state == "size":
                i = self.buf.find(b"\r\n")
                if i < 0:
                    return
                digits = bytes(self.buf[:i]).split(b";")[0].strip()  # drop extensions
                if not digits or any(c not in HEX for c in digits):
                    raise ResponseError(f"bad chunk size line: {bytes(self.buf[:i])!r}")
                del self.buf[:i + 2]
                self.remaining = int(digits, 16)
                self.state = "data" if self.remaining else "trailer"
            elif self.state == "data":
                if not self.buf:
                    return
                take = min(self.remaining, len(self.buf))
                self.out += self.buf[:take]
                del self.buf[:take]
                self.remaining -= take
                if self.remaining == 0:
                    self.state = "crlf"
            elif self.state == "crlf":
                if len(self.buf) < 2:
                    return
                if self.buf[:2] != b"\r\n":
                    raise ResponseError("chunk data not followed by CRLF")
                del self.buf[:2]
                self.state = "size"
            else:  # trailer: header lines until an empty line
                i = self.buf.find(b"\r\n")
                if i < 0:
                    return
                line = bytes(self.buf[:i])
                del self.buf[:i + 2]
                if line == b"":
                    self.done = True


def read_response(conn):
    buf = bytearray()
    while (end := buf.find(b"\r\n\r\n")) < 0:
        if len(buf) > MAX_HEADER_BYTES:
            raise ResponseError("response headers too large")
        data = conn.recv(RECV_TIMEOUT)
        if not data:
            raise ResponseError("connection closed before the headers were complete")
        buf += data
    status_line, status, headers = parse_head(bytes(buf[:end]))
    print(status_line, file=sys.stderr)
    rest = bytes(buf[end + 4:])

    # 2. Work out where the body ends.
    if status < 200 or status in (204, 304):
        return status, b""

    codings = [c.strip() for c in headers.get("transfer-encoding", "").lower().split(",")]
    if codings[-1] == "chunked":
        dec = ChunkedDecoder()
        dec.feed(rest)
        while not dec.done:
            data = conn.recv(RECV_TIMEOUT)
            if not data:
                raise ResponseError("connection closed in the middle of a chunked body")
            dec.feed(data)
        return status, bytes(dec.out)

    if "content-length" in headers:
        value = headers["content-length"]
        if not (value.isascii() and value.isdigit()):
            raise ResponseError(f"bad Content-Length: {value!r}")
        length = int(value)
        body = bytearray(rest)
        while len(body) < length:
            data = conn.recv(RECV_TIMEOUT)
            if not data:
                raise ResponseError(f"body ended after {len(body)} of {length} bytes")
            body += data
        return status, bytes(body[:length])

    body = bytearray(rest)
    while data := conn.recv(RECV_TIMEOUT):
        body += data
    return status, bytes(body)




def main():
    args = parse_args()
    host, port, target, host_header = parse_url(args.url)

    try:
        ip = socket.gethostbyname(host)
    except (socket.gaierror, UnicodeError):
        fail(f"cannot resolve {host}")


    request = (
        f"GET {target} HTTP/1.1\r\n"
        f"Host: {host_header}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode()

    try:
        sock = RawSocket(args.logfile)
        conn = connect(sock, ip, port)
        conn.send_all(request)
        status, body = read_response(conn)
    except (TCPError, ResponseError, OSError) as e:
        fail(e)

    try:
        conn.close()
    except TCPError:
        pass

    try:
        if args.outfile is None:
            sys.stdout.buffer.write(body)
            sys.stdout.buffer.flush()
        else:
            with open(args.outfile, "wb") as f:
                f.write(body)
    except OSError as e:
        fail(f"cannot write output: {e}")

    sys.exit(0 if 200 <= status < 300 else 1)


if __name__ == "__main__":
    main()
