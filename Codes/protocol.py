"""Application-layer protocol shared by server.py and client.py.

TCP gives a byte stream, not messages (Lab 5), so every application message
is sent as one frame:

    4-byte unsigned length N (network byte order, "!I") + N bytes of UTF-8 JSON

The JSON value is always one object (the "envelope") with these fields:

    version     integer, always 1
    type        string, e.g. "LOGIN_REQUEST"
    request_id  string in requests and in their direct responses, otherwise null
    event_id    string in server-initiated events, otherwise null
    payload     object with the message-specific fields (may be empty)
"""

import json
import struct

PROTOCOL_VERSION = 1
LENGTH = struct.Struct("!I")      # ! = network byte order, I = unsigned 32-bit
MAX_PAYLOAD = 65536               # largest JSON payload accepted, in bytes

# A successful reply replaces _REQUEST with _RESPONSE. A failed reply uses
# ERROR_RESPONSE.
REQUEST_TYPES = (
    "LOGIN_REQUEST",
    "LIST_QUIZZES_REQUEST",
    "LIST_ROOMS_REQUEST",
    "CREATE_ROOM_REQUEST",
    "JOIN_ROOM_REQUEST",
    "PLAYER_LIST_REQUEST",
    "READY_REQUEST",
    "START_QUIZ_REQUEST",
    "ANSWER_REQUEST",
    "LEADERBOARD_REQUEST",
    "LEAVE_ROOM_REQUEST",
    "LOGOUT_REQUEST",
)

ERROR_RESPONSE = "ERROR_RESPONSE"

# Events carry an event ID. The client that sent a request can also receive
# an event, as the host does when starting a quiz.
EVENT_TYPES = (
    "PLAYER_STATUS_EVENT",
    "ROOM_CLOSED_EVENT",
    "QUIZ_STARTED_EVENT",
    "QUESTION_EVENT",
    "QUESTION_RESULT_EVENT",
    "QUIZ_FINISHED_EVENT",
    "SERVER_SHUTDOWN_EVENT",
)


class ProtocolError(Exception):
    """A received frame is not a valid application message.

    fatal is True when the frame boundary can no longer be trusted (bad
    length), so the connection must be closed. It is False when the frame was
    removed completely and the next frame can still be read.
    """

    def __init__(self, text, fatal):
        super().__init__(text)
        self.fatal = fatal


def response_type(request_type):
    """LOGIN_REQUEST -> LOGIN_RESPONSE"""
    return request_type[: -len("REQUEST")] + "RESPONSE"


def make_request(message_type, request_id, payload=None):
    return {
        "version": PROTOCOL_VERSION,
        "type": message_type,
        "request_id": request_id,
        "event_id": None,
        "payload": payload or {},
    }


def make_response(message_type, request_id, payload=None):
    return {
        "version": PROTOCOL_VERSION,
        "type": message_type,
        "request_id": request_id,
        "event_id": None,
        "payload": payload or {},
    }


def make_error(request_id, code, text):
    return make_response(ERROR_RESPONSE, request_id, {"code": code, "message": text})


def make_event(message_type, event_id, payload=None):
    return {
        "version": PROTOCOL_VERSION,
        "type": message_type,
        "request_id": None,
        "event_id": event_id,
        "payload": payload or {},
    }


def encode_message(message):
    """Turn one message object into one frame (length prefix + JSON bytes)."""
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if not 1 <= len(body) <= MAX_PAYLOAD:
        raise ValueError("message payload size is outside the allowed range")
    return LENGTH.pack(len(body)) + body


def check_envelope(message):
    """Return None if the envelope fields are valid, otherwise a reason."""
    if type(message.get("version")) is not int or message["version"] != PROTOCOL_VERSION:
        return "unsupported or missing version"
    if not isinstance(message.get("type"), str):
        return "type must be a string"
    if not isinstance(message.get("payload"), dict):
        return "payload must be an object"
    for field in ("request_id", "event_id"):
        value = message.get(field)
        if value is not None and not isinstance(value, str):
            return field + " must be a string or null"
    return None


class FrameBuffer:
    """Per-connection receive buffer.

    recv() may return part of a frame or several frames at once, so the
    received bytes are appended here and complete frames are taken out one by
    one. Incomplete bytes stay in the buffer until more data arrives.
    """

    def __init__(self):
        self.data = bytearray()

    def feed(self, chunk):
        self.data.extend(chunk)

    def next_message(self):
        """Return the next complete message, or None if more bytes are needed."""
        if len(self.data) < LENGTH.size:
            return None
        length = LENGTH.unpack(self.data[: LENGTH.size])[0]
        if not 1 <= length <= MAX_PAYLOAD:
            # Reject the length as soon as we have the header.
            raise ProtocolError("invalid frame length %d" % length, fatal=True)
        if len(self.data) < LENGTH.size + length:
            return None
        body = bytes(self.data[LENGTH.size : LENGTH.size + length])
        # Consume the full frame before decoding so a bad payload leaves the next frame intact.
        del self.data[: LENGTH.size + length]
        try:
            message = json.loads(body.decode("utf-8"))
        except UnicodeDecodeError:
            raise ProtocolError("payload is not valid UTF-8", fatal=False)
        except ValueError:
            raise ProtocolError("payload is not valid JSON", fatal=False)
        if not isinstance(message, dict):
            raise ProtocolError("payload is not a JSON object", fatal=False)
        return message
