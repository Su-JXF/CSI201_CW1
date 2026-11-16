# Networked Quiz Tournament - Development Documentation

> DRAFT for the team. Before submission: fill every `[TEAM: ...]` item, draw every `[FIGURE ...]`
> with a conventional drawing tool, paste every `[EVIDENCE ...]` from your own runs in the
> examiner Docker image, check every statement against the code, convert to PDF (A4, single column,
> 11 pt, numbered headings, page numbers, IEEE references) and delete this note.

## 1. Document control and executive summary

| Item | Value |
|---|---|
| Title | Networked Quiz Tournament - Development Documentation |
| Module | CSI201 Introduction to Networking, Coursework I (Part I) |
| Version / date | `[TEAM: version]` / `[TEAM: date]` |
| Team | `[TEAM: team name]` |
| Members | `[TEAM: names and student IDs]` |

**Revision history.** `[TEAM: version, date, author, change - one row per revision]`

**Purpose.** This document records the requirements, design, implementation, deployment and testing
of the team's Networked Quiz Tournament so that a reader can reproduce the deployment, maintain the
design and evaluate the evidence.

**Product scope.** The product is a command-line quiz tournament. One server process and several
client processes communicate over raw TCP sockets with an application-layer protocol designed by the
team. Users log in, list quizzes, create and join rooms, and play timed multiple-choice quizzes. The
server reads the questions from a local JSON file and controls rooms, timing and scoring. The product
has no graphical interface, no database and no third-party package.

**Principal outcome.** All six required tasks are implemented. In the official Docker image the
automated test suite of 57 tests passes `[EVIDENCE E1: output of the test command]`.

**Known limitations.** All state is in memory; there is no authentication or encryption; a user who
leaves a running quiz cannot rejoin it; the client shows no live countdown. Section 12 gives details.

## 2. Requirements analysis

### 2.1 Stakeholders

| Stakeholder | Interest |
|---|---|
| Player | Joins a room and answers questions from a terminal |
| Room host | A player who creates a room and starts the quiz |
| Operator | Starts and stops the server and supplies the question bank |
| Examiner | Runs the submitted client and server together in the official Docker image |
| Development team | Maintains and tests the code |

### 2.2 Assumptions and constraints

- C1. Python 3.12 Standard Library only; the network core uses the `socket` module directly.
- C2. Command-line interface only; standard input, standard output and standard error.
- C3. Everything runs in the examiner-provided Docker image with no installation step.
- C4. Only the server process opens the question-bank file.
- C5. The server and client are started with the compulsory launch commands; the port is never hard-coded.
- A1. Clients and server can reach each other over IPv4 TCP.
- A2. The users of one server are cooperative players; strong security (authentication, encryption) is out of scope.
- A3. A room has at most 10 players and the server has at most 100 connections.

### 2.3 Functional requirements

| ID | Requirement | Source |
|---|---|---|
| FR-01 | The server accepts `--host`, `--port`, `--questions`. | Task 1 |
| FR-02 | The server validates the complete question bank against the compulsory schema before listening. | Task 1, schema |
| FR-03 | For an invalid bank the server prints a diagnostic, exits with a non-zero status and does not listen. | Task 1, schema |
| FR-04 | The server prints `SERVER_READY` after validation and after it begins listening. | Launch rules |
| FR-05 | The server shuts down cleanly on Ctrl+C and releases its sockets. | Tasks 1, 6 |
| FR-06 | A client connects with `--server`, `--port`, `--id`, `--name` and logs in. | Task 2 |
| FR-07 | Each active user has a unique user ID and display name; a duplicate login is rejected. | Task 2 |
| FR-08 | A user can list the quizzes (public metadata only). | Task 3 |
| FR-09 | A user can create a room for a quiz and becomes its host. | Task 3 |
| FR-10 | A user can list joinable rooms and join one. | Task 3 |
| FR-11 | A user can inspect the participants of the room and set readiness. | Task 3 |
| FR-12 | A user can leave a room; the host can start the quiz when all players are ready. | Task 3 |
| FR-13 | The server sends the questions in file order and controls the time limit of each. | Task 4 |
| FR-14 | The server accepts at most one answer per active player per question. | Task 4 |
| FR-15 | The server closes each question, then reveals the correct answer and the result. | Task 4 |
| FR-16 | A correct accepted answer scores the question's `points`; any other answer scores 0. | Task 4, schema |
| FR-17 | The server publishes a final ordered leaderboard. | Task 4 |
| FR-18 | At least ten clients stay connected and at least two rooms run independently. | Task 5 |
| FR-19 | A malformed message or invalid command is answered with an error and harms no other session. | Task 6 |
| FR-20 | A late or duplicate answer is rejected deterministically. | Task 6 |
| FR-21 | An unexpected disconnect does not corrupt or block the room or the server. | Task 6 |
| FR-22 | The protocol handles TCP fragmentation and coalescing. | Protocol rules |
| FR-23 | The protocol distinguishes responses, asynchronous events and errors. | Protocol rules |
| FR-24 | A correct answer is never sent before its question closes. | Protocol rules |

