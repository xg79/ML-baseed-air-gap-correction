"""Socket response helpers for the legacy TeraSmart command protocol."""

import struct


def receive_exactly(sock, byte_count):
    chunks = []
    received = 0
    while received < byte_count:
        chunk = sock.recv(byte_count - received)
        if not chunk:
            raise ConnectionError(
                "THz socket closed after {} of {} bytes".format(
                    received, byte_count
                )
            )
        chunks.append(chunk)
        received += len(chunk)
    return b"".join(chunks)


def receive_control_response(sock, type_id, max_bytes):
    """Read one control response using max_bytes as recv buffer capacity."""
    payload = sock.recv(max_bytes)
    if not payload:
        raise ConnectionError(
            "THz returned no data for a {} control response".format(type_id)
        )
    value_size = struct.calcsize(type_id)
    complete_bytes = len(payload) - (len(payload) % value_size)
    if complete_bytes < value_size:
        raise ConnectionError(
            "THz returned {} byte(s), but {} needs {} byte(s)".format(
                len(payload), type_id, value_size
            )
        )
    return payload[:complete_bytes]


def unpack_values(type_id, payload):
    return [value[0] for value in struct.iter_unpack(type_id, payload)]
