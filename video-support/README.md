# Video support (not part of the submission)

This directory contains a helper used only to record the demonstration video.
It is not part of the submitted implementation and must be removed before the
final submission.

`ten_clients.py` starts eight additional instances of the submitted
`client.py` and drives them through standard input, so that ten real clients
(Alice, Bob and the eight helpers) are connected to one server in two rooms.
It does not import any submitted module and does not change `Codes/`.

| Helpers | Room | Behaviour |
|---|---|---|
| A02 to A05 | Alice's room (Application Layer) | Join, `/ready`, answer every question correctly |
| B02 to B05 | Bob's room (Transport Layer) | Join, `/ready`, answer every question incorrectly; B05 leaves question 1 unanswered |

## Usage

Alice and Bob start their clients and create their rooms by hand first. Then,
from `CSI201_CW1_Docker_Env/`, with the room codes shown by the two hosts:

    docker compose -f compose.yaml --project-directory ../Codes run --rm --name csi201-support \
      -v "$PWD/../video-support/ten_clients.py:/opt/ten_clients.py:ro" \
      python /opt/ten_clients.py \
      --server csi201-server --port 5000 \
      --room-a <room code of Alice> \
      --room-b <room code of Bob>

The script is mounted at `/opt` rather than `/code`, because `/code` is the
`Codes/` bind mount and Docker would otherwise leave an empty `ten_clients.py`
placeholder in `Codes/`.

The script prints one line for each step of each helper, and then waits. The
hosts press `/ready` and `/start` by hand; the helpers answer automatically.
Press Enter in the script's terminal to make all helpers send `/quit`.
