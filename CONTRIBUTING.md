# Contributing to OpenBHD Server

## Pick an issue

Check [open issues](https://github.com/OpenBHD/OpenBHD-Server/issues) and [pull requests](https://github.com/OpenBHD/OpenBHD-Server/pulls) for related work. Comment on the issue before starting so others can coordinate. If nothing matches, [open a report](https://github.com/OpenBHD/OpenBHD-Server/issues/new/choose). Report security problems privately through [security advisories](https://github.com/OpenBHD/OpenBHD-Server/security/advisories/new).

## Submit a change

1. Create a branch from the latest `master` in your fork. Include the issue number in the branch name.
2. Keep the change focused. Record the server and client revisions, game mode, map, player count and bot count where relevant.
3. Open a pull request against `master`. Include the checks you ran and anything you could not verify. Use `Closes #123` for a complete fix or `Refs #123` for partial progress. Replace 123 with the issue number.

## Project checks

For multiplayer problems, record the engine and server revisions, mode, arena or mission ID, player count, bot count and first tick where behaviour differs.

## Where to start

| Task | Implementation | Regression test |
| --- | --- | --- |
| Validate an admin command and its response | `control.py` | `test_control.py` |
| Check rotation order or a scheduled restart | `rotation.py` | `test_rotation.py` |
| Check valid player actions and action limits | `host/admin.hpp` | `host/policy_test.cpp` |
| Check a bot action with a matching local client | `host/bots.hpp` | `host/test.py` |

## Local checks

The Python tests use temporary state and loopback. They need no game files or running server.

```sh
python3 -B -m unittest test_control test_rotation
```

For native changes, install the [build dependencies](README.md#build) and put the engine checkout beside the server. Run from the server root.

```sh
sh host/build.sh ../OpenBHD
g++ -std=c++17 -pthread -I../OpenBHD/native host/policy_test.cpp -o dist/policy_test
dist/policy_test
```

If you have game data, set `GAME_DIR` to your installation directory and run a local simulation.

```sh
BUILD_PEER=1 sh host/build.sh ../OpenBHD
python3 -B host/test.py "$GAME_DIR"
```

See [host checks](host/README.md) for extended rosters and map coverage. A short scripted run checks initial synchronization. Report separately how far you played through the mission.

## Pull requests and agent work

Use temporary state, private test ports and a disposable key for RCON. Agents should keep the listener on loopback, use generated inputs and avoid contacting remote hosts. Leave production servers and schedules untouched. Disable crash reporting with `OPENBHD_CRASH_REPORTS=0` during unrelated tests.

Keep keys, IP lists, game files, saves, raw reports and binaries out of commits. Run `git diff --check`, use a short Conventional Commit title and include commands, results and remaining gaps. Follow [SECURITY.md](SECURITY.md) for private reports.
