"""Unit tests for the framing layer (protocol.py).

Run from the Codes directory:  python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import protocol


def frame(body):
    return protocol.LENGTH.pack(len(body)) + body


class FramingTests(unittest.TestCase):
    def test_round_trip(self):
        message = protocol.make_request("LOGIN_REQUEST", "req-1", {"user_id": "u1", "name": "Alice"})
        buffer = protocol.FrameBuffer()
        buffer.feed(protocol.encode_message(message))
        self.assertEqual(buffer.next_message(), message)
        self.assertIsNone(buffer.next_message())

    def test_fragmentation_one_byte_at_a_time(self):
        message = protocol.make_request("LIST_QUIZZES_REQUEST", "req-2")
        data = protocol.encode_message(message)
        buffer = protocol.FrameBuffer()
        for i in range(len(data) - 1):
            buffer.feed(data[i : i + 1])
            self.assertIsNone(buffer.next_message())     # not complete yet
        buffer.feed(data[-1:])
        self.assertEqual(buffer.next_message(), message)  # decoded exactly once
        self.assertIsNone(buffer.next_message())

    def test_coalescing_three_frames_in_one_chunk(self):
        messages = [protocol.make_request("LIST_ROOMS_REQUEST", "req-%d" % i) for i in range(3)]
        buffer = protocol.FrameBuffer()
        buffer.feed(b"".join(protocol.encode_message(m) for m in messages))
        self.assertEqual([buffer.next_message() for _ in range(3)], messages)
        self.assertIsNone(buffer.next_message())

    def test_length_counts_bytes_not_characters(self):
        message = protocol.make_request("LOGIN_REQUEST", "req-1", {"user_id": "u1", "name": "livee"})
        data = protocol.encode_message(message)
        self.assertEqual(protocol.LENGTH.unpack(data[:4])[0], len(data) - 4)
        buffer = protocol.FrameBuffer()
        buffer.feed(data)
        self.assertEqual(buffer.next_message()["payload"]["name"], "livee")

    def test_zero_length_is_fatal(self):
        buffer = protocol.FrameBuffer()
        buffer.feed(protocol.LENGTH.pack(0))
        with self.assertRaises(protocol.ProtocolError) as caught:
            buffer.next_message()
        self.assertTrue(caught.exception.fatal)

    def test_oversized_length_is_fatal_before_payload_arrives(self):
        buffer = protocol.FrameBuffer()
        buffer.feed(protocol.LENGTH.pack(protocol.MAX_PAYLOAD + 1))
        with self.assertRaises(protocol.ProtocolError) as caught:
            buffer.next_message()
        self.assertTrue(caught.exception.fatal)

    def test_bad_payloads_are_not_fatal_and_next_frame_survives(self):
        good = protocol.make_request("LIST_QUIZZES_REQUEST", "req-9")
        for body in (b"\xff\xfe\xfd", b"{not json", b"[1, 2, 3]", b'"text"'):
            buffer = protocol.FrameBuffer()
            buffer.feed(frame(body) + protocol.encode_message(good))
            with self.assertRaises(protocol.ProtocolError) as caught:
                buffer.next_message()
            self.assertFalse(caught.exception.fatal)
            self.assertEqual(buffer.next_message(), good)

    def test_encode_rejects_oversized_message(self):
        with self.assertRaises(ValueError):
            protocol.encode_message(protocol.make_request("X", "req-1", {"data": "a" * protocol.MAX_PAYLOAD}))


class EnvelopeTests(unittest.TestCase):
    def test_valid_envelopes(self):
        self.assertIsNone(protocol.check_envelope(protocol.make_request("T", "req-1")))
        self.assertIsNone(protocol.check_envelope(protocol.make_event("T", "evt-1")))
        self.assertIsNone(protocol.check_envelope(protocol.make_error("req-1", "CODE", "text")))

    def test_invalid_envelopes(self):
        base = protocol.make_request("T", "req-1")
        for field, value in (("version", 2), ("version", "1"), ("type", 5), ("payload", []),
                             ("payload", None), ("request_id", 7), ("event_id", 7)):
            broken = dict(base)
            broken[field] = value
            self.assertIsNotNone(protocol.check_envelope(broken), (field, value))
        for field in ("version", "type", "payload"):
            broken = dict(base)
            del broken[field]
            self.assertIsNotNone(protocol.check_envelope(broken), field)

    def test_response_type_name(self):
        self.assertEqual(protocol.response_type("LOGIN_REQUEST"), "LOGIN_RESPONSE")


if __name__ == "__main__":
    unittest.main()