### 2.4 Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | No GUI; usable in a basic non-graphical terminal. |
| NFR-02 | Only Standard Library modules; no installation or download at run time. |
| NFR-03 | Timing decisions use the server's monotonic clock; a question never closes before its time limit unless all active players have answered. |
| NFR-04 | Shared state is protected against race conditions. |
| NFR-05 | Paths are relative or given by arguments; no file outside the submission directory is needed. |
| NFR-06 | The server log does not contain correct answers. |

### 2.5 Acceptance criteria

A requirement is accepted when its verification activity in Section 9 passes in the official Docker
image and the behaviour can be shown through the submitted client and server.

### 2.6 Requirements traceability matrix

| Requirement | Design element | Verification (Section 9) |
|---|---|---|
| FR-01, FR-04 | `server.py`: `parse_args`, `main` | T-CLI-4, T-CLI-3 |
| FR-02, FR-03 | `question_bank.py`; `main` validates before `QuizServer.start` | T-QB-1..18, T-CLI-1, T-CLI-2 |
| FR-05 | `QuizServer.shutdown` | T-CLI-4, T-SRV-20 |
| FR-06 | `client.py`: `main`; `handle_login` | T-SRV-1, T-CLI-6 |
| FR-07 | `handle_login`, `QuizServer.users` | T-SRV-1, T-SRV-4, T-CLI-5 |
| FR-08 | `handle_list_quizzes` | T-SRV-5 |
| FR-09, FR-10, FR-11 | `handle_create_room`, `handle_join_room`, `handle_list_rooms`, `handle_player_list`, `handle_ready` | T-SRV-6, T-SRV-8 |
| FR-12 | `handle_leave_room`, `remove_from_room`, `handle_start_quiz` | T-SRV-7, T-SRV-9 |
| FR-13, NFR-03 | `run_quiz`, `open_question`, `wait_until_closed` | T-SRV-10, T-SRV-11 |
| FR-14, FR-20 | `handle_answer` | T-SRV-10 |
| FR-15, FR-16, FR-24 | `close_question`; `QUESTION_EVENT` without the answer | T-SRV-10 |
| FR-17 | `Room.leaderboard`, `finish_quiz` | T-SRV-10, T-SRV-12 |
| FR-18, NFR-04 | One thread per client and per room; `QuizServer.lock` | T-SRV-13, T-SRV-14 |
| FR-19 | `FrameBuffer`, `dispatch` | T-SRV-15, T-SRV-16 |
| FR-21 | `disconnect`, `remove_from_room` | T-SRV-18, T-SRV-19, T-SRV-21 |
| FR-22 | `protocol.FrameBuffer` | T-PRO-2, T-PRO-3, T-SRV-17 |
| FR-23 | Message envelope: `request_id`, `event_id`, `ERROR_RESPONSE` | T-PRO-9, T-SRV-10 |
| NFR-01, NFR-02, NFR-05 | Only `print`/`input`; imports limited to the Standard Library | Inspection; T-CLI-6 in Docker |
| NFR-06 | `log` calls in `server.py` | Inspection |

## 3. System architecture

### 3.1 Context view

`[FIGURE 1: context diagram - users at terminals, client processes, TCP connections, server
process, questions.json; the arrow to questions.json is one-way.]`

The system has two kinds of process. Each **client process** belongs to one user: it reads commands
from standard input, sends requests and prints what the server sends. The single **server process**
owns all game state. The architecture is client-server: clients never communicate with each other.

### 3.2 Component view

`[FIGURE 2: component diagram - client.py and server.py both use protocol.py; server.py uses
question_bank.py; question_bank.py reads questions.json.]`

| Component | Responsibility | Interface |
|---|---|---|
| `protocol.py` | Framing and message envelope, used by both programs | `encode_message`, `FrameBuffer`, `make_request/response/event/error`, `check_envelope` |
| `question_bank.py` | Read and validate the question bank | `load_question_bank(path)` returns the quizzes or raises `QuestionBankError` |
| `server.py` | Accept connections, handle requests, run rooms and quizzes | Compulsory command line; protocol messages |
| `client.py` | Map user commands to requests; display responses and events | Compulsory command line; text commands |

### 3.3 Deployment view

`[FIGURE 3: deployment diagram - one server container and N client containers of the official
image on the Docker network; server listens on <host>:<port>; the submission directory is mounted
at /code.]`

All processes run in containers of the official image. The server binds a listening TCP socket to
the address and port given on the command line. Each client opens one persistent TCP connection to it.

### 3.4 Trust boundary

The TCP connection is the trust boundary. The server treats every received byte as untrusted: it
validates the frame length, the encoding, the envelope, every payload field and whether the request
is allowed in the current state. The question-bank file is also validated completely before use.
Correct answers stay on the server side of the boundary until the question is closed.

## 4. Detailed software design

### 4.1 Modules and key classes

