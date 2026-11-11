"""Shared helpers for the server tests: a test question bank and a raw
socket test client that speaks the protocol directly."""

import os
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import protocol
import server as server_module
from server import QuizServer

server_module.log = lambda text: None       # keep the test output readable

ANSWERS = ["A", "B", "C", "D", "A"]


def make_quizzes():
    """Two quizzes of five questions; question ids QA1..QA5 and QB1..QB5."""
    quizzes = []
    for letter in ("A", "B"):
        questions = []
        for i in range(5):
            questions.append({
                "question_id": "Q%s%d" % (letter, i + 1),
                "text": "Question %s%d?" % (letter, i + 1),
                "options": {"A": "a", "B": "b", "C": "c", "D": "d"},
                "answer": ANSWERS[i],
                "time_limit": 5,
                "points": 100,
            })
        quizzes.append({
            "quiz_id": "quiz-" + letter.lower(),
            "title": "Quiz " + letter,
            "description": "Test quiz " + letter,
            "questions": questions,
        })
    return quizzes


def start_server():
    """Start a server on a free local port. Returns (server, accept thread)."""
    server = QuizServer("127.0.0.1", 0, make_quizzes())
    server.result_pause = 0.2
    server.start()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


class TestClient:
    def __init__(self, port, user_id=None, name=None):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.buffer = protocol.FrameBuffer()
        self.events = []            # events received while waiting for something else
        self.next_number = 1
        if user_id is not None:
            reply = self.request("LOGIN_REQUEST", {"user_id": user_id, "name": name or "name-" + user_id})
            assert reply["type"] == "LOGIN_RESPONSE", reply

    def send_raw(self, data):
        self.sock.sendall(data)

    def read_message(self, timeout=10.0):
        """Next message from the server; None if the connection was closed."""
        deadline = time.monotonic() + timeout
        while True:
            message = self.buffer.next_message()
            if message is not None:
                return message
            self.sock.settimeout(max(0.01, deadline - time.monotonic()))
            chunk = self.sock.recv(4096)
            if not chunk:
                return None
            self.buffer.feed(chunk)

    def request(self, message_type, payload=None):
        """Send a request and return its direct response (matched by request_id)."""
        request_id = "req-%d" % self.next_number
        self.next_number += 1
        self.send_raw(protocol.encode_message(protocol.make_request(message_type, request_id, payload)))
        while True:
            message = self.read_message()
            if message is None:
                raise ConnectionError("closed while waiting for a response")
            if message["request_id"] == request_id:
                return message
            self.events.append(message)

    def wait_event(self, message_type, timeout=10.0):
        """Return the next event of this type (earlier other events are dropped)."""
        while self.events:
            message = self.events.pop(0)
            if message["type"] == message_type:
                return message
        while True:
            message = self.read_message(timeout)
            if message is None:
                raise ConnectionError("closed while waiting for " + message_type)
            if message["type"] == message_type:
                return message

    def code(self, message_type, payload=None):
        """Send a request that must fail; return the error code."""
        reply = self.request(message_type, payload)
        assert reply["type"] == "ERROR_RESPONSE", reply
        return reply["payload"]["code"]

    def close(self):
        self.sock.close()
