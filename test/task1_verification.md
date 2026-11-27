# Task 1 Docker verification

## Retest on 27 November 2026

Ran on Apple Silicon macOS against `main` at `3e6b675` in the supplied Docker
environment with Python 3.12.16. All 59 tests passed in 44.213 seconds. The four
`ServerStartupTests` passed in a separate run. See [the test run log](test_run_log.txt)
for the exact revision, command and full suite output.

Run the suite from `CSI201_CW1_Docker_Env/`.

```sh
docker compose -f compose.yaml --project-directory ../Codes run --rm python -m unittest discover -s tests -v
```

## Original verification on 26 November 2026

Run on 26 November 2026 on Apple Silicon macOS using a fresh build of the
examiner-provided Dockerfile and the supplied Compose configuration. OpenAI
Codex automated the runs and formatted the captured terminal output.

| Check | Observed result |
| --- | --- |
| Full suite on `main` at `6a1e4a9`, using the commands in its README at that revision | 57 passed. |
| Full suite on [PR #5](https://github.com/Su-JXF/CSI201_CW1/pull/5) at `1572289`, using its `--project-directory` command | 57 passed. At these revisions, the application code, tests and Docker files matched. |
| Start-up with the supplied `questions_50.json` on the PR branch | `SERVER_READY`. The server loaded five quizzes with ten questions each from the supplied file. |
| Client connections on the Compose network | Alice and Bob each logged in from separate client containers and logged out successfully. |
| Start-up tests with the supplied application code | All four passed. They cover missing arguments, a missing bank, empty/malformed/schema-invalid banks, and successful start-up followed by SIGINT. The tests check that rejected banks do not produce `SERVER_READY` and that the port is unreachable after the invalid-bank process exits. |
| Stop the server that loaded the 50-question bank | The container exited with status `0` after SIGINT. |

Run the targeted start-up tests from `CSI201_CW1_Docker_Env/` with the command
verified on PR #5:

```sh
docker compose -f compose.yaml --project-directory ../Codes run --rm python -m unittest discover -s tests -p test_cli.py -k ServerStartupTests -v
```
