"""Networked Quiz Tournament - server.

Usage:
    python3 server.py --host <server_IP> --port <port> --questions <json_path>

Concurrency model (threads, as in Lab 5):
    main thread          accepts connections
    one thread / client  receives and handles that client's requests
    one thread / room    runs the quiz of that room (question order and timing)

All mutable state (users, rooms, scores) is protected by ONE lock, self.lock.
A thread changes state and prepares the messages while it holds the lock,
then releases the lock, and only then sends. No thread sends while holding
the lock, so a slow client cannot block the other threads.
"""

import argparse
import socket
import sys
import threading
import time

import protocol
from question_bank import QuestionBankError, load_question_bank

SOCKET_TIMEOUT = 5.0      # seconds; limit for one blocking recv()/sendall()
ACCEPT_TIMEOUT = 1.0      # seconds; lets the accept loop notice shutdown
MAX_CLIENTS = 100         # connections accepted at the same time
MAX_PLAYERS = 10          # players in one room
RESULT_PAUSE = 3.0        # seconds between a result and the next question
MAX_NAME_LENGTH = 64      # user ID and display name; the task sheet sets no format

LOBBY = "LOBBY"
QUESTION_OPEN = "QUESTION_OPEN"
QUESTION_CLOSED = "QUESTION_CLOSED"
FINISHED = "FINISHED"


LOG_LOCK = threading.Lock()


def log(text):
    with LOG_LOCK:      # keeps lines of different threads from mixing
        print(time.strftime("[%H:%M:%S] ") + text, flush=True)


def valid_text(value):
    """A user ID or display name: 1-64 printable characters, not only spaces."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= MAX_NAME_LENGTH
        and value.isprintable()
        and value.strip() != ""
    )


class RequestError(Exception):
    """A request cannot be carried out. Sent to the client as ERROR_RESPONSE."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code
        self.text = text


class Session:
    """One connected client: its socket and, after login, its identity."""

    def __init__(self, sock, address):
        self.sock = sock
        self.address = address
        self.buffer = protocol.FrameBuffer()
        self.send_lock = threading.Lock()   # prevents concurrent sends from interleaving frame bytes
        self.user_id = None                 # None until LOGIN succeeds
        self.name = None
        self.room = None                    # Room the user is in, or None
        self.closing = False

    def send(self, message):
        """Send one message. A failed send closes only this connection."""
        try:
            data = protocol.encode_message(message)
            with self.send_lock:
                self.sock.sendall(data)
            return True
        except (OSError, ValueError):
            self.close()
            return False

    def close(self):
        self.closing = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)   # wakes a blocked recv()
        except OSError:
            pass
        self.sock.close()


class Player:
    """One user inside one room."""

    def __init__(self, session):
        self.session = session
        self.user_id = session.user_id
        self.name = session.name
        self.ready = False
        self.score = 0
        self.answer = None      # answer to the current question, or None
        self.active = True      # False after leaving during the quiz


class Room:
    def __init__(self, code, quiz, host):
        self.code = code
        self.quiz = quiz
        self.host = host                    # Player who created the room
        self.players = [host]               # in join order
        self.state = LOBBY
        self.question_index = -1
        self.deadline = 0.0                 # time.monotonic() value
        self.wake = threading.Event()       # tells the quiz thread to re-check

    def player_of(self, session):
        for player in self.players:
            if player.session is session:
                return player
        return None

    def active_players(self):
        return [player for player in self.players if player.active]

    def current_question(self):
        return self.quiz["questions"][self.question_index]

    def all_answered(self):
        return all(player.answer is not None for player in self.active_players())

    def player_list(self):
        return [
            {
                "user_id": player.user_id,
                "name": player.name,
                "ready": player.ready,
                "host": player is self.host,
            }
            for player in self.active_players()
        ]

    def leaderboard(self):
        """Highest score first; equal scores share a rank; ties by user_id."""
        ordered = sorted(self.players, key=lambda p: (-p.score, p.user_id))
        board = []
        for position, player in enumerate(ordered, start=1):
            if board and board[-1]["score"] == player.score:
                rank = board[-1]["rank"]
            else:
                rank = position
            board.append(
                {
                    "rank": rank,
                    "user_id": player.user_id,
                    "name": player.name,
                    "score": player.score,
                    "active": player.active,
                }
            )
        return board


