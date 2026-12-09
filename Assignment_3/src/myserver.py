#!/usr/bin/env python3
"""HTTP file server (Part D) over our own TCP; one connection at a time."""

import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..","src"))
from packet import RawSocket
from rawtcp import TCPTimeout, accept

HEAD_TIMEOUT = 10.0
CONTENT_TYPES = {
    b".html": "text/html", b".htm": "text/html", b".txt": "text/plain",
    b".css": "text/css", b".js": "application/javascript", b".json": "application/json",
    b".png": "image/png", b".jpg": "image/jpeg", b".jpeg": "image/jpeg",
    b".gif": "image/gif", b".pdf": "application/pdf",
}
REASONS = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found",
           501: "Not Implemented"}


def read_head(conn) -> bytes | None:
    """Return the request head, or None if it is not complete within 10 s."""
    deadline = time.monotonic() + HEAD_TIMEOUT
    data = bytearray()
    while b"\r\n\r\n" not in data:
        try:
            chunk = conn.recv(deadline - time.monotonic())
        except TCPTimeout:
            return None
        if not chunk:
            return None  # the client closed before finishing its request
        data += chunk
    return bytes(data.split(b"\r\n\r\n")[0])


def choose(head: bytes, docroot: bytes):
    """Apply Table 4 in order; return (status, method, file to send)."""
    m = re.fullmatch(rb"([^ ]+) ([^ ]+) HTTP/[0-9]\.[0-9]", head.split(b"\r\n")[0])
    if not m or not m.group(2).startswith(b"/"):
        return 400, None, None
    method, target = m.groups()
    if method not in (b"GET", b"HEAD"):
        return 501, method, None
    path = target.split(b"?")[0]  # the query string is ignored
    if b".." in path.split(b"/"):
        return 403, method, None
    file = os.path.join(docroot, path.lstrip(b"/"))
    if path.endswith(b"/") or os.path.isdir(file):
        file = os.path.join(file, b"index.html")
    if not os.path.isfile(file):
        return 404, method, None
    return 200, method, file


def serve(conn, docroot: bytes) -> None:
    head = read_head(conn)
    if head is None:
        return  # close without a response
    status, method, file = choose(head, docroot)
    content_type = "text/html"
    if status == 200:
        try:
            with open(file, "rb") as f:
                body = f.read()
            content_type = CONTENT_TYPES.get(os.path.splitext(file)[1].lower(),
                                             "application/octet-stream")
        except OSError:
            status = 404
    if status != 200:
        body = f"<html><body><h1>{status} {REASONS[status]}</h1></body></html>\n".encode()
    response = (f"HTTP/1.1 {status} {REASONS[status]}\r\n"
                f"Content-Length: {len(body)}\r\n"
                f"Content-Type: {content_type}\r\n"
                "Connection: close\r\n\r\n").encode()
    conn.send_all(response if method == b"HEAD" else response + body)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", type=int, default=8080, dest="port")
    parser.add_argument("-d", default="./www", dest="docroot")
    parser.add_argument("--log")
    args = parser.parse_args()
    sock = RawSocket(args.log)
    while True:
        try:
            conn = accept(sock, args.port)
            serve(conn, os.fsencode(args.docroot))
            conn.close()
        except Exception as e:  # a misbehaving client must never stop the server
            print(f"server: {e}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
