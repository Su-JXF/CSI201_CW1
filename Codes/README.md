# CSI201 Coursework I - Networked Quiz Tournament

Command-line quiz tournament over raw TCP sockets. Python 3.12 Standard Library only.

## Files

| File | Purpose |
|---|---|
| `server.py` | Server: validation of the question bank, rooms, timing, scoring |
| `client.py` | Command-line client |
| `protocol.py` | Application-layer protocol shared by both programs (framing and message envelope) |
| `question_bank.py` | Loading and validation of the question bank (used by the server only) |
| `questions.json` | Question bank: 2 quizzes, 6 questions each |
| `tests/` | `unittest` test suite |

## Start-up commands

Inside the examiner-provided Docker image, in the directory that contains these files:

    python3 server.py --host <server_IP> --port <port> --questions <json_path>
    python3 client.py --server <server_IP> --port <port> --id <user_id> --name <display_name>

In the examiner Docker environment, run the commands from `CSI201_CW1_Docker_Env/`, which sits beside
this directory (`Codes/`). The compose file mounts its project directory at `/code`; the option
`--project-directory ../Codes` makes this directory the project directory. Use the same prefix for the
server and every client. One terminal per program:

    docker compose build
    docker compose -f compose.yaml --project-directory ../Codes run --rm --name csi201-server python server.py --host 0.0.0.0 --port 5000 --questions questions.json
    docker compose -f compose.yaml --project-directory ../Codes run --rm python client.py --server csi201-server --port 5000 --id 1001 --name Alice
    docker compose -f compose.yaml --project-directory ../Codes run --rm python client.py --server csi201-server --port 5000 --id 1002 --name Bob

The server prints `SERVER_READY` after the question bank has been validated and the listening
socket is open. If the question bank is invalid, the server prints `ERROR: invalid question bank: ...`
to standard error, exits with status 1 and does not listen. Stop the server with Ctrl+C.

Run the tests from the same environment directory. The `-T` option disables the terminal for this non-interactive run.

    docker compose -f compose.yaml --project-directory ../Codes run --rm -T python -m unittest discover -s tests -v

## Client commands

| Command | Action |
|---|---|
| `/help` | Show the command list |
| `/quizzes` | List the available quizzes |
| `/rooms` | List the rooms that can be joined |
| `/create <quiz_id>` | Create a room for a quiz and become its host |
| `/join <room_code>` | Join a room |
| `/players` | Show the players in your room and their readiness |
| `/ready`, `/unready` | Set or clear your readiness |
| `/start` | Host only: start the quiz |
| `/answer <A\|B\|C\|D>` | Answer the open question (typing only `A`, `B`, `C` or `D` also works) |
| `/score` | Show the current leaderboard of your room |
| `/leave` | Leave your room |
| `/quit` | Log out and exit (Ctrl+C and end of input also close the client) |

## Play a two-player quiz

1. In Alice's client, enter `/quizzes`, then `/create transport-layer`.
   Note the room code printed by the client.
2. In Bob's client, enter `/rooms` and then `/join <room_code>`, using the code shown to Alice.
   Either player can enter `/players` to check the room membership.
3. Both players enter `/ready`. Alice, the host, enters `/start`.
4. When each question opens, each player enters one choice from A to D. After the last
   question, both clients display the final leaderboard and return to the main menu.
5. Enter `/quit` in each client, then press Ctrl+C in the server terminal.

If a client cannot connect, check that the server reached `SERVER_READY`, then check the server
container name, port and Compose project settings in the two launch commands. If a client receives
`DUPLICATE_USER` or `DUPLICATE_NAME`, use an ID and display name that no active client is using.

## Rules and assumptions

- **Identity.** User ID and display name: 1-64 printable characters each, not only spaces (the task sheet sets no format).
  Both must be unique among the active users. A duplicate is rejected (`DUPLICATE_USER`,
  `DUPLICATE_NAME`) and the first user is not affected. An ID is free again after its user disconnects.
- **Rooms.** The creator is the host. A room holds at most 10 players and can be joined only before
  the quiz starts. A user is in at most one room.
- **Start.** Only the host can start, and only when every player in the room, including the host, is ready.
- **Host leaves before the start:** the room is closed and the other players return to the main menu.
- **Questions** are asked in file order. A question closes when its `time_limit` expires or when
  every active player has answered, whichever comes first. The next question follows after 3 seconds.
- **Answers.** One answer per player per question. It cannot be changed. A late, duplicate or invalid
  answer is rejected with an error and scores nothing.
- **Scoring.** A correct accepted answer scores the `points` of the question; everything else scores 0.
  Scores change only when a question closes.
- **Leaderboard.** Highest score first; equal scores share a rank; ties are listed by user ID.
- **A player leaves or disconnects during the quiz:** the quiz continues for the others. The player
  keeps the score reached so far and is shown as `[left]`.
- **After the quiz** the room is removed and its players return to the main menu.
- **Question bank.** Any violation of the schema makes the complete file invalid.
- **Malformed messages.** A frame that is not valid UTF-8 JSON, or a request with missing or wrong
  fields, gets an `INVALID_MESSAGE` error and the connection stays open. A frame with an invalid
  length (0 or more than 65,536 bytes) closes that connection only.

## Known limitations

- All state is in memory. Nothing is kept after the server stops, and a user cannot rejoin a running quiz.
- There is no authentication: a user ID is only checked for uniqueness.
- Messages are not encrypted.
- The client prints server events as they arrive, so an event can appear while a command is being typed.
- The server accepts at most 100 connections at the same time.
- The client does not show a live countdown; it shows the time limit when the question arrives.
