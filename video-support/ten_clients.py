#!/usr/bin/env python3
"""Helper for the demonstration video (Task 5): start eight extra CLI clients.

This script is NOT part of the submitted implementation. It only drives the
submitted ``client.py`` through standard input, exactly as a person would type,
so that ten real clients (the two hosts plus eight helpers) can be shown
connected at the same time. Remove the whole ``video-support/`` directory
before the final submission.

The two hosts (Alice and Bob) are operated by hand in their own terminals and
create the two rooms first. This script then starts eight helper clients:

    A02 .. A05  join the room of Alice (Application Layer) and answer correctly
    B02 .. B05  join the room of Bob (Transport Layer) and answer incorrectly;
                B05 deliberately leaves question 1 unanswered

Every helper logs in, joins its room and sends /ready. After that it answers
each question automatically when the question appears. Press Enter in this
terminal to make all helpers send /quit and exit.

Standard library only (Python 3.12).
"""
import argparse
import os
import re
import subprocess
import sys
import threading
import time

# Answers per room, in question order (six questions each).
#   Application Layer (correct answers A, B, C, A, D, B): all correct, 700 points.
#   Transport Layer (correct answers B, C, D, C, C, A): all incorrect, 0 points.
ANSWERS = {
    "A": ["A", "B", "C", "A", "D", "B"],
    "B": ["A", "A", "A", "A", "A", "B"],
}
QUIZ = {"A": "application-layer", "B": "transport-layer"}

# (display name, user ID, room key, leaves question 1 unanswered)
HELPERS = (
    [("A%02d" % n, str(1100 + n), "A", False) for n in range(2, 6)]
    + [("B%02d" % n, str(1200 + n), "B", n == 5) for n in range(2, 6)]
)

QUESTION = re.compile(r"^Question (\d+)/(\d+)\s")
JOINED = re.compile(r"^Joined room (\S+) ")
LOCK = threading.Lock()


def say(text):
    with LOCK:
        print(text, flush=True)


class Helper:
    def __init__(self, name, user_id, room_key, silent_first, args):
        self.name, self.user_id, self.room_key = name, user_id, room_key
        self.silent_first = silent_first
        self.args = args
        self.logged_in = threading.Event()
        self.joined = threading.Event()
        self.ready = threading.Event()
        self.failed = threading.Event()
        self.room_code = None
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        self.process = subprocess.Popen(
            [sys.executable, "-u", args.client, "--server", args.server, "--port", str(args.port),
             "--id", user_id, "--name", name],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", bufsize=1, env=env)
        threading.Thread(target=self.read_output, daemon=True).start()

    def send(self, line):
        try:
            self.process.stdin.write(line + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            self.failed.set()

    def answer_later(self, number):
        time.sleep(self.args.answer_delay)
        answers = ANSWERS[self.room_key]
        if number <= len(answers):
            self.send(answers[number - 1])
            say("[%s] Q%d -> %s" % (self.name, number, answers[number - 1]))

    def read_output(self):
        for raw in self.process.stdout:
            line = raw.rstrip("\n")
            if line.startswith("Logged in as"):
                self.logged_in.set()
            elif line.startswith("ERROR") or line.startswith("[error]"):
                say("[%s] %s" % (self.name, line))
                self.failed.set()
            else:
                match = JOINED.match(line)
                if match:
                    self.room_code = match.group(1)
                    self.joined.set()
                elif line.startswith("You are ready."):
                    self.ready.set()
                else:
                    match = QUESTION.match(line)
                    if match:
                        number = int(match.group(1))
                        if self.silent_first and number == 1:
                            say("[%s] Q1 left unanswered on purpose" % self.name)
                        else:
                            threading.Thread(target=self.answer_later, args=(number,), daemon=True).start()
        self.failed.set()


def wait_for(helpers, attribute, what, timeout):
    deadline = time.monotonic() + timeout
    for helper in helpers:
        event = getattr(helper, attribute)
        while not event.is_set():
            if helper.failed.is_set() or time.monotonic() > deadline:
                raise SystemExit("ERROR: helper %s did not %s." % (helper.name, what))
            time.sleep(0.05)
        say("[%s] %s" % (helper.name, what))


def main():
    parser = argparse.ArgumentParser(description="Start eight helper clients for the demonstration video.")
    parser.add_argument("--server", required=True, help="host name or IP address of the server")
    parser.add_argument("--port", required=True, type=int, help="TCP port of the server")
    parser.add_argument("--room-a", required=True, help="room code created by Alice (Application Layer)")
    parser.add_argument("--room-b", required=True, help="room code created by Bob (Transport Layer)")
    parser.add_argument("--client", default="client.py", help="path of the submitted client.py")
    parser.add_argument("--answer-delay", type=float, default=1.0, help="seconds to wait before a helper answers")
    args = parser.parse_args()
    rooms = {"A": args.room_a, "B": args.room_b}

    helpers = []
    try:
        for name, user_id, room_key, silent in HELPERS:
            helpers.append(Helper(name, user_id, room_key, silent, args))
            time.sleep(0.15)
        wait_for(helpers, "logged_in", "logged in", 20)
        for helper in helpers:
            helper.send("/join " + rooms[helper.room_key])
            time.sleep(0.15)
        wait_for(helpers, "joined", "joined a room", 20)
        for helper in helpers:
            if helper.room_code != rooms[helper.room_key]:
                raise SystemExit("ERROR: helper %s joined room %s, expected %s."
                                 % (helper.name, helper.room_code, rooms[helper.room_key]))
        for helper in helpers:
            helper.send("/ready")
            time.sleep(0.15)
        wait_for(helpers, "ready", "is ready", 20)
        say("")
        say("All %d helper clients are ready: room %s has %d, room %s has %d."
            % (len(helpers), args.room_a, sum(h.room_key == "A" for h in helpers),
               args.room_b, sum(h.room_key == "B" for h in helpers)))
        say("Helpers answer automatically once the quiz starts. Press Enter to stop them.")
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            pass
    finally:
        for helper in helpers:
            helper.send("/quit")
        deadline = time.monotonic() + 5
        for helper in helpers:
            try:
                helper.process.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                helper.process.terminate()
        say("All helper clients stopped.")


if __name__ == "__main__":
    main()
