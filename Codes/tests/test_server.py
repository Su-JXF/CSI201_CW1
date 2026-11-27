"""Integration tests: a real server and real TCP connections on 127.0.0.1.

Each test starts its own server on a free port. The question time limit in
the test bank is the minimum 5 s, so the timing tests take several seconds.
"""

import socket
import time
import unittest
from unittest import mock

from helpers import ANSWERS, TestClient, make_quizzes, protocol, server_module, start_server


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.server, self.accept_thread = start_server()
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.server.shutdown()

    def client(self, user_id=None, name=None):
        client = TestClient(self.server.port, user_id, name)
        self.clients.append(client)
        return client

    def room_with(self, host, others, quiz_id="quiz-a"):
        """Host creates a room, the others join, everyone becomes ready."""
        code = host.request("CREATE_ROOM_REQUEST", {"quiz_id": quiz_id})["payload"]["room_code"]
        for other in others:
            self.assertEqual(other.request("JOIN_ROOM_REQUEST", {"room_code": code})["type"], "JOIN_ROOM_RESPONSE")
        for member in [host] + others:
            self.assertEqual(member.request("READY_REQUEST", {"ready": True})["type"], "READY_RESPONSE")
        return code


class IdentityTests(ServerTestCase):
    def test_login_and_duplicates(self):
        first = self.client("u1", "Alice")
        second = self.client()
        self.assertEqual(second.code("LOGIN_REQUEST", {"user_id": "u1", "name": "Bob"}), "DUPLICATE_USER")
        self.assertEqual(second.code("LOGIN_REQUEST", {"user_id": "u2", "name": "Alice"}), "DUPLICATE_NAME")
        # The rejected logins must not disturb the user who is already online.
        self.assertEqual(first.request("LIST_QUIZZES_REQUEST")["type"], "LIST_QUIZZES_RESPONSE")
        self.assertEqual(second.request("LOGIN_REQUEST", {"user_id": "u2", "name": "Bob"})["type"], "LOGIN_RESPONSE")
        self.assertEqual(second.code("LOGIN_REQUEST", {"user_id": "u3", "name": "Carl"}), "ALREADY_LOGGED_IN")

    def test_request_before_login_is_rejected(self):
        self.assertEqual(self.client().code("LIST_QUIZZES_REQUEST"), "NOT_LOGGED_IN")

    def test_invalid_identity_fields(self):
        client = self.client()
        for payload in ({}, {"user_id": "", "name": "A"}, {"user_id": "u1", "name": ""},
                        {"user_id": 5, "name": "A"}, {"user_id": "u1", "name": None},
                        {"user_id": "   ", "name": "A"}, {"user_id": "u1", "name": "a\nb"},
                        {"user_id": "x" * 65, "name": "A"}, {"user_id": "u1", "name": "n" * 65}):
            self.assertEqual(client.code("LOGIN_REQUEST", payload), "INVALID_MESSAGE")

    def test_any_printable_id_and_name_are_accepted(self):
        # The task sheet defines no format, so IDs such as these must work.
        for user_id, name in (("2362272", "Alice Smith"), ("student.01@xjtlu", "\u5c0f\u660e"),
                              ("a b", "x" * 64), ("u" * 64, "caf\u00e9")):
            client = self.client()
            self.assertEqual(client.request("LOGIN_REQUEST", {"user_id": user_id, "name": name})["type"],
                             "LOGIN_RESPONSE")

    def test_id_is_free_again_after_logout(self):
        first = self.client("u1", "Alice")
        self.assertEqual(first.request("LOGOUT_REQUEST")["type"], "LOGOUT_RESPONSE")
        self.assertIsNone(first.read_message())                  # server closed the connection
        self.client("u1", "Alice")


