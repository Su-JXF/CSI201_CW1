"""Networked Quiz Tournament - command-line client.

Usage:
    python3 client.py --server <server_IP> --port <port> --id <user_id> --name <display_name>

Two threads (Lab 5):
    main thread    receives frames from the server and prints them
    input thread   reads commands from standard input and sends requests

The server may send events at any time (a new question, a result), so the
client cannot simply "send one request, then wait for one reply".
"""

import argparse
import socket
import sys
import threading

import protocol

HELP = """Commands:
  /help                 show this list
  /quizzes              list the available quizzes
  /rooms                list the rooms that can be joined
  /create <quiz_id>     create a room for a quiz (you become the host)
  /join <room_code>     join a room
  /players              show the players in your room
  /ready                mark yourself ready      (/unready to undo)
  /start                host only: start the quiz when everyone is ready
  /answer <A|B|C|D>     answer the current question (or just type A, B, C or D)
  /score                show the current leaderboard of your room
  /leave                leave your room
  /quit                 log out and exit"""

# command -> (request type, name of the single argument or None)
COMMANDS = {
    "/quizzes": ("LIST_QUIZZES_REQUEST", None),
    "/rooms": ("LIST_ROOMS_REQUEST", None),
    "/create": ("CREATE_ROOM_REQUEST", "quiz_id"),
    "/join": ("JOIN_ROOM_REQUEST", "room_code"),
    "/players": ("PLAYER_LIST_REQUEST", None),
    "/start": ("START_QUIZ_REQUEST", None),
    "/score": ("LEADERBOARD_REQUEST", None),
    "/leave": ("LEAVE_ROOM_REQUEST", None),
    "/quit": ("LOGOUT_REQUEST", None),
}


class QuizClient:
    def __init__(self, sock):
        self.sock = sock
        self.buffer = protocol.FrameBuffer()
        self.lock = threading.Lock()        # shared by the input and receive threads
        self.next_request_number = 1
        self.pending = {}                   # maps a reply's request ID back to the typed command
        self.question_id = None             # question currently open, or None

    # ------------------------------------------------------------------
    # Sending (input thread, and main thread for the login)
    # ------------------------------------------------------------------

    def send_request(self, message_type, payload, command):
        with self.lock:
            request_id = "req-%d" % self.next_request_number
            self.next_request_number += 1
            self.pending[request_id] = command
            data = protocol.encode_message(protocol.make_request(message_type, request_id, payload))
            self.sock.sendall(data)

    def input_loop(self):
        try:
            for line in sys.stdin:
                # Strip the BOM if Windows PowerShell adds one to piped input.
                self.handle_command(line.strip().lstrip("\ufeff"))
            # Treat end of input as /quit.
            self.send_request("LOGOUT_REQUEST", {}, "/quit")
        except (OSError, ValueError):
            pass                            # the main thread owns socket cleanup

    def handle_command(self, line):
        if not line:
            return
        words = line.split()
        command = words[0].lower()
        if command.upper() in ("A", "B", "C", "D") and len(words) == 1:
            words = ["/answer", command]
            command = "/answer"
        if command == "/help":
            print(HELP)
        elif command in ("/ready", "/unready"):
            self.send_request("READY_REQUEST", {"ready": command == "/ready"}, command)
        elif command == "/answer":
            with self.lock:
                question_id = self.question_id
            if len(words) != 2:
                print("Usage: /answer <A|B|C|D>")
            elif question_id is None:
                print("There is no open question.")
            else:
                payload = {"question_id": question_id, "answer": words[1].upper()}
                self.send_request("ANSWER_REQUEST", payload, command)
        elif command in COMMANDS:
            message_type, argument = COMMANDS[command]
            if argument is None and len(words) == 1:
                self.send_request(message_type, {}, command)
            elif argument is not None and len(words) == 2:
                self.send_request(message_type, {argument: words[1]}, command)
            else:
                print("Usage: %s%s" % (command, " <%s>" % argument if argument else ""))
        else:
            print("Unknown command. Type /help.")

    # ------------------------------------------------------------------
    # Receiving (main thread)
    # ------------------------------------------------------------------

    def receive_message(self):
        """Block until one complete message arrives. None = connection closed."""
        while True:
            message = self.buffer.next_message()
            if message is not None:
                return message
            chunk = self.sock.recv(4096)
            if not chunk:
                return None
            self.buffer.feed(chunk)

    def receive_loop(self):
        """Print everything the server sends. Return the exit status."""
        while True:
            message = self.receive_message()
            if message is None:
                print("Connection closed by the server.")
                return 1
            if protocol.check_envelope(message) is not None:
                print("Ignored an invalid message from the server.")
                continue
            message_type = message["type"]
            payload = message["payload"]
            with self.lock:
                command = self.pending.pop(message["request_id"], None)
            if message_type == protocol.ERROR_RESPONSE:
                # Show the original command when the server includes a matching request ID.
                print("[error] %s: %s (%s)" % (command or "server", payload.get("message"), payload.get("code")))
            elif message["event_id"] is not None:
                self.show_event(message_type, payload)
                if message_type == "SERVER_SHUTDOWN_EVENT":
                    return 0
            else:
                self.show_response(message_type, payload)
                if message_type == "LOGOUT_RESPONSE":
                    return 0

    def show_response(self, message_type, payload):
        if message_type == "LIST_QUIZZES_RESPONSE":
            print("Quizzes:")
            for quiz in payload.get("quizzes", []):
                print("  %-20s %s (%d questions) - %s" % (
                    quiz["quiz_id"], quiz["title"], quiz["question_count"], quiz["description"]))
        elif message_type == "LIST_ROOMS_RESPONSE":
            rooms = payload.get("rooms", [])
            print("Joinable rooms:" if rooms else "No joinable rooms.")
            for room in rooms:
                print("  %s  %s  host=%s  players=%d/%d" % (
                    room["room_code"], room["title"], room["host"], room["players"], room["max_players"]))
        elif message_type == "CREATE_ROOM_RESPONSE":
            print("Room %s created. You are the host." % payload.get("room_code"))
        elif message_type == "JOIN_ROOM_RESPONSE":
            print("Joined room %s (%s)." % (payload.get("room_code"), payload.get("title")))
            self.show_players(payload.get("players", []))
        elif message_type == "PLAYER_LIST_RESPONSE":
            self.show_players(payload.get("players", []))
        elif message_type == "READY_RESPONSE":
            print("You are %s." % ("ready" if payload.get("ready") else "not ready"))
        elif message_type == "START_QUIZ_RESPONSE":
            print("Start accepted.")
        elif message_type == "ANSWER_RESPONSE":
            print("Answer accepted. Waiting for the question to close...")
        elif message_type == "LEADERBOARD_RESPONSE":
            self.show_leaderboard(payload.get("leaderboard", []))
        elif message_type == "LEAVE_ROOM_RESPONSE":
            with self.lock:
                self.question_id = None
            print("You left the room.")
        elif message_type == "LOGOUT_RESPONSE":
            print("Logged out.")

    def show_event(self, message_type, payload):
        if message_type == "PLAYER_STATUS_EVENT":
            print("[room %s] players changed:" % payload.get("room_code"))
            self.show_players(payload.get("players", []))
        elif message_type == "ROOM_CLOSED_EVENT":
            print("[room %s] closed: %s" % (payload.get("room_code"), payload.get("reason")))
        elif message_type == "QUIZ_STARTED_EVENT":
            print("=== Quiz started: %s (%d questions) ===" % (payload.get("title"), payload.get("total_questions")))
        elif message_type == "QUESTION_EVENT":
            with self.lock:
                self.question_id = payload.get("question_id")
            print("")
            print("Question %d/%d  [%d s, %d points]" % (
                payload["number"], payload["total_questions"], payload["time_limit"], payload["points"]))
            print(payload["text"])
            for key in ("A", "B", "C", "D"):
                print("  %s) %s" % (key, payload["options"][key]))
            print("Type A, B, C or D:")
        elif message_type == "QUESTION_RESULT_EVENT":
            with self.lock:
                self.question_id = None
            print("Question closed. Correct answer: %s. Your answer: %s. Points: %d" % (
                payload.get("correct_answer"), payload.get("your_answer") or "none", payload.get("points_awarded")))
            self.show_leaderboard(payload.get("leaderboard", []))
        elif message_type == "QUIZ_FINISHED_EVENT":
            print("")
            print("=== Quiz finished. Final leaderboard ===")
            self.show_leaderboard(payload.get("final_leaderboard", []))
            print("Winner(s): %s" % ", ".join(payload.get("winners", [])))
            print("You are back in the main menu. Type /help for commands.")
        elif message_type == "SERVER_SHUTDOWN_EVENT":
            print("The server is shutting down.")

    def show_players(self, players):
        for player in players:
            print("  %-16s %-12s %s%s" % (
                player["name"], player["user_id"],
                "ready" if player["ready"] else "not ready",
                "  (host)" if player["host"] else ""))

    def show_leaderboard(self, leaderboard):
        print("  Rank  Score  Player")
        for entry in leaderboard:
            print("  %-4d  %-5d  %s (%s)%s" % (
                entry["rank"], entry["score"], entry["name"], entry["user_id"],
                "" if entry["active"] else "  [left]"))