| Class (file) | Role | Main data |
|---|---|---|
| `QuizServer` (`server.py`) | The whole server | `sessions`, `users`, `rooms`, `lock`, `stop_event` |
| `Session` | One TCP connection | socket, `FrameBuffer`, `send_lock`, `user_id`, `name`, `room` |
| `Room` | One room and its quiz | `code`, `quiz`, `host`, `players`, `state`, `question_index`, `deadline`, `wake` |
| `Player` | One user in one room | `ready`, `score`, `answer`, `active` |
| `FrameBuffer` (`protocol.py`) | Receive buffer of one connection | `bytearray` of bytes not yet decoded |
| `QuizClient` (`client.py`) | The client | socket, `FrameBuffer`, `pending` requests, open `question_id` |

### 4.2 Connection (user) state model

| State | Allowed requests | Next state |
|---|---|---|
| CONNECTED (not logged in) | `LOGIN_REQUEST` | AUTHENTICATED, or stays CONNECTED on error |
| AUTHENTICATED (no room) | list quizzes, list rooms, create room, join room, logout | IN ROOM, or disconnected |
| IN ROOM | depends on the room state (4.3); leave; logout | AUTHENTICATED, or disconnected |

A request that is not allowed in the current state is answered with an error (`NOT_LOGGED_IN`,
`NOT_IN_ROOM`, `ALREADY_IN_ROOM`, `INVALID_STATE`) and changes nothing.

### 4.3 Room and quiz state model

`[FIGURE 4: state diagram of a room - LOBBY, QUESTION_OPEN, QUESTION_CLOSED, FINISHED with the
transitions of the table below.]`

| State | Event | Action | Next state |
|---|---|---|---|
| LOBBY | join / leave / ready | update the player list; `PLAYER_STATUS_EVENT` to the others | LOBBY |
| LOBBY | host leaves or disconnects | `ROOM_CLOSED_EVENT`; room removed | (removed) |
| LOBBY | host starts, all ready | `QUIZ_STARTED_EVENT`; quiz thread starts | QUESTION_CLOSED |
| QUESTION_CLOSED | next question exists | clear answers; set deadline; `QUESTION_EVENT` | QUESTION_OPEN |
| QUESTION_OPEN | valid first answer before the deadline | store the answer | QUESTION_OPEN |
| QUESTION_OPEN | deadline reached, or all active players answered | score; `QUESTION_RESULT_EVENT` | QUESTION_CLOSED |
| QUESTION_CLOSED | no question left, or no active player left | `QUIZ_FINISHED_EVENT`; room removed | FINISHED |

Design decisions of the team:

- The host and every other player must be ready before the host can start.
- A room is joinable only in LOBBY, so the set of players is fixed when the quiz starts.
- If the host leaves in LOBBY the room is closed, because nobody else is allowed to start it.
- If any player, including the host, leaves during the quiz, the quiz continues: the server controls
  the quiz, so no host action is needed any more. The player's score stays on the leaderboard and
  is marked inactive.

### 4.4 Concurrency model

The server uses threads from the `threading` module:

| Thread | Number | Task |
|---|---|---|
| Main thread | 1 | `accept()` loop; handles Ctrl+C |
| Client thread | 1 per connection | `recv()`, decode frames, handle requests, send the response |
| Quiz thread | 1 per running quiz | open questions, wait for the deadline, close and score |

A blocking `recv()` or a waiting timer therefore only blocks its own thread. A room has its own quiz
thread and its own `Room` object, so the timer of one room does not depend on another room.

### 4.5 Synchronization decisions

- **One lock for all mutable state.** `QuizServer.lock` protects `sessions`, `users`, `rooms` and
  every `Room` and `Player`. A request handler runs completely while holding this lock, so a compound
  transition is atomic. Example: `handle_start_quiz` checks "all ready" and changes the state under
  the same lock hold, so no player can join or become unready in between. The team chose one lock
  instead of one lock per room because several operations (join, leave, disconnect) touch the global
  tables and a room at the same time; with one lock there is no lock ordering and no deadlock. The
  handlers only change memory and never block, so the lock is held for a very short time.
- **No sending while holding the lock.** A handler returns the messages to send as a list
  (`outbox`). The thread releases the lock and then sends. A client that reads slowly cannot make
  other threads wait for the lock.
- **One send lock per connection.** A client thread and a quiz thread may send to the same socket.
  `Session.send_lock` ensures that the bytes of two frames are never mixed.
- **Scores change only in `close_question`**, under the lock, so a leaderboard requested during a
  question cannot reveal who answered correctly.

### 4.6 Timing model

When a question opens, the quiz thread stores `deadline = time.monotonic() + time_limit`. The
monotonic clock is not affected by changes of the system time. The thread then waits on the room's
`threading.Event` with the remaining time as timeout. The event is set when all active players have
answered, when a player leaves, or on shutdown; the thread then re-checks the condition under the
lock. An answer is accepted only if the room is in QUESTION_OPEN, the `question_id` is the open
question and `time.monotonic() < deadline` when the server handles it. The time of the server
decides; the client's clock is never used. After a result the thread waits 3 seconds before the next
question so that players can read the result.

### 4.7 Error strategy