class RoomTests(ServerTestCase):
    def test_quiz_catalogue_hides_questions(self):
        quizzes = self.client("u1").request("LIST_QUIZZES_REQUEST")["payload"]["quizzes"]
        self.assertEqual([quiz["quiz_id"] for quiz in quizzes], ["quiz-a", "quiz-b"])     # file order
        for quiz in quizzes:
            self.assertEqual(sorted(quiz), ["description", "question_count", "quiz_id", "title"])

    def test_create_join_list_and_players(self):
        host, guest = self.client("u1", "Alice"), self.client("u2", "Bob")
        self.assertEqual(host.code("CREATE_ROOM_REQUEST", {"quiz_id": "nope"}), "QUIZ_NOT_FOUND")
        code = host.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"})["payload"]["room_code"]
        self.assertEqual(host.code("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"}), "ALREADY_IN_ROOM")
        rooms = guest.request("LIST_ROOMS_REQUEST")["payload"]["rooms"]
        self.assertEqual([(room["room_code"], room["players"]) for room in rooms], [(code, 1)])
        self.assertEqual(guest.code("JOIN_ROOM_REQUEST", {"room_code": "0000"}), "ROOM_NOT_FOUND")
        self.assertEqual(guest.code("PLAYER_LIST_REQUEST"), "NOT_IN_ROOM")
        guest.request("JOIN_ROOM_REQUEST", {"room_code": code})
        event = host.wait_event("PLAYER_STATUS_EVENT")            # the host is told
        self.assertEqual([p["name"] for p in event["payload"]["players"]], ["Alice", "Bob"])
        players = guest.request("PLAYER_LIST_REQUEST")["payload"]["players"]
        self.assertEqual([(p["name"], p["host"], p["ready"]) for p in players],
                         [("Alice", True, False), ("Bob", False, False)])

    def test_start_rules(self):
        host, guest = self.client("u1"), self.client("u2")
        code = host.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"})["payload"]["room_code"]
        guest.request("JOIN_ROOM_REQUEST", {"room_code": code})
        host.request("READY_REQUEST", {"ready": True})
        self.assertEqual(guest.code("START_QUIZ_REQUEST"), "NOT_ROOM_HOST")
        self.assertEqual(host.code("START_QUIZ_REQUEST"), "PLAYERS_NOT_READY")
        self.assertEqual(guest.code("READY_REQUEST", {"ready": "yes"}), "INVALID_MESSAGE")
        self.assertEqual(guest.code("ANSWER_REQUEST", {"question_id": "QA1", "answer": "A"}), "INVALID_STATE")
        guest.request("READY_REQUEST", {"ready": True})
        self.assertEqual(host.request("START_QUIZ_REQUEST")["type"], "START_QUIZ_RESPONSE")
        guest.wait_event("QUIZ_STARTED_EVENT")
        # A running room is not joinable and not listed.
        late = self.client("u3")
        self.assertEqual(late.request("LIST_ROOMS_REQUEST")["payload"]["rooms"], [])
        self.assertEqual(late.code("JOIN_ROOM_REQUEST", {"room_code": code}), "ROOM_NOT_JOINABLE")

    def test_room_full(self):
        host = self.client("u0")
        code = host.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"})["payload"]["room_code"]
        for i in range(1, 10):
            self.client("u%d" % i).request("JOIN_ROOM_REQUEST", {"room_code": code})
        self.assertEqual(self.client("u10").code("JOIN_ROOM_REQUEST", {"room_code": code}), "ROOM_FULL")

    def test_guest_leaves_and_host_leaves(self):
        host, guest1, guest2 = self.client("u1"), self.client("u2"), self.client("u3")
        code = host.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"})["payload"]["room_code"]
        guest1.request("JOIN_ROOM_REQUEST", {"room_code": code})
        guest2.request("JOIN_ROOM_REQUEST", {"room_code": code})
        self.assertEqual(guest1.request("LEAVE_ROOM_REQUEST")["type"], "LEAVE_ROOM_RESPONSE")
        self.assertEqual(guest1.code("LEAVE_ROOM_REQUEST"), "NOT_IN_ROOM")
        host.events.clear()
        players = host.request("PLAYER_LIST_REQUEST")["payload"]["players"]
        self.assertEqual(len(players), 2)
        host.request("LEAVE_ROOM_REQUEST")                        # host leaves: lobby closes
        self.assertEqual(guest2.wait_event("ROOM_CLOSED_EVENT")["payload"]["room_code"], code)
        self.assertEqual(guest2.code("PLAYER_LIST_REQUEST"), "NOT_IN_ROOM")
        self.assertEqual(guest2.request("LIST_ROOMS_REQUEST")["payload"]["rooms"], [])