class QuizServer:
    def __init__(self, host, port, quizzes):
        self.host = host
        self.port = port
        self.quizzes = quizzes
        self.result_pause = RESULT_PAUSE
        self.lock = threading.Lock()        # protects shared session, room and player state
        self.sessions = set()               # all connected clients
        self.users = {}                     # user_id -> Session (logged in)
        self.rooms = {}                     # room_code -> Room
        self.next_room_number = 1001
        self.next_event_number = 1
        self.threads = []
        self.stop_event = threading.Event()
        self.listening_socket = None
        self.handlers = {
            "LOGIN_REQUEST": self.handle_login,
            "LIST_QUIZZES_REQUEST": self.handle_list_quizzes,
            "LIST_ROOMS_REQUEST": self.handle_list_rooms,
            "CREATE_ROOM_REQUEST": self.handle_create_room,
            "JOIN_ROOM_REQUEST": self.handle_join_room,
            "PLAYER_LIST_REQUEST": self.handle_player_list,
            "READY_REQUEST": self.handle_ready,
            "START_QUIZ_REQUEST": self.handle_start_quiz,
            "ANSWER_REQUEST": self.handle_answer,
            "LEADERBOARD_REQUEST": self.handle_leaderboard,
            "LEAVE_ROOM_REQUEST": self.handle_leave_room,
            "LOGOUT_REQUEST": self.handle_logout,
        }

    # ------------------------------------------------------------------
    # Listening socket and accept loop (main thread)
    # ------------------------------------------------------------------

    def start(self):
        """Create the listening socket. Raises OSError if bind() fails."""
        self.listening_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listening_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.listening_socket.bind((self.host, self.port))
            self.listening_socket.listen(20)
        except OSError:
            self.listening_socket.close()
            raise
        self.listening_socket.settimeout(ACCEPT_TIMEOUT)
        self.port = self.listening_socket.getsockname()[1]

    def serve_forever(self):
        while not self.stop_event.is_set():
            try:
                sock, address = self.listening_socket.accept()
            except TimeoutError:
                continue
            except OSError:
                break                       # listening socket was closed
            sock.settimeout(SOCKET_TIMEOUT)
            session = Session(sock, address)
            with self.lock:
                full = len(self.sessions) >= MAX_CLIENTS
                if not full:
                    self.sessions.add(session)
            if full:
                session.send(protocol.make_error(None, "SERVER_FULL", "Too many connections."))
                session.close()
                continue
            log("connection from %s:%d" % address)
            self.start_thread(self.client_loop, session)

    def start_thread(self, target, argument):
        thread = threading.Thread(target=target, args=(argument,), daemon=True)
        with self.lock:
            self.threads = [t for t in self.threads if t.is_alive()]
            self.threads.append(thread)
        thread.start()

    def shutdown(self):
        """Stop listening, tell every client, close every connection."""
        self.stop_event.set()
        if self.listening_socket is not None:
            self.listening_socket.close()
        with self.lock:
            sessions = list(self.sessions)
            threads = list(self.threads)
            event = self.new_event("SERVER_SHUTDOWN_EVENT", {"reason": "Server is shutting down."})
            for room in self.rooms.values():
                room.wake.set()             # quiz threads stop waiting
        for session in sessions:
            session.send(event)
            session.close()
        for thread in threads:
            thread.join(timeout=2.0)

    # ------------------------------------------------------------------
    # One thread per client
    # ------------------------------------------------------------------

    def client_loop(self, session):
        try:
            while not self.stop_event.is_set() and not session.closing:
                try:
                    chunk = session.sock.recv(4096)
                except TimeoutError:
                    continue                # no data yet; check stop_event
                except OSError:
                    break
                if not chunk:
                    break                   # the client closed the connection
                session.buffer.feed(chunk)
                if not self.handle_buffered_messages(session):
                    break
        finally:
            self.disconnect(session)

    def handle_buffered_messages(self, session):
        """Handle every complete frame in the buffer. False = close connection."""
        while True:
            try:
                message = session.buffer.next_message()
            except protocol.ProtocolError as error:
                session.send(protocol.make_error(None, "INVALID_MESSAGE", str(error)))
                if error.fatal:
                    return False
                continue
            if message is None:
                return True
            self.dispatch(session, message)
            if session.closing:
                return False

    def dispatch(self, session, message):
        request_id = message.get("request_id")
        if not isinstance(request_id, str):
            request_id = None
        problem = protocol.check_envelope(message)
        if problem is None and request_id is None:
            problem = "request_id is required"
        if problem is None and message["type"] not in self.handlers:
            problem = "unknown message type"
        if problem is not None:
            session.send(protocol.make_error(request_id, "INVALID_MESSAGE", problem))
            return
        message_type = message["type"]
        try:
            with self.lock:
                if session.user_id is None and message_type != "LOGIN_REQUEST":
                    raise RequestError("NOT_LOGGED_IN", "Log in first.")
                payload, outbox = self.handlers[message_type](session, message["payload"])
        except RequestError as error:
            session.send(protocol.make_error(request_id, error.code, error.text))
            return
        # Send this response and outbox after releasing the state lock.
        # Events from other threads may arrive before the response.
        session.send(protocol.make_response(protocol.response_type(message_type), request_id, payload))
        self.send_all(outbox)
        if message_type == "LOGOUT_REQUEST":
            session.closing = True

    def send_all(self, outbox):
        for session, message in outbox:
            session.send(message)

    def disconnect(self, session):
        """Clean up after a connection ended for any reason."""
        with self.lock:
            self.sessions.discard(session)
            if self.users.get(session.user_id) is session:
                del self.users[session.user_id]
            outbox = self.remove_from_room(session, "disconnected")
        self.send_all(outbox)
        session.close()
        log("connection closed: %s" % (session.user_id or "%s:%d" % session.address))

    # ------------------------------------------------------------------
    # Helpers. All of them are called with self.lock held.
    # ------------------------------------------------------------------

    def new_event(self, message_type, payload):
        event_id = "evt-%d" % self.next_event_number
        self.next_event_number += 1
        return protocol.make_event(message_type, event_id, payload)

    def room_of(self, session):
        if session.room is None:
            raise RequestError("NOT_IN_ROOM", "You are not in a room.")
        return session.room

    def status_events(self, room, skip=None):
        """PLAYER_STATUS_EVENT for every active player except `skip`."""
        event = self.new_event(
            "PLAYER_STATUS_EVENT", {"room_code": room.code, "players": room.player_list()}
        )
        return [
            (player.session, event)
            for player in room.active_players()
            if player.session is not skip
        ]

    def remove_from_room(self, session, reason):
        """Take the user out of its room. Return the events for the others."""
        room = session.room
        if room is None:
            return []
        session.room = None
        player = room.player_of(session)
        if room.state == LOBBY:
            if player is room.host:
                # The host left before play: the lobby is closed.
                del self.rooms[room.code]
                room.players.remove(player)
                event = self.new_event(
                    "ROOM_CLOSED_EVENT", {"room_code": room.code, "reason": "The host " + reason + "."}
                )
                for other in room.players:
                    other.session.room = None
                return [(other.session, event) for other in room.players]
            room.players.remove(player)
            return self.status_events(room)
        # During the quiz the score stays on the leaderboard, marked inactive.
        player.active = False
        room.wake.set()        # recheck closure: all remaining players may have answered
        return self.status_events(room)

    # ------------------------------------------------------------------
    # Request handlers. Called with self.lock held.
    # Each returns (response payload, list of (session, event) to send).
    # ------------------------------------------------------------------

    def handle_login(self, session, payload):
        if session.user_id is not None:
            raise RequestError("ALREADY_LOGGED_IN", "This connection is already logged in.")
        user_id = payload.get("user_id")
        name = payload.get("name")
        if not valid_text(user_id):
            raise RequestError("INVALID_MESSAGE", "user_id must be 1-64 visible characters.")
        if not valid_text(name):
            raise RequestError("INVALID_MESSAGE", "name must be 1-64 visible characters.")
        if user_id in self.users:
            raise RequestError("DUPLICATE_USER", "User ID '%s' already has an active session." % user_id)
        for other in self.users.values():
            if other.name == name:
                raise RequestError("DUPLICATE_NAME", "Display name '%s' is already in use." % name)
        session.user_id = user_id
        session.name = name
        self.users[user_id] = session
        log("login: %s (%s)" % (user_id, name))
        return {"success": True, "user_id": user_id, "name": name}, []

    def handle_list_quizzes(self, session, payload):
        # Public metadata only: no question text, options or answers.
        quizzes = [
            {
                "quiz_id": quiz["quiz_id"],
                "title": quiz["title"],
                "description": quiz["description"],
                "question_count": len(quiz["questions"]),
            }
            for quiz in self.quizzes
        ]
        return {"quizzes": quizzes}, []

    def handle_list_rooms(self, session, payload):
        rooms = [
            {
                "room_code": room.code,
                "quiz_id": room.quiz["quiz_id"],
                "title": room.quiz["title"],
                "host": room.host.name,
                "players": len(room.players),
                "max_players": MAX_PLAYERS,
            }
            for room in self.rooms.values()
            if room.state == LOBBY
        ]
        return {"rooms": rooms}, []

    def handle_create_room(self, session, payload):
        if session.room is not None:
            raise RequestError("ALREADY_IN_ROOM", "Leave your current room first.")
        quiz = None
        for candidate in self.quizzes:
            if candidate["quiz_id"] == payload.get("quiz_id"):
                quiz = candidate
        if quiz is None:
            raise RequestError("QUIZ_NOT_FOUND", "No quiz has this quiz_id.")
        code = str(self.next_room_number)
        self.next_room_number += 1
        room = Room(code, quiz, Player(session))
        self.rooms[code] = room
        session.room = room
        log("room %s created by %s for quiz %s" % (code, session.user_id, quiz["quiz_id"]))
        return {"success": True, "room_code": code, "players": room.player_list()}, []

    def handle_join_room(self, session, payload):
        if session.room is not None:
            raise RequestError("ALREADY_IN_ROOM", "Leave your current room first.")
        room = self.rooms.get(payload.get("room_code"))
        if room is None:
            raise RequestError("ROOM_NOT_FOUND", "No room has this room code.")
        if room.state != LOBBY:
            raise RequestError("ROOM_NOT_JOINABLE", "The quiz in this room has already started.")
        if len(room.players) >= MAX_PLAYERS:
            raise RequestError("ROOM_FULL", "The room has reached its player limit.")
        room.players.append(Player(session))
        session.room = room
        response = {
            "success": True,
            "room_code": room.code,
            "quiz_id": room.quiz["quiz_id"],
            "title": room.quiz["title"],
            "players": room.player_list(),
        }
        return response, self.status_events(room, skip=session)

    def handle_player_list(self, session, payload):
        room = self.room_of(session)
        return {"room_code": room.code, "players": room.player_list()}, []

    def handle_ready(self, session, payload):
        room = self.room_of(session)
        if room.state != LOBBY:
            raise RequestError("INVALID_STATE", "Readiness can only change in the lobby.")
        ready = payload.get("ready")
        if type(ready) is not bool:
            raise RequestError("INVALID_MESSAGE", "ready must be true or false.")
        room.player_of(session).ready = ready
        return {"success": True, "ready": ready}, self.status_events(room, skip=session)

    def handle_start_quiz(self, session, payload):
        room = self.room_of(session)
        if room.state != LOBBY:
            raise RequestError("INVALID_STATE", "The quiz has already started.")
        if room.player_of(session) is not room.host:
            raise RequestError("NOT_ROOM_HOST", "Only the host may start the quiz.")
        if not all(player.ready for player in room.players):
            raise RequestError("PLAYERS_NOT_READY", "Every player in the room must be ready.")
        # The readiness check and the change of state happen under one lock
        # hold, so nobody can join or become unready in between.
        room.state = QUESTION_CLOSED       # playing, no question open yet
        log("room %s: quiz started with %d player(s)" % (room.code, len(room.players)))
        thread = threading.Thread(target=self.run_quiz, args=(room,), daemon=True)
        self.threads.append(thread)
        thread.start()
        return {"success": True}, []

    def handle_answer(self, session, payload):
        room = self.room_of(session)
        if room.state == LOBBY:
            raise RequestError("INVALID_STATE", "The quiz has not started.")
        question_id = payload.get("question_id")
        answer = payload.get("answer")
        if answer not in ("A", "B", "C", "D"):
            raise RequestError("INVALID_ANSWER", "The answer must be A, B, C or D.")
        known_ids = [question["question_id"] for question in room.quiz["questions"]]
        if question_id not in known_ids:
            raise RequestError("INVALID_ANSWER", "Unknown question_id.")
        # Check server time when handling the answer; at the deadline is too late.
        if (
            room.state != QUESTION_OPEN
            or question_id != room.current_question()["question_id"]
            or time.monotonic() >= room.deadline
        ):
            raise RequestError("QUESTION_CLOSED", "This question is closed.")
        player = room.player_of(session)
        if player.answer is not None:
            raise RequestError("DUPLICATE_ANSWER", "You have already answered this question.")
        player.answer = answer
        if room.all_answered():
            room.wake.set()
        return {"accepted": True, "question_id": question_id}, []

    def handle_leaderboard(self, session, payload):
        room = self.room_of(session)
        return {"room_code": room.code, "leaderboard": room.leaderboard()}, []

    def handle_leave_room(self, session, payload):
        self.room_of(session)
        return {"success": True}, self.remove_from_room(session, "left")

    def handle_logout(self, session, payload):
        return {"success": True}, self.remove_from_room(session, "left")

    # ------------------------------------------------------------------
    # One thread per running quiz
    # ------------------------------------------------------------------

    def run_quiz(self, room):
        questions = room.quiz["questions"]
        with self.lock:
            event = self.new_event(
                "QUIZ_STARTED_EVENT",
                {
                    "room_code": room.code,
                    "quiz_id": room.quiz["quiz_id"],
                    "title": room.quiz["title"],
                    "total_questions": len(questions),
                },
            )
            outbox = [(player.session, event) for player in room.active_players()]
        # We send QUIZ_STARTED_EVENT before opening the first question.
        self.send_all(outbox)
        for index in range(len(questions)):
            if not self.open_question(room, index):
                break
            self.wait_until_closed(room)
            if self.stop_event.is_set():
                return
            # Give players time to read the result. Shutdown can end the pause early.
            if index < len(questions) - 1 and self.stop_event.wait(self.result_pause):
                return
        self.finish_quiz(room)

    def open_question(self, room, index):
        """Publish question `index`. False if no active player is left."""
        with self.lock:
            players = room.active_players()
            if not players:
                return False
            question = room.quiz["questions"][index]
            for player in players:
                player.answer = None
            room.question_index = index
            room.state = QUESTION_OPEN
            room.deadline = time.monotonic() + question["time_limit"]
            # The correct answer is sent in QUESTION_RESULT_EVENT after the question closes.
            event = self.new_event(
                "QUESTION_EVENT",
                {
                    "room_code": room.code,
                    "question_id": question["question_id"],
                    "number": index + 1,
                    "total_questions": len(room.quiz["questions"]),
                    "text": question["text"],
                    "options": question["options"],
                    "time_limit": question["time_limit"],
                    "points": question["points"],
                },
            )
            outbox = [(player.session, event) for player in players]
        self.send_all(outbox)
        return True

    def wait_until_closed(self, room):
        """Wait for the deadline or for all answers, then close and score."""
        while True:
            with self.lock:
                remaining = room.deadline - time.monotonic()
                if remaining <= 0 or room.all_answered() or self.stop_event.is_set():
                    outbox = self.close_question(room)
                    break
                room.wake.clear()
            room.wake.wait(timeout=remaining)
        self.send_all(outbox)

    def close_question(self, room):
        """Called with self.lock held. Scores are updated only here."""
        room.state = QUESTION_CLOSED
        question = room.current_question()
        awarded = {}
        for player in room.active_players():
            correct = player.answer == question["answer"]
            awarded[player.user_id] = question["points"] if correct else 0
            player.score += awarded[player.user_id]
        leaderboard = room.leaderboard()
        outbox = []
        for player in room.active_players():
            event = self.new_event(
                "QUESTION_RESULT_EVENT",
                {
                    "room_code": room.code,
                    "question_id": question["question_id"],
                    "correct_answer": question["answer"],
                    "your_answer": player.answer,
                    "points_awarded": awarded[player.user_id],
                    "leaderboard": leaderboard,
                },
            )
            outbox.append((player.session, event))
        return outbox

    def finish_quiz(self, room):
        with self.lock:
            room.state = FINISHED
            self.rooms.pop(room.code, None)
            leaderboard = room.leaderboard()
            winners = [entry["name"] for entry in leaderboard if entry["rank"] == 1]
            event = self.new_event(
                "QUIZ_FINISHED_EVENT",
                {
                    "room_code": room.code,
                    "quiz_id": room.quiz["quiz_id"],
                    "final_leaderboard": leaderboard,
                    "winners": winners,
                },
            )
            outbox = []
            for player in room.active_players():
                player.session.room = None      # back to the main menu
                outbox.append((player.session, event))
        self.send_all(outbox)
        log("room %s: quiz finished" % room.code)


def parse_args():
    parser = argparse.ArgumentParser(description="Networked Quiz Tournament server")
    parser.add_argument("--host", required=True, help="local IP address to bind to")
    parser.add_argument("--port", required=True, type=int, help="TCP port to listen on")
    parser.add_argument("--questions", required=True, help="path of the question bank JSON file")
    return parser.parse_args()


def main():
    args = parse_args()
    if not 1 <= args.port <= 65535:
        print("ERROR: --port must be from 1 to 65535", file=sys.stderr)
        return 1
    # A rejected question bank must exit before the server opens its listening socket.
    try:
        quizzes = load_question_bank(args.questions)
    except QuestionBankError as error:
        print("ERROR: invalid question bank: %s" % error, file=sys.stderr)
        return 1
    server = QuizServer(args.host, args.port, quizzes)
    try:
        server.start()
    except OSError as error:
        print("ERROR: cannot listen on %s:%d (%s)" % (args.host, args.port, error), file=sys.stderr)
        return 1
    # SERVER_READY means validation passed and the socket is listening.
    print("SERVER_READY", flush=True)
    log("loaded %d quiz(zes); listening on %s:%d" % (len(quizzes), args.host, server.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("Ctrl+C received")
    finally:
        server.shutdown()
        log("server stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