| Problem | Reaction |
|---|---|
| Frame length 0 or above 65,536 | `ERROR_RESPONSE` `INVALID_MESSAGE`, then close this connection (the frame boundary is lost) |
| Payload is not UTF-8, not JSON or not an object | `INVALID_MESSAGE`; the frame is skipped; the connection stays open |
| Envelope field missing or of the wrong type, unknown type | `INVALID_MESSAGE` |
| Request not allowed in the current state, or invalid field value | Specific error code (Section 6.5); no state change |
| Send or receive fails, or the peer closes | The session is removed; the room is updated; other sessions continue |

### 4.8 Shutdown design

Ctrl+C raises `KeyboardInterrupt` in the main thread. `shutdown()` then sets `stop_event`, closes
the listening socket, sends `SERVER_SHUTDOWN_EVENT` to every client, shuts down and closes every
connection socket, wakes the quiz threads and joins the threads. The listening socket uses a 1 s
timeout and connection sockets a 5 s timeout, so every loop checks `stop_event` regularly.

## 5. Data design

### 5.1 Question-bank schema

The server accepts exactly the compulsory schema of the Coursework Specification: a UTF-8 JSON
object with `schema_version` (exactly 1) and `quizzes` (1-20); each quiz has `quiz_id`, `title`,
`description` and `questions` (5-50); each question has `question_id`, `text`, `options` (exactly
A, B, C, D), `answer`, `time_limit` (5-60) and `points` (1-1000).

### 5.2 Validation rules

`load_question_bank` checks, in this order: the file can be read; its size is 1 byte to 1 MB; it is
UTF-8; it is JSON; then every rule of the schema table. Further rules of the team:

- `true`/`false` and numbers such as `15.0` are not accepted as integers.
- Text lengths are counted in characters. A required text must contain a visible character.
- Additional members are ignored, except in `options`.
- **Any violation makes the complete file invalid.** The error names the location, for example
  `quizzes[0].questions[2].time_limit: must be from 5 to 60`.

### 5.3 In-memory entities and ownership

| Entity | Created | Owner of changes | Removed |
|---|---|---|---|
| Quizzes (read-only list) | At start-up | Nobody; never changed after validation | At exit |
| `Session` | On `accept()` | Its client thread, under the lock | On disconnect or logout |
| `users` entry | On successful login | Request handlers, under the lock | On disconnect or logout |
| `Room` | On create | Request handlers and its quiz thread, under the lock | Host leaves the lobby, or quiz finished |
| `Player` (score, answer) | On create or join | Request handlers and the quiz thread, under the lock | With the room |

All mutable state is owned by the server process and changed only while holding `QuizServer.lock`.

### 5.4 Confidentiality of answers

The `answer` member exists only in the server's quiz list. The quiz catalogue contains only
`quiz_id`, `title`, `description` and the question count. `QUESTION_EVENT` contains `question_id`,
`text`, `options`, `time_limit` and `points`. The correct answer first appears in
`QUESTION_RESULT_EVENT`, which is built in `close_question` after the state is QUESTION_CLOSED.

## 6. Application-layer protocol design

The team adopted the informative reference protocol with modifications. This section defines the
protocol that is actually implemented. Differences from the reference: there is no `session_id`
(one TCP connection is one session); every request has a direct response; the events
`SERVER_SHUTDOWN_EVENT` and several error codes were added.

### 6.1 Transport and framing

One persistent TCP connection per client. TCP delivers a byte stream without message boundaries, so
each message is one frame:

| Field | Size | Content |
|---|---|---|
| Length N | 4 bytes | Unsigned integer in network byte order (`struct` format `!I`), 1 to 65,536 |
| Payload | N bytes | One JSON object encoded in UTF-8 |

N counts bytes, not characters. The receiver appends received bytes to a per-connection buffer and
removes complete frames one by one: fewer than 4 bytes - wait; read N and check its range; fewer
than 4 + N bytes - wait; otherwise remove one frame, decode it and repeat, because another complete
frame may already be in the buffer. One `recv()` is never assumed to be one message.

### 6.2 Envelope

| Field | Type | Meaning |
|---|---|---|
| `version` | integer | Protocol version, always 1 |
| `type` | string | Message type, case-sensitive |
| `request_id` | string or null | Chosen by the client; copied into the direct response |
| `event_id` | string or null | Set by the server in events |
| `payload` | object | Message-specific fields; may be empty |

The three kinds of server message are distinguished as follows:

| Kind | `type` | `request_id` | `event_id` |
|---|---|---|---|
| Normal response | `..._RESPONSE` | ID of the request | null |
| Error | `ERROR_RESPONSE` | ID of the failed request (null if unknown) | null |
| Asynchronous event | `..._EVENT` | null | `evt-<n>` |

Example request and response:

    {"version": 1, "type": "JOIN_ROOM_REQUEST", "request_id": "req-4", "event_id": null,
     "payload": {"room_code": "1001"}}
    {"version": 1, "type": "ERROR_RESPONSE", "request_id": "req-4", "event_id": null,
     "payload": {"code": "ROOM_NOT_FOUND", "message": "No room has this room code."}}

