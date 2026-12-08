"""Route auxiliary connections without terminating or modifying their TLS."""
import logging
import socket
import threading
import time


def clienthello_sni(data):
    """Return SNI, '' for no SNI, or None when more bytes are required."""
    handshake = bytearray()
    offset = 0
    while True:
        if offset + 5 > len(data):
            return None
        record_type = data[offset]
        size = int.from_bytes(data[offset + 3:offset + 5], 'big')
        if size > 18432 or record_type != 22:
            raise ValueError('Expected a TLS handshake record')
        if offset + 5 + size > len(data):
            return None
        handshake.extend(data[offset + 5:offset + 5 + size])
        offset += 5 + size
        if len(handshake) >= 4:
            if handshake[0] != 1:
                raise ValueError('Expected ClientHello')
            required = 4 + int.from_bytes(handshake[1:4], 'big')
            if required > 65536:
                raise ValueError('ClientHello exceeds diagnostic limit')
            if len(handshake) >= required:
                break
    body = bytes(handshake[4:required])
    pos = 34

    def take(size):
        nonlocal pos
        if pos + size > len(body):
            raise ValueError('Truncated ClientHello field')
        value = body[pos:pos + size]
        pos += size
        return value

    if len(body) < pos:
        raise ValueError('Truncated ClientHello')
    take(take(1)[0])
    take(int.from_bytes(take(2), 'big'))
    take(take(1)[0])
    if pos == len(body):
        return ''
    extensions_size = int.from_bytes(take(2), 'big')
    extensions_end = pos + extensions_size
    if extensions_end != len(body):
        raise ValueError('Incorrect extensions length')
    while pos < extensions_end:
        kind = int.from_bytes(take(2), 'big')
        value = take(int.from_bytes(take(2), 'big'))
        if kind != 0:
            continue
        if len(value) < 2 or int.from_bytes(value[:2], 'big') != len(value) - 2:
            raise ValueError('Incorrect SNI list length')
        index = 2
        while index < len(value):
            if index + 3 > len(value):
                raise ValueError('Truncated SNI entry')
            name_type = value[index]
            length = int.from_bytes(value[index + 1:index + 3], 'big')
            index += 3
            if index + length > len(value):
                raise ValueError('Truncated SNI hostname')
            name = value[index:index + length]
            index += length
            if name_type == 0:
                return name.decode('ascii').lower()
    return ''


def peek_sni(conn):
    previous_timeout = conn.gettimeout()
    conn.settimeout(5)
    deadline = time.monotonic() + 5
    try:
        while time.monotonic() < deadline:
            raw = conn.recv(65536, socket.MSG_PEEK)
            if not raw:
                raise EOFError('Peer closed before ClientHello')
            host = clienthello_sni(raw)
            if host is not None:
                return host
            time.sleep(0.01)
        raise TimeoutError('Incomplete ClientHello after 5 seconds')
    finally:
        conn.settimeout(previous_timeout)


def tunnel_auxiliary(conn, addr, intercept_s3=True):
    host = peek_sni(conn)
    if not host or (intercept_s3 and host == 'assistant-s3-pa.googleapis.com'):
        return False
    # Only the Google API hosts redirected by the existing DNS script are routed.
    if not host.endswith('.googleapis.com'):
        raise ValueError('Unexpected auxiliary SNI: ' + host)
    logging.info('[tunnel] peer=%s host=%s direct Google TLS', addr, host)
    upstream = socket.create_connection((host, 443), timeout=10)
    upstream.settimeout(120)
    conn.settimeout(120)

    def pipe(source, dest):
        try:
            while True:
                chunk = source.recv(65536)
                if not chunk:
                    break
                dest.sendall(chunk)
        except OSError as error:
            logging.info('[tunnel] host=%s end=%s', host, error)
        finally:
            try:
                dest.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    worker = threading.Thread(target=pipe, args=(conn, upstream), daemon=True)
    worker.start()
    try:
        pipe(upstream, conn)
    finally:
        upstream.close()
        conn.close()
        worker.join(timeout=1)
        logging.info('[tunnel] closed host=%s', host)
    return True