class QuizTests(ServerTestCase):
    def test_complete_quiz_scoring_and_confidentiality(self):
        host, guest, idle = self.client("u1", "Alice"), self.client("u2", "Bob"), self.client("u3", "Carl")
        self.room_with(host, [guest, idle])
        host.request("START_QUIZ_REQUEST")
        started = guest.wait_event("QUIZ_STARTED_EVENT")["payload"]
        self.assertEqual(started["total_questions"], 5)
        for index in range(5):
            question = host.wait_event("QUESTION_EVENT")["payload"]
            guest.wait_event("QUESTION_EVENT")
            if index <= 2:                                        # Carl leaves during question 3
                idle.wait_event("QUESTION_EVENT")
            qid = "QA%d" % (index + 1)
            self.assertEqual(question["question_id"], qid)        # file order
            self.assertEqual(question["number"], index + 1)
            self.assertNotIn("answer", question)                  # answer stays on the server
            self.assertNotIn("correct_answer", question)
            # Alice: always correct. Bob: always wrong. Carl: answers only question 1.
            wrong = "B" if ANSWERS[index] != "B" else "C"
            reply = host.request("ANSWER_REQUEST", {"question_id": qid, "answer": ANSWERS[index]})
            self.assertEqual(reply["payload"], {"accepted": True, "question_id": qid})
            self.assertEqual(host.code("ANSWER_REQUEST", {"question_id": qid, "answer": "D"}), "DUPLICATE_ANSWER")
            self.assertEqual(guest.code("ANSWER_REQUEST", {"question_id": qid, "answer": "E"}), "INVALID_ANSWER")
            self.assertEqual(guest.code("ANSWER_REQUEST", {"question_id": "nope", "answer": "A"}), "INVALID_ANSWER")
            if index == 0:
                # Scores must not change (leak correctness) before the question closes.
                board = guest.request("LEADERBOARD_REQUEST")["payload"]["leaderboard"]
                self.assertEqual([entry["score"] for entry in board], [0, 0, 0])
                idle.request("ANSWER_REQUEST", {"question_id": qid, "answer": ANSWERS[index]})
                guest.request("ANSWER_REQUEST", {"question_id": qid, "answer": wrong})
            elif index == 1:
                guest.request("ANSWER_REQUEST", {"question_id": qid, "answer": wrong})
                # Carl is silent: the question closes at the 5 s deadline.
            else:
                guest.request("ANSWER_REQUEST", {"question_id": qid, "answer": wrong})
                if index == 2:
                    idle.request("LEAVE_ROOM_REQUEST")
            result = host.wait_event("QUESTION_RESULT_EVENT")["payload"]
            self.assertEqual(result["correct_answer"], ANSWERS[index])
            self.assertEqual(result["your_answer"], ANSWERS[index])
            self.assertEqual(result["points_awarded"], 100)
            guest_result = guest.wait_event("QUESTION_RESULT_EVENT")["payload"]
            self.assertEqual((guest_result["your_answer"], guest_result["points_awarded"]), (wrong, 0))
            if index == 1:
                idle_result = idle.wait_event("QUESTION_RESULT_EVENT")["payload"]
                self.assertEqual((idle_result["your_answer"], idle_result["points_awarded"]), (None, 0))
            # A late answer for the closed question is rejected.
            if index < 4:                                         # after the last result the room is gone
                self.assertEqual(guest.code("ANSWER_REQUEST", {"question_id": qid, "answer": "A"}),
                                 "QUESTION_CLOSED")
        final = host.wait_event("QUIZ_FINISHED_EVENT")["payload"]
        board = final["final_leaderboard"]
        self.assertEqual([(e["rank"], e["name"], e["score"], e["active"]) for e in board],
                         [(1, "Alice", 500, True), (2, "Carl", 100, False), (3, "Bob", 0, True)])
        self.assertEqual(final["winners"], ["Alice"])
        # The room is gone and the players are back in the main menu.
        self.assertEqual(host.code("LEADERBOARD_REQUEST"), "NOT_IN_ROOM")
        self.assertEqual(host.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-b"})["type"], "CREATE_ROOM_RESPONSE")

    def test_question_closes_at_time_limit(self):
        host = self.client("u1")
        self.room_with(host, [])
        host.request("START_QUIZ_REQUEST")
        host.wait_event("QUESTION_EVENT")
        opened = time.monotonic()
        host.wait_event("QUESTION_RESULT_EVENT")
        elapsed = time.monotonic() - opened
        self.assertGreaterEqual(elapsed, 4.8)                     # not before the 5 s limit
        self.assertLess(elapsed, 6.5)

    def test_tied_scores_share_a_rank(self):
        host, guest = self.client("u1", "Alice"), self.client("u2", "Bob")
        self.room_with(host, [guest])
        host.request("START_QUIZ_REQUEST")
        qid = host.wait_event("QUESTION_EVENT")["payload"]["question_id"]
        host.request("ANSWER_REQUEST", {"question_id": qid, "answer": ANSWERS[0]})
        guest.request("ANSWER_REQUEST", {"question_id": qid, "answer": ANSWERS[0]})
        board = host.wait_event("QUESTION_RESULT_EVENT")["payload"]["leaderboard"]
        self.assertEqual([(e["rank"], e["score"]) for e in board], [(1, 100), (1, 100)])


class AnswerDeadlineTests(unittest.TestCase):
    def test_answer_cutoff_uses_server_clock(self):
        # Drive the question synchronously so the timer cannot close it
        # before the server handles an answer at the exact boundary.
        cases = (
            (104.999, "ANSWER_RESPONSE", 100),
            (105.000, "ERROR_RESPONSE", 0),
            (105.001, "ERROR_RESPONSE", 0),
        )
        for received_at, response_type, points in cases:
            with self.subTest(received_at=received_at):
                server = server_module.QuizServer("127.0.0.1", 0, make_quizzes())
                session = server_module.Session(None, None)
                with server.lock:
                    server.handle_login(session, {"user_id": "u1", "name": "Alice"})
                    server.handle_create_room(session, {"quiz_id": "quiz-a"})
                room = session.room

                with mock.patch.object(server_module, "time") as clock, mock.patch.object(session, "send") as send:
                    clock.monotonic.return_value = 100.0
                    self.assertTrue(server.open_question(room, 0))
                    self.assertEqual(room.deadline, 105.0)

                    clock.monotonic.return_value = received_at
                    payload = {"question_id": "QA1", "answer": ANSWERS[0]}
                    server.dispatch(session, protocol.make_request("ANSWER_REQUEST", "req-1", payload))
                    response = send.call_args.args[0]
                    self.assertEqual(response["type"], response_type)
                    if response_type == "ERROR_RESPONSE":
                        self.assertEqual(response["payload"]["code"], "QUESTION_CLOSED")

                    clock.monotonic.return_value = max(received_at, room.deadline)
                    server.wait_until_closed(room)
                    result = send.call_args.args[0]
                    self.assertEqual(result["type"], "QUESTION_RESULT_EVENT")
                    self.assertEqual(result["payload"]["points_awarded"], points)
                    self.assertEqual(result["payload"]["leaderboard"][0]["score"], points)


class ConcurrencyTests(ServerTestCase):
    def test_ten_clients_in_two_independent_rooms(self):
        room_a = [self.client("a%d" % i) for i in range(5)]
        room_b = [self.client("b%d" % i) for i in range(5)]
        code_a = self.room_with(room_a[0], room_a[1:], "quiz-a")
        code_b = self.room_with(room_b[0], room_b[1:], "quiz-b")
        self.assertNotEqual(code_a, code_b)
        with self.server.lock:
            self.assertEqual(len(self.server.sessions), 10)       # ten clients connected
        room_a[0].request("START_QUIZ_REQUEST")
        room_b[0].request("START_QUIZ_REQUEST")
        for index in range(5):
            # Room A: everybody correct. Room B: everybody wrong.
            for member in room_a:
                question = member.wait_event("QUESTION_EVENT")["payload"]
                self.assertEqual((question["room_code"], question["question_id"]), (code_a, "QA%d" % (index + 1)))
                member.request("ANSWER_REQUEST", {"question_id": question["question_id"], "answer": ANSWERS[index]})
            for member in room_b:
                question = member.wait_event("QUESTION_EVENT")["payload"]
                self.assertEqual((question["room_code"], question["question_id"]), (code_b, "QB%d" % (index + 1)))
                wrong = "B" if ANSWERS[index] != "B" else "C"
                member.request("ANSWER_REQUEST", {"question_id": question["question_id"], "answer": wrong})
        for members, code, score in ((room_a, code_a, 500), (room_b, code_b, 0)):
            for member in members:
                final = member.wait_event("QUIZ_FINISHED_EVENT")["payload"]
                self.assertEqual(final["room_code"], code)
                self.assertEqual(len(final["final_leaderboard"]), 5)          # only own room's players
                self.assertTrue(all(entry["score"] == score for entry in final["final_leaderboard"]))
        # No event of the other room was ever delivered.
        for members, code in ((room_a, code_a), (room_b, code_b)):
            for member in members:
                for event in member.events:
                    self.assertEqual(event["payload"].get("room_code", code), code)

    def test_answer_for_other_rooms_question_is_rejected(self):
        host_a, host_b = self.client("a"), self.client("b")
        self.room_with(host_a, [], "quiz-a")
        self.room_with(host_b, [], "quiz-b")
        host_a.request("START_QUIZ_REQUEST")
        host_b.request("START_QUIZ_REQUEST")
        host_a.wait_event("QUESTION_EVENT")
        host_b.wait_event("QUESTION_EVENT")
        self.assertEqual(host_a.code("ANSWER_REQUEST", {"question_id": "QB1", "answer": "A"}), "INVALID_ANSWER")


class FailureTests(ServerTestCase):
    def test_malformed_messages_keep_the_connection(self):
        client = self.client("u1")
        for body in (b"{broken", b"\xff\xff", b"[1]", b'{"version": 1}',
                     b'{"version": 1, "type": "NO_SUCH_REQUEST", "request_id": "r", "payload": {}}',
                     b'{"version": 9, "type": "LIST_QUIZZES_REQUEST", "request_id": "r", "payload": {}}',
                     b'{"version": 1, "type": "LIST_QUIZZES_REQUEST", "payload": {}}'):
            client.send_raw(protocol.LENGTH.pack(len(body)) + body)
            reply = client.read_message()
            self.assertEqual((reply["type"], reply["payload"]["code"]), ("ERROR_RESPONSE", "INVALID_MESSAGE"))
        self.assertEqual(client.request("LIST_QUIZZES_REQUEST")["type"], "LIST_QUIZZES_RESPONSE")

    def test_invalid_length_closes_only_that_connection(self):
        bad, good = self.client("u1"), self.client("u2")
        bad.send_raw(protocol.LENGTH.pack(protocol.MAX_PAYLOAD + 1) + b"x" * 10)
        self.assertEqual(bad.read_message()["payload"]["code"], "INVALID_MESSAGE")
        self.assertIsNone(bad.read_message())                     # closed by the server
        self.assertEqual(good.request("LIST_QUIZZES_REQUEST")["type"], "LIST_QUIZZES_RESPONSE")

    def test_fragmented_and_coalesced_requests(self):
        client = self.client()
        login = protocol.encode_message(protocol.make_request(
            "LOGIN_REQUEST", "r1", {"user_id": "u1", "name": "Alice"}))
        for i in range(len(login)):                               # one byte per send
            client.send_raw(login[i : i + 1])
            time.sleep(0.002)
        self.assertEqual(client.read_message()["type"], "LOGIN_RESPONSE")
        two = (protocol.encode_message(protocol.make_request("LIST_QUIZZES_REQUEST", "r2"))
               + protocol.encode_message(protocol.make_request("LIST_ROOMS_REQUEST", "r3")))
        client.send_raw(two)                                      # two frames in one send
        self.assertEqual([client.read_message()["request_id"] for _ in range(2)], ["r2", "r3"])

    def test_disconnect_in_lobby(self):
        host, guest, other = self.client("u1"), self.client("u2"), self.client("u3")
        code = host.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"})["payload"]["room_code"]
        guest.request("JOIN_ROOM_REQUEST", {"room_code": code})
        other.request("JOIN_ROOM_REQUEST", {"room_code": code})
        host.events.clear()
        other.close()                                             # unexpected disconnect
        event = host.wait_event("PLAYER_STATUS_EVENT")
        self.assertEqual(len(event["payload"]["players"]), 2)
        host.close()                                              # host disappears
        self.assertEqual(guest.wait_event("ROOM_CLOSED_EVENT")["payload"]["room_code"], code)
        self.client("u1")                                         # the ID is free again

    def test_disconnect_during_quiz_does_not_block_the_room(self):
        host, guest = self.client("u1", "Alice"), self.client("u2", "Bob")
        self.room_with(host, [guest])
        host.request("START_QUIZ_REQUEST")
        qid = guest.wait_event("QUESTION_EVENT")["payload"]["question_id"]
        guest.request("ANSWER_REQUEST", {"question_id": qid, "answer": ANSWERS[0]})
        opened = time.monotonic()
        host.close()                                              # host vanishes without answering
        result = guest.wait_event("QUESTION_RESULT_EVENT")["payload"]
        self.assertLess(time.monotonic() - opened, 3.0)           # closed early: everyone left has answered
        self.assertEqual(result["points_awarded"], 100)
        board = {entry["name"]: entry["active"] for entry in result["leaderboard"]}
        self.assertEqual(board, {"Alice": False, "Bob": True})
        self.assertEqual(guest.wait_event("QUESTION_EVENT")["payload"]["number"], 2)

    def test_unrelated_room_survives_failures(self):
        host_a, host_b = self.client("a"), self.client("b")
        self.room_with(host_a, [], "quiz-a")
        self.room_with(host_b, [], "quiz-b")
        host_a.request("START_QUIZ_REQUEST")
        host_b.request("START_QUIZ_REQUEST")
        host_b.wait_event("QUESTION_EVENT")
        host_a.send_raw(protocol.LENGTH.pack(0))                  # room A's only player breaks framing
        qid = "QB1"
        self.assertEqual(host_b.request("ANSWER_REQUEST", {"question_id": qid, "answer": "A"})["type"],
                         "ANSWER_RESPONSE")
        self.assertEqual(host_b.wait_event("QUESTION_RESULT_EVENT")["payload"]["points_awarded"], 100)
        self.assertEqual(host_b.wait_event("QUESTION_EVENT")["payload"]["question_id"], "QB2")


class ShutdownTests(unittest.TestCase):
    def test_shutdown_notifies_clients_and_releases_the_port(self):
        server, accept_thread = start_server()
        port = server.port
        client = TestClient(port, "u1")
        client.request("CREATE_ROOM_REQUEST", {"quiz_id": "quiz-a"})
        client.request("READY_REQUEST", {"ready": True})
        client.request("START_QUIZ_REQUEST")
        client.wait_event("QUESTION_EVENT")                       # a quiz is running
        server.shutdown()
        self.assertEqual(client.wait_event("SERVER_SHUTDOWN_EVENT")["type"], "SERVER_SHUTDOWN_EVENT")
        while client.read_message() is not None:                  # then the connection ends
            pass
        client.close()
        accept_thread.join(timeout=3)
        self.assertFalse(accept_thread.is_alive())
        for thread in server.threads:
            self.assertFalse(thread.is_alive())
        # The listening port is released: a new socket can bind to it.
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", port))
        probe.close()


if __name__ == "__main__":
    unittest.main()