### 6.3 Message catalogue: requests and responses

| Request (C to S) | Request payload | Response payload |
|---|---|---|
| `LOGIN_REQUEST` | `user_id`, `name` | `success`, `user_id`, `name` |
| `LIST_QUIZZES_REQUEST` | - | `quizzes`: list of `quiz_id`, `title`, `description`, `question_count` |
| `LIST_ROOMS_REQUEST` | - | `rooms`: list of `room_code`, `quiz_id`, `title`, `host`, `players`, `max_players` |
| `CREATE_ROOM_REQUEST` | `quiz_id` | `success`, `room_code`, `players` |
| `JOIN_ROOM_REQUEST` | `room_code` | `success`, `room_code`, `quiz_id`, `title`, `players` |
| `PLAYER_LIST_REQUEST` | - | `room_code`, `players`: list of `user_id`, `name`, `ready`, `host` |
| `READY_REQUEST` | `ready` (boolean) | `success`, `ready` |
| `START_QUIZ_REQUEST` | - | `success` |
| `ANSWER_REQUEST` | `question_id`, `answer` | `accepted`, `question_id` |
| `LEADERBOARD_REQUEST` | - | `room_code`, `leaderboard`: list of `rank`, `user_id`, `name`, `score`, `active` |
| `LEAVE_ROOM_REQUEST` | - | `success` |
| `LOGOUT_REQUEST` | - | `success`; the server then closes the connection |

The response type is the request type with `REQUEST` replaced by `RESPONSE`.

### 6.4 Message catalogue: events

| Event (S to C) | Payload | Sent to | When |
|---|---|---|---|
| `PLAYER_STATUS_EVENT` | `room_code`, `players` | Other players of the room | Join, leave, disconnect, readiness change |
| `ROOM_CLOSED_EVENT` | `room_code`, `reason` | Remaining players | The host left the lobby |
| `QUIZ_STARTED_EVENT` | `room_code`, `quiz_id`, `title`, `total_questions` | All players of the room | The host started the quiz |
| `QUESTION_EVENT` | `room_code`, `question_id`, `number`, `total_questions`, `text`, `options`, `time_limit`, `points` | Active players | A question opens |
| `QUESTION_RESULT_EVENT` | `room_code`, `question_id`, `correct_answer`, `your_answer`, `points_awarded`, `leaderboard` | Active players (one each) | A question closed |
| `QUIZ_FINISHED_EVENT` | `room_code`, `quiz_id`, `final_leaderboard`, `winners` | Active players | After the last result |
| `SERVER_SHUTDOWN_EVENT` | `reason` | All clients | The server is stopping |

### 6.5 Error codes

| Code | Meaning |
|---|---|
| `INVALID_MESSAGE` | Bad frame, bad JSON, bad envelope, unknown type, or missing or wrong payload field |
| `NOT_LOGGED_IN` / `ALREADY_LOGGED_IN` | A request before login / a second login on the connection |
| `DUPLICATE_USER` / `DUPLICATE_NAME` | The user ID / display name belongs to an active user |
| `QUIZ_NOT_FOUND` / `ROOM_NOT_FOUND` | The quiz ID / room code does not exist |
| `ROOM_FULL` / `ROOM_NOT_JOINABLE` | The room has 10 players / the quiz has already started |
| `ALREADY_IN_ROOM` / `NOT_IN_ROOM` | The user is already in a room / is in no room |
| `NOT_ROOM_HOST` / `PLAYERS_NOT_READY` | Only the host may start / not every player is ready |
| `INVALID_STATE` | The request is not possible in the current room state |
| `INVALID_ANSWER` | The answer is not A-D, or the `question_id` is not in this quiz |
| `QUESTION_CLOSED` | The answer arrived after the question closed |
| `DUPLICATE_ANSWER` | The player has already answered this question |
| `SERVER_FULL` | The connection limit is reached |

### 6.6 Request and event semantics

A request is handled once, in arrival order per connection, and always gets exactly one direct
response. Duplicate requests are not applied twice silently: a second answer is rejected with
`DUPLICATE_ANSWER`, a second login with `ALREADY_LOGGED_IN`, a second create or join with
`ALREADY_IN_ROOM`. Events are not acknowledged. Because the client receives in its own thread,
events and responses may arrive in any interleaving; the client matches a response by `request_id`.

### 6.7 Sequences

`[FIGURE 5: sequence diagram - login, create, join, ready, start (table below).]`

| Step | Client A (host) | Server | Client B |
|---|---|---|---|
| 1 | `LOGIN_REQUEST` -> | <- `LOGIN_RESPONSE` | (same) |
| 2 | `CREATE_ROOM_REQUEST` -> | <- `CREATE_ROOM_RESPONSE` (`room_code`) | |
| 3 | | `JOIN_ROOM_RESPONSE` -> | <- `JOIN_ROOM_REQUEST` |
| 4 | <- `PLAYER_STATUS_EVENT` | | |
| 5 | `READY_REQUEST` -> | responses; `PLAYER_STATUS_EVENT` to the other player | <- `READY_REQUEST` |
| 6 | `START_QUIZ_REQUEST` -> | <- `START_QUIZ_RESPONSE`; `QUIZ_STARTED_EVENT` to both | The response is sent by the request thread and the event by the quiz thread, so their order is not fixed; the client matches the response by `request_id` |