def parse_args():
    parser = argparse.ArgumentParser(description="Networked Quiz Tournament client")
    parser.add_argument("--server", required=True, help="IP address of the server")
    parser.add_argument("--port", required=True, type=int, help="TCP port of the server")
    parser.add_argument("--id", required=True, help="your unique user ID")
    parser.add_argument("--name", required=True, help="your display name")
    return parser.parse_args()


def main():
    args = parse_args()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((args.server, args.port))
    except (OSError, OverflowError) as error:
        print("ERROR: cannot connect to %s:%s (%s)" % (args.server, args.port, error), file=sys.stderr)
        sock.close()
        return 1
    client = QuizClient(sock)
    status = 1
    try:
        # We start reading commands only after the server accepts the login.
        client.send_request("LOGIN_REQUEST", {"user_id": args.id, "name": args.name}, "login")
        reply = client.receive_message()
        if reply is None:
            print("ERROR: the server closed the connection.", file=sys.stderr)
        elif reply.get("type") != "LOGIN_RESPONSE":
            payload = reply.get("payload") or {}
            print("ERROR: login failed: %s (%s)" % (payload.get("message"), payload.get("code")), file=sys.stderr)
        else:
            client.pending.clear()
            print("Logged in as %s (%s). Type /help for commands." % (args.name, args.id))
            threading.Thread(target=client.input_loop, daemon=True).start()
            status = client.receive_loop()
    except KeyboardInterrupt:
        print("\nInterrupted. Closing the connection.")
        status = 0
    except protocol.ProtocolError as error:
        print("ERROR: invalid data from the server (%s)." % error, file=sys.stderr)
    except OSError as error:
        print("ERROR: connection lost (%s)." % error, file=sys.stderr)
    finally:
        sock.close()
    return status


if __name__ == "__main__":
    sys.exit(main())
