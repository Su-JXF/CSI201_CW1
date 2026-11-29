# Networked Quiz Tournament

CSI201 Introduction to Networking, Coursework I (Part I), Group 41.

This repository contains a command-line multiplayer quiz system built on raw TCP sockets with the
Python 3.12 Standard Library. One server process and several client processes communicate through an
application-layer protocol defined by the team: each message is a 4-byte length prefix in network byte
order followed by a UTF-8 JSON object. Users log in, list quizzes, create and join rooms, and play timed
multiple-choice quizzes. The server validates the question bank before it listens, and it alone controls
room membership, question deadlines and scoring.

## Repository structure

| Path | Content | Part of the submission |
|---|---|---|
| `Codes/` | Source code, question bank, test suite and the submission `README.md` | Yes |
| `Documentation/` | Development documentation | Yes (as `Development_Documentation.pdf`) |
| `CSI201_CW1_Docker_Env/` | Examiner-provided Docker environment (`Dockerfile`, `compose.yaml`, sample bank) | No |
| `Tasksheet/` | Coursework specification and protocol reference appendix | No |
| `test/test_run_log.txt` | Record of a complete test run in the examiner Docker image | No |
| `video-support/` | Helper for recording the Task 5 demonstration | No |

Source files in `Codes/`:

| File | Responsibility |
|---|---|
| `protocol.py` | Message framing and envelope, shared by the server and the client |
| `question_bank.py` | Loading and validation of the question bank (imported by the server only) |
| `server.py` | Connection handling, identity, rooms, question timing, scoring and shutdown |
| `client.py` | Command-line client: maps user commands to requests and displays responses and events |
| `questions.json` | Question bank with two quizzes of six questions each |
| `tests/` | `unittest` suite: protocol, question bank, server integration and paired CLI tests |

## Running the system

All execution uses the examiner-provided Docker image. Docker Desktop must be running. The commands
below are issued from `CSI201_CW1_Docker_Env/`, which sits beside `Codes/`. The compose file mounts its
own project directory at `/code`; `--project-directory ../Codes` makes that directory the submission
directory, so no machine-specific path is needed. The same prefix must be used for the server and every
client, because it determines the Compose network on which clients find the server.

Build the image once:

    docker compose build

Start the server (terminal 1) and wait for `SERVER_READY`:

    docker compose -f compose.yaml --project-directory ../Codes run --rm --name csi201-server python server.py --host 0.0.0.0 --port 5000 --questions questions.json

Start one client per player (terminals 2 and 3), each with a unique ID and display name:

    docker compose -f compose.yaml --project-directory ../Codes run --rm python client.py --server csi201-server --port 5000 --id 1001 --name Alice
    docker compose -f compose.yaml --project-directory ../Codes run --rm python client.py --server csi201-server --port 5000 --id 1002 --name Bob

A client leaves with `/quit`; the server stops on Ctrl+C, notifies connected clients and exits with
status 0. If the question bank is invalid, the server prints `ERROR: invalid question bank: <location>:
<reason>` to standard error, exits with status 1 and does not open a listening socket.

The client commands, game rules, assumptions and known limitations are listed in
[`Codes/README.md`](Codes/README.md).

## Testing

    docker compose -f compose.yaml --project-directory ../Codes run --rm python -m unittest discover -s tests -v

The suite contains 59 tests at three levels.

| Level | File | Tests | Scope |
|---|---|---|---|
| Unit | `test_protocol.py` | 11 | Framing, fragmentation and coalescing, length limits, envelope validation |
| Unit | `test_question_bank.py` | 18 | Schema rules, boundary values and file-level failures |
| Integration | `test_server.py` | 23 | A real server and real TCP connections: identity, rooms, timing, scoring, ten clients in two rooms, malformed input, disconnects and shutdown |
| Paired | `test_cli.py` | 7 | `server.py` and `client.py` started as separate processes with the compulsory commands |

A complete run takes about 45 seconds. The tests must be started with `discover` from `Codes/`, because
the test modules import the shared helper module `tests/helpers.py`. The recorded Docker run is in
[`test/test_run_log.txt`](test/test_run_log.txt).

## Design summary

- **Framing.** A 4-byte unsigned length (`struct` format `!I`, 1 to 65,536) precedes each UTF-8 JSON
  body. Every connection keeps its own receive buffer, so partial and coalesced TCP reads are handled by
  the same loop.
- **Message kinds.** Responses carry the `request_id` of their request; asynchronous events carry an
  `event_id`; failures are `ERROR_RESPONSE` messages with a specific error code.
- **Concurrency.** The main thread accepts connections; each connection has its own thread; each running
  quiz has its own thread. One state lock protects all shared state and is never held while sending;
  a per-connection send lock keeps frames whole.
- **Timing.** Deadlines use the server's monotonic clock. A question closes when its time limit expires
  or when every active player has answered; an answer evaluated at or after the deadline is rejected.
- **Confidentiality.** Correct answers stay on the server until a question closes, and scores change
  only at closure.

The development documentation gives the full requirements, architecture, protocol specification, test
catalogue and traceability matrix.

## Prepare the submission ZIP

Stage the files in a clean directory with the following layout. Use the archive name confirmed on
Learning Mall.

```text
Codes/
  server.py
  client.py
  protocol.py
  question_bank.py
  questions.json
  README.md
  tests/
Documentation/
  Development_Documentation.pdf
```

- Copy the final development PDF to `Documentation/Development_Documentation.pdf`.
- Create the ZIP with `Codes/` and `Documentation/` at its top level. Leave out the Docker
  environment, `video-support/`, repository test logs, and local files such as `__pycache__/`,
  virtual environments and IDE folders.
- Extract the finished ZIP to a new directory and check that the PDF opens. Place a separate
  copy of the examiner Docker environment beside the extracted `Codes/` directory, then
  follow the startup commands in the [submission README](Codes/README.md) and check for
  `SERVER_READY`.

## Development process

The code is maintained in this repository; changes after the initial import are made on feature
branches and merged through pull requests. The team used generative AI assistants (Claude and ChatGPT)
during development, as described in the documentation. Commits prepared with an assistant are
identified in their commit metadata, and the full test suite is run before a change is merged.
