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

Start the server and the two hosts using the same Compose project settings as
the commands below. Alice enters `/create application-layer` and Bob enters
`/create transport-layer`. Note both room codes. The examples use `1001` for
Alice's room and `1002` for Bob's room. Replace those values with the actual
codes, and use the same server name and port as the hosts.

Run the command for your shell from `CSI201_CW1_Docker_Env/`.

### PowerShell

```powershell
$helper = (Resolve-Path -LiteralPath '../video-support/ten_clients.py').Path
docker compose -f compose.yaml --project-directory ../Codes run --rm --name csi201-support `
  --volume "${helper}:/opt/ten_clients.py:ro" `
  python /opt/ten_clients.py --server csi201-server --port 5000 --room-a 1001 --room-b 1002
```

### Bash or zsh

```sh
docker compose -f compose.yaml --project-directory ../Codes run --rm --name csi201-support \
  --volume "$PWD/../video-support/ten_clients.py:/opt/ten_clients.py:ro" \
  python /opt/ten_clients.py --server csi201-server --port 5000 --room-a 1001 --room-b 1002
```

The script is mounted at `/opt` rather than `/code`, because `/code` is the
`Codes/` bind mount and Docker would otherwise leave an empty `ten_clients.py`
placeholder in `Codes/`.

Wait until the script reports that all eight helper clients are ready. Each
host enters `/ready` and `/start` by hand. The helpers answer automatically.
Press Enter in the script's terminal to make all helpers send `/quit`.
