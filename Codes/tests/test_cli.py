"""Tests of the real programs, started with the compulsory launch commands.

server.py and client.py run as separate processes, exactly as a user would
start them, and are checked through standard input/output and exit status.
"""

import json
import os
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

CODES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
QUESTIONS = os.path.join(CODES, "questions.json")


def free_port():
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def start_server(port, questions=QUESTIONS):
    return subprocess.Popen(
        [sys.executable, "server.py", "--host", "127.0.0.1", "--port", str(port), "--questions", questions],
        cwd=CODES, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def start_client(port, user_id, name):
    return subprocess.Popen(
        [sys.executable, "-u", "client.py", "--server", "127.0.0.1", "--port", str(port),
         "--id", user_id, "--name", name],
        cwd=CODES, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


class ServerStartupTests(unittest.TestCase):
    def run_with_bank(self, content):
        handle, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        self.addCleanup(os.remove, path)
        port = free_port()
        server = start_server(port, path)
        out, err = server.communicate(timeout=10)
        return server.returncode, out, err, port

    def assert_rejected(self, content):
        code, out, err, port = self.run_with_bank(content)
        self.assertNotEqual(code, 0)                      # non-zero exit status
        self.assertNotIn("SERVER_READY", out)
        self.assertIn("ERROR", err)                       # meaningful diagnostic
        with self.assertRaises(OSError):                  # and it is not listening
            socket.create_connection(("127.0.0.1", port), timeout=1)

    def test_invalid_question_banks_are_rejected(self):
        with open(QUESTIONS, "r", encoding="utf-8") as file:
            bank = json.load(file)
        self.assert_rejected(b"")                                          # empty
        self.assert_rejected(b"{ this is not json")                        # malformed
        bank["quizzes"][0]["questions"][0]["time_limit"] = 4               # schema-invalid
        self.assert_rejected(json.dumps(bank).encode("utf-8"))

    def test_missing_question_bank_is_rejected(self):
        port = free_port()
        server = start_server(port, "no-such-file.json")
        out, err = server.communicate(timeout=10)
        self.assertNotEqual(server.returncode, 0)
        self.assertNotIn("SERVER_READY", out)

    def test_missing_arguments_are_rejected(self):
        result = subprocess.run([sys.executable, "server.py"], cwd=CODES, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)

    def test_ready_signal_then_ctrl_c(self):
        port = free_port()
        server = start_server(port)
        try:
            self.assertEqual(server.stdout.readline().strip(), "SERVER_READY")   # first line of output
            socket.create_connection(("127.0.0.1", port), timeout=2).close()     # it is listening
            server.send_signal(signal.SIGINT)                                    # Ctrl+C
            out, err = server.communicate(timeout=10)
        finally:
            server.kill()
        self.assertEqual(server.returncode, 0)
        self.assertIn("server stopped", out)
        self.assertNotIn("Traceback", err)
        with self.assertRaises(OSError):                                         # port released
            socket.create_connection(("127.0.0.1", port), timeout=1)


class PairedWorkflowTests(unittest.TestCase):
    """The submitted client against the submitted server."""

    def setUp(self):
        self.port = free_port()
        self.server = start_server(self.port)
        self.addCleanup(self.stop_server)
        self.assertEqual(self.read_startup_line(self.server), "SERVER_READY")

    def stop_server(self):
        if self.server.poll() is None:
            self.server.send_signal(signal.SIGINT)
        try:
            self.server.communicate(timeout=10)
        finally:
            if self.server.poll() is None:
                self.kill_and_collect(self.server)

    def read_startup_line(self, process):
        readable, _, _ = select.select([process.stdout], [], [], 10)
        self.assertTrue(readable, "Timed out waiting for the first line of process output")
        return process.stdout.readline().strip()

    def kill_and_collect(self, process):
        process.kill()
        process.communicate(timeout=10)

    def test_duplicate_user_id_is_rejected(self):
        first = start_client(self.port, "1001", "Alice")
        self.addCleanup(first.kill)
        self.assertIn("Logged in as Alice", first.stdout.readline())
        second = start_client(self.port, "1001", "Bob")
        out, err = second.communicate(timeout=10)
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("DUPLICATE_USER", err)
        first.communicate("/quit\n", timeout=10)
        self.assertEqual(first.returncode, 0)

    def test_server_shutdown_notifies_a_logged_in_cli_client(self):
        client = start_client(self.port, "1001", "Alice")
        self.addCleanup(self.kill_and_collect, client)
        self.assertIn("Logged in as Alice", self.read_startup_line(client))

        self.server.send_signal(signal.SIGINT)
        server_out, server_err = self.server.communicate(timeout=10)
        self.assertEqual(self.server.returncode, 0, server_err)
        self.assertIn("server stopped", server_out)

        # Leave stdin open until the client exits in response to the server.
        client.wait(timeout=10)
        client_out, client_err = client.communicate(timeout=10)
        self.assertEqual(client.returncode, 0, client_err)
        self.assertIn("The server is shutting down.", client_out)

        restarted = start_server(self.port)
        self.addCleanup(self.kill_and_collect, restarted)
        self.assertEqual(self.read_startup_line(restarted), "SERVER_READY")

    def test_two_players_complete_a_quiz(self):
        alice = start_client(self.port, "1001", "Alice")
        bob = start_client(self.port, "1002", "Bob")
        self.addCleanup(alice.kill)
        self.addCleanup(bob.kill)

        def send(client, line, pause=0.5):
            client.stdin.write(line + "\n")
            client.stdin.flush()
            time.sleep(pause)

        time.sleep(0.5)
        send(alice, "/quizzes")
        send(alice, "/create transport-layer")
        send(bob, "/rooms")
        send(bob, "/join 1001")
        send(alice, "/players")
        send(bob, "/ready")
        send(alice, "/ready")
        send(alice, "/start")
        # Six questions: Alice always answers B, Bob always answers C.
        for _ in range(6):
            send(alice, "B", 0.3)
            send(bob, "/answer C", 0.3)
            time.sleep(3.3)                    # result pause before the next question
        send(alice, "/quit")
        send(bob, "/quit")
        alice_out = alice.communicate(timeout=10)[0]
        bob_out = bob.communicate(timeout=10)[0]
        self.assertEqual((alice.returncode, bob.returncode), (0, 0))
        self.assertIn("transport-layer", alice_out)
        self.assertIn("Room 1001 created", alice_out)
        self.assertIn("Joined room 1001", bob_out)
        self.assertIn("Question 6/6", alice_out)
        self.assertIn("Quiz finished", bob_out)
        # Correct answers are B C D C C A: Alice scores 100, Bob scores 300.
        final = bob_out[bob_out.index("Final leaderboard"):]
        self.assertLess(final.index("Bob"), final.index("Alice"))
        self.assertIn("300", final)
        self.assertIn("Logged out.", alice_out)


if __name__ == "__main__":
    unittest.main()