`[FIGURE 6: sequence diagram - one question with a correct, a late and a duplicate answer (table below).]`

| Step | Message | Note |
|---|---|---|
| 1 | S -> A, B: `QUESTION_EVENT` | No answer field; deadline starts on the server |
| 2 | A -> S: `ANSWER_REQUEST`; S -> A: `ANSWER_RESPONSE` | Accepted, stored, not yet scored |
| 3 | A -> S: `ANSWER_REQUEST`; S -> A: `ERROR_RESPONSE DUPLICATE_ANSWER` | First answer stays |
| 4 | Deadline expires; S -> A, B: `QUESTION_RESULT_EVENT` | Correct answer revealed; scores updated |
| 5 | B -> S: `ANSWER_REQUEST`; S -> B: `ERROR_RESPONSE QUESTION_CLOSED` | Late answer scores 0 |
| 6 | S -> A, B: next `QUESTION_EVENT`, or `QUIZ_FINISHED_EVENT` | |

### 6.8 Compatibility assumptions

Both programs are submitted and assessed as a pair and both implement version 1. A message with
another `version` is rejected with `INVALID_MESSAGE`. Unknown payload fields are ignored.

## 7. Implementation record

### 7.1 Development environment and source layout

Python 3.12 in the official Docker image (`python:3.12-slim` base, entry point `python`, working
directory `/code`). Source layout: see Section 3.2 and `README.md`. `[TEAM: repository and tools used]`

### 7.2 Standard Library modules used

| Module | Use |
|---|---|
| `socket` | TCP listening and connection sockets (`bind`, `listen`, `accept`, `connect`, `recv`, `sendall`) |
| `threading` | `Thread`, `Lock`, `Event` |
| `struct` | 4-byte length prefix (`!I`) |
| `json` | Message payloads and the question bank |
| `argparse` | Compulsory command-line arguments |
| `time` | `time.monotonic()` for deadlines; time stamps in the log |
| `os`, `string`, `sys` | File size, identifier character set, exit status and standard error |
| `unittest`, `subprocess`, `tempfile`, `signal` | Tests only |

### 7.3 Important algorithms

- **Receive buffer** (`FrameBuffer.next_message`): Section 6.1.
- **Question timer** (`wait_until_closed`): check the closing condition under the lock; if it does not
  hold, clear the event, release the lock and wait for the event with the remaining time as timeout;
  repeat. Clearing the event under the lock means that an answer arriving between the check and the
  wait is not lost.
- **Leaderboard** (`Room.leaderboard`): sort by score descending, then user ID; a player with the
  same score as the previous one gets the same rank.

### 7.4 Implementation trade-offs

| Decision | Alternative | Reason |
|---|---|---|
| Threads with blocking sockets | `select`/`selectors` event loop | Each thread is a simple sequential program; the load (tens of clients) is small |
| Length-prefixed JSON | Newline-delimited text | The length is checked before reading; any text can be carried; fields are named and easy to document |
| One global lock | One lock per room | No lock ordering problems; handlers are short (Section 4.5) |
| Receive buffer with socket timeout | `recv_exact` loops | A timeout in the middle of a frame keeps the partial bytes; the loop can notice shutdown |
| Reject the whole invalid bank | Skip only the invalid quiz or question | The specification states that the complete file is invalid; the result is predictable |

### 7.5 Difficult issues

`[TEAM: describe real problems met during development and testing. Examples found while the code
was written: (1) QUIZ_STARTED_EVENT could be overtaken by the first QUESTION_EVENT when the quiz
thread was started inside the request handler - fixed by letting the quiz thread send both;
(2) log lines of different threads were mixed - fixed with a lock around the log output.]`

### 7.6 Correspondence to the design

Each row of the traceability matrix (Section 2.6) names the function that implements the requirement.

## 8. Deployment and operation

All commands are run in the directory that contains the submitted files, with the official image.

    docker compose build
    docker compose run --rm --name csi201-server python server.py --host 0.0.0.0 --port 5000 --questions questions.json
    docker compose run --rm python client.py --server csi201-server --port 5000 --id 1001 --name Alice

If the official `Dockerfile` and `compose.yaml` are in another directory, the same commands are run
there with `-v <path of the submitted Codes directory>:/code` added after `--rm`.

The image `csi201-cw1:latest` is built from the Dockerfile and `compose.yaml` of the official
environment package (`python:3.12-slim` base, Python 3.12.16).

