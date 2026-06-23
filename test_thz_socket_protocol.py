import struct
import unittest

from thz_socket_protocol import (
    receive_control_response,
    receive_exactly,
    unpack_values,
)


class FakeSocket:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def recv(self, byte_count):
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if len(chunk) <= byte_count:
            return chunk
        self.chunks.insert(0, chunk[byte_count:])
        return chunk[:byte_count]


class THzSocketProtocolTests(unittest.TestCase):
    def test_bool_control_response_is_one_byte_not_eight(self):
        payload = receive_control_response(FakeSocket([b"\x01"]), "?", 8)
        self.assertEqual(unpack_values("?", payload), [True])

    def test_integer_control_response_is_four_bytes_not_thirty_two(self):
        expected = 1504
        payload = receive_control_response(
            FakeSocket([struct.pack("i", expected)]), "i", 32
        )
        self.assertEqual(unpack_values("i", payload), [expected])

    def test_exact_array_response_can_arrive_in_multiple_chunks(self):
        values = [1.0, 2.0, 3.0]
        packed = struct.pack("ddd", *values)
        payload = receive_exactly(
            FakeSocket([packed[:5], packed[5:13], packed[13:]]), len(packed)
        )
        self.assertEqual(unpack_values("d", payload), values)


if __name__ == "__main__":
    unittest.main()