| Topic | Description |
|---|---|
| Arguments | Server: `--host` bind address, `--port` 1-65535, `--questions` path. Client: `--server`, `--port`, `--id`, `--name`. All are required. |
| Expected start-up output | First line `SERVER_READY`, then a log line with the number of quizzes and the address. `[EVIDENCE E2]` |
| Invalid bank | `ERROR: invalid question bank: <location>: <reason>` on standard error; exit status 1; no listening socket. `[EVIDENCE E3]` |
| Normal shutdown | Ctrl+C on the server: clients receive `SERVER_SHUTDOWN_EVENT`; the log ends with `server stopped`; exit status 0. `[EVIDENCE E4]` |
| Logs | Standard output of the server (connections, logins, rooms, quiz start and finish). No log file is written. |
| Resources | One thread per client and per running quiz; at most 100 connections; memory only. |
| Operator guide | Start the server first and wait for `SERVER_READY`; then start clients; client commands are listed by `/help` and in `README.md`. |

## 9. Verification and validation

### 9.1 Strategy and environment

Testing has three levels, all with the Standard Library `unittest` module and all run in the official
Docker image with `python -m unittest discover -s tests -v`:

1. **Unit tests** of framing (`test_protocol.py`) and of question-bank validation (`test_question_bank.py`).
2. **Integration tests** (`test_server.py`): a real server and real TCP connections on 127.0.0.1; the
   test client sends protocol messages directly, so malformed and badly timed input can be produced.
3. **Paired tests** (`test_cli.py`): `server.py` and `client.py` are started as separate processes
   with the compulsory commands and driven through standard input and output.

In addition the team ran manual tests with several terminals. `[TEAM: describe the manual sessions]`

### 9.2 Test cases

| ID | Test (function) | Expected result | Actual |
|---|---|---|---|
| T-PRO-1 | `test_round_trip` | A message is encoded and decoded unchanged | `[TEAM]` |
| T-PRO-2 | `test_fragmentation_one_byte_at_a_time` | A frame fed byte by byte is decoded exactly once | |
| T-PRO-3 | `test_coalescing_three_frames_in_one_chunk` | Three frames in one chunk are decoded in order | |
| T-PRO-4 | `test_length_counts_bytes_not_characters` | Non-ASCII text: the prefix equals the byte count | |
| T-PRO-5 | `test_zero_length_is_fatal` | Fatal protocol error | |
| T-PRO-6 | `test_oversized_length_is_fatal_before_payload_arrives` | Fatal error without waiting for the payload | |
| T-PRO-7 | `test_bad_payloads_are_not_fatal_and_next_frame_survives` | Invalid UTF-8, invalid JSON, non-object: error, next frame still decoded | |
| T-PRO-8 | `test_encode_rejects_oversized_message` | `ValueError` | |
| T-PRO-9 | `EnvelopeTests` (3 tests) | Valid envelopes accepted; each invalid field rejected | |
| T-QB-1..4 | `ValidBankTests` (4 tests) | Minimal bank, submitted bank, extra members and boundary values are valid | |
| T-QB-5..10 | `InvalidBankTests` (6 tests) | Each missing member, wrong type, range violation and duplicate ID is rejected | |
| T-QB-11..18 | `FileTests` (8 tests) | Missing, empty, over 1 MB, malformed JSON, very deeply nested JSON, a directory and non-UTF-8 files are rejected; none of them crashes the server | |
| T-SRV-1 | `test_login_and_duplicates` | Duplicate ID and duplicate name rejected; first user unaffected | |
| T-SRV-2 | `test_request_before_login_is_rejected` | `NOT_LOGGED_IN` | |
| T-SRV-3 | `test_invalid_identity_fields`, `test_any_printable_id_and_name_are_accepted` | Empty, blank, non-string, control-character and over-64-character IDs and names: `INVALID_MESSAGE`. Numeric IDs, IDs with `.` or `@`, spaces and non-ASCII names are accepted | |
| T-SRV-4 | `test_id_is_free_again_after_logout` | The same ID can log in again | |
| T-SRV-5 | `test_quiz_catalogue_hides_questions` | Only public metadata, in file order | |
| T-SRV-6 | `test_create_join_list_and_players` | Room workflow and error codes; host is notified | |
| T-SRV-7 | `test_start_rules` | Only the host, only when all are ready; running room not joinable | |
| T-SRV-8 | `test_room_full` | The 11th player gets `ROOM_FULL` | |
| T-SRV-9 | `test_guest_leaves_and_host_leaves` | Guest leaves: list updated. Host leaves: `ROOM_CLOSED_EVENT` | |
| T-SRV-10 | `test_complete_quiz_scoring_and_confidentiality` | Five questions with correct, wrong, duplicate, invalid, missing and late answers; no answer in `QUESTION_EVENT`; scores unchanged before closing; final order Alice 500, Carl 100 (left), Bob 0 | |
| T-SRV-11 | `test_question_closes_at_time_limit` | With no answer the result arrives after 5 s (4.8-6.5 s measured window) | |
| T-SRV-12 | `test_tied_scores_share_a_rank` | Two players with 100 points both have rank 1 | |
| T-SRV-13 | `test_ten_clients_in_two_independent_rooms` | Ten connected clients, two rooms playing at the same time; every event carries the own room code; scores 500 in room A and 0 in room B | |
| T-SRV-14 | `test_answer_for_other_rooms_question_is_rejected` | `INVALID_ANSWER` | |
| T-SRV-15 | `test_malformed_messages_keep_the_connection` | Seven malformed messages: `INVALID_MESSAGE` each; the connection still works | |
| T-SRV-16 | `test_invalid_length_closes_only_that_connection` | The sender is closed; another client still works | |
| T-SRV-17 | `test_fragmented_and_coalesced_requests` | A login sent one byte per `send`, and two requests in one `send`, are handled correctly | |
| T-SRV-18 | `test_disconnect_in_lobby` | Guest vanishes: list updated. Host vanishes: room closed; ID free again | |
| T-SRV-19 | `test_disconnect_during_quiz_does_not_block_the_room` | The question closes early; the remaining player continues with question 2 | |
| T-SRV-20 | `test_shutdown_notifies_clients_and_releases_the_port` | `SERVER_SHUTDOWN_EVENT`; all threads end; the port can be bound again | |
| T-SRV-21 | `test_unrelated_room_survives_failures` | Room A's only player breaks framing; room B continues | |
| T-CLI-1 | `test_invalid_question_banks_are_rejected` | Empty, malformed and schema-invalid files: non-zero exit, no `SERVER_READY`, not listening | |
| T-CLI-2 | `test_missing_question_bank_is_rejected` | Non-zero exit, no `SERVER_READY` | |
| T-CLI-3 | `test_missing_arguments_are_rejected` | Non-zero exit | |
| T-CLI-4 | `test_ready_signal_then_ctrl_c` | First output line `SERVER_READY`; after SIGINT exit status 0 and the port is released | |
| T-CLI-5 | `test_duplicate_user_id_is_rejected` | The second client exits with `DUPLICATE_USER`; the first continues | |
| T-CLI-6 | `test_two_players_complete_a_quiz` | Two real clients play a complete quiz; Bob 300 points is ranked above Alice 100 | |

`[EVIDENCE E1: complete output of the test command in the official image, with date.]`
`[EVIDENCE E5-E9: selected terminal captures of the manual sessions - start-up, invalid bank,
two rooms with ten clients, disconnect during a quiz, Ctrl+C.]`

### 9.3 Timing tests

T-SRV-11 measures the time between `QUESTION_EVENT` and `QUESTION_RESULT_EVENT` when nobody answers.
T-SRV-19 checks that a question closes early when all remaining players have answered.
`[TEAM: add measured values from your run.]`

### 9.4 Defect records

`[TEAM: keep a table of real defects - ID, date, how found, cause, fix, re-test. The two issues in
Section 7.5 are candidates if you reproduce and confirm them.]`

## 10. Reliability and security

| Topic | Measure | Residual risk |
|---|---|---|
| Input validation | Every frame, envelope and payload field is checked for type, length, range and state before use | - |
| Question bank | Completely validated before the listening socket is opened | - |
| Answer confidentiality | Section 5.4; scores change only when a question closes | Players can share answers outside the system |
| Race conditions | One lock for all state; atomic handlers; no send under the lock; one send lock per socket | Throughput is limited by the single lock (not relevant at this scale) |
| Client disconnect | Detected by `recv()` returning no data or a socket error; the session and its room membership are removed; the room continues | A silent network failure is noticed only when a send fails |
| Slow client | Sends have a 5 s timeout; a client that does not read is disconnected | One blocked send can delay the other events of the same room by up to 5 s |
| Denial of service (in scope) | Frame limit 65,536 bytes checked before buffering; at most 100 connections; at most 10 players per room | No rate limiting; idle connections are not closed |
| Sensitive logging | The log contains user IDs, display names and room events, never answers | Display names are visible to the operator |
| Failure recovery | A failure of one connection never stops the server; after a server restart all state is new | No persistence |

## 11. Project management and contribution

`[TEAM: work breakdown, milestones with dates, repository evidence (commit history), review
practice, individual responsibilities, contribution percentages totalling 100%, changes from the
original plan, and the reference to the AI tool used, as required by the University.]`

## 12. Limitations, future work and references

**Limitations (from the tests and the design).** State is lost when the server stops. A player who
leaves a running quiz cannot rejoin. User IDs are not authenticated and traffic is not encrypted.
One global lock and one thread per client are suitable for tens of clients, not for thousands. The
client prints events while the user is typing and has no countdown.

**Realistic improvements.** Reconnection to a running quiz with a session token; a per-connection
send queue so that a slow client never delays a room; idle time-outs; a countdown reminder event;
TLS for confidentiality.

**Conclusion.** The submitted client and server implement the six required tasks with a documented
length-prefixed JSON protocol over raw TCP sockets, and the behaviour is covered by repeatable tests
in the official Docker image.

**References.** `[TEAM: IEEE style. Candidates: the Coursework I Specification and the Protocol
Reference appendix; CSI201 lecture and lab materials (Lectures 3-6, Labs 4-5); Python 3.12 Standard
Library documentation for socket, threading, struct, json; the AI tool used.]`
