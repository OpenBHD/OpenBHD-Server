# Running a match

Select the game folder, starting mission and player count in **Console**. Use **Missions** to set up the rotation, a local mission pack and the target simulation rate. Return to **Console** and click **Start server**.

## Match rules

Select a game type before starting. Each type has a separate map list and rotation. The server sends the map and rules to joining clients.

| Game type | Slots | Maps | Scoring |
| --- | --- | --- | --- |
| Cooperative | 2 to 4 | Campaign, range or matching mission pack | Mission objectives |
| Deathmatch | 2 to 32 | DM maps and BH00 | Individual frags |
| Team deathmatch | Even counts from 4 to 32 | TDM maps and BH00 | Odd slots against even slots |

In competitive games set the frag limit from 1 to 100 and the time limit from 1 to 120 minutes. Defaults are 10 frags and 15 minutes. Players respawn after three seconds. The match ends on reaching the frag limit or when time expires. A tie at timeout is a draw. The player list shows team, frags and deaths. **Statistics** includes the time left.

Use `mode` and `maps` in the console or RCON. A change such as `mode tdm` ends the current session, clears the old rotation, opens the range and selects the nearest valid roster size. Use `map TDMM_01A` to change maps. A rotation such as `rotation TDMM_01A,TDMR_01B` opens the next lobby immediately after an arena result. Set a one-map rotation to repeat a map. Without rotation the server stops after the arena match.

Reports include the mode, winner, limits and per-slot scores. A winner of zero indicates no winner. In team deathmatch the winner is the team number.

## Change missions

Choose a mission and click **Add**. Select a row to move or remove it. **Apply rotation** updates a running server without interrupting play. An empty rotation disables automatic changes. **Change now** loads the code in the mission selector immediately. **Next mission** advances through the list, returning to its first entry after the last map.

When a mission ends in victory or defeat, an enabled rotation opens the next lobby after 15 seconds. If the clients disconnect during that countdown, the lobby can open sooner. Players must reconnect after every change. An interrupted match without a reported outcome does not advance automatically.

To schedule a one-time action, choose **restart**, **next** or **stop**, enter 1 to 1440 minutes and click **Schedule**. A new timer replaces the previous one and takes precedence over automatic rotation. **Cancel timer** clears it. Timers end with the current host process.

## Daily restart

In **Missions**, check **Local time** and enter a 24-hour time such as `04:30`. Click **Apply** for a running host. Uncheck the box and click **Apply** to disable it. For unattended use add `--daily 04:30` to the launch command. The time uses the server operating system clock, usually UTC in Docker.

The supervisor restarts the current mission once per local date during the selected minute. Players must reconnect. The setting survives map changes until the supervisor closes. It does not catch up after downtime. A one-time command due at the same instant takes priority.

## Command line

Use a comma-separated list of unique codes. Its first mission starts the server. Use the same rate-capable engine build on every machine. The default rate is 40 ticks per second. Other targets are 32, 64 and 125. Slow clients can reduce the observed rate.

```sh
python3 server.py --headless --game "$GAME_DIR" --players 3 --rotation BH01,BH02,TS01 --rate 32
```

These commands work in the console and through [loopback RCON](README.md#remote-administration).

| Command | Effect |
| --- | --- |
| `map BH01` | Start a new lobby on BH01 |
| `restart` | Reopen the current mission with the current settings |
| `rotation` | List the live rotation |
| `rotation BH01,BH02` | Replace the rotation |
| `rotation off` | Disable automatic changes |
| `next` | Advance one mission |
| `schedule 15 restart` | Restart after 15 minutes |
| `cancel` | Clear the one-time timer |
| `daily 04:30` | Set the daily restart time |
| `daily` | Check the daily setting |
| `daily off` | Disable daily restarts |
| `mods` | List local mission packs |
| `mod Training` | Restart using the Training pack |
| `mod default` | Restore normal installed mission lookup |
| `rounds` | Show the ten most recent reports |

## Mission packs

Choose **Folder** before starting the server, or supply `--mods /path/to/packs --mod Training`. Place a trusted mission at `Training/ccbh01.bms` under the selected folder for BH01. Use one file per mission code. Include the matching WAC, terrain, model and cinematic sidecars as needed. Each mission needs enough start markers for the roster. Keep the pack directory read-only while running.

Only short pack names containing letters, digits, underscores and hyphens are supported. Start names with a letter or digit. Keep each pack below 4097 entries and each file at or below 128 MiB. Links are rejected. Do not put an entire game installation in a pack. No files are transferred. Players supply identical files and append `--map "C:\Missions\Training\ccbh01.bms"` to the join command. Default lookup uses installed CampaignCoop missions where available.

## Local reports

**Rounds** lists the last 100 sessions that reached a simulation tick. Records in `rounds.json` under the state folder contain the UTC end time, map, pack, roster size, simulation time, tick count, rejections and outcome. Reports use the last host sample, which can precede disconnect by a second. Reports omit player addresses. They stay local unless requested by an authenticated administrator. Delete the file while the console is closed to clear history.

## Practice and co-op bots

`--players` is the total roster. `--bots` reserves the last slots for computer players. Leave at least one human slot. Humans keep the leading slots and start the match by joining. In team deathmatch with two bots, P1 and P2 oppose each other, each with one bot.

```sh
python3 server.py --headless --game "$GAME_DIR" --mode dm --mission BH00 --players 2 --bots 1 --skill 2
python3 server.py --headless --game "$GAME_DIR" --mission TS01 --players 4 --bots 2 --revive
```

The bot controller checks terrain and object visibility, turns towards targets and fires short bursts with ordinary ammunition, cooldowns and reloads. Skill levels 1 to 3 adjust reaction time, aim, detection distance and turn speed. Co-op bots follow nearby humans and can assist with revives when enabled. They use local steering. They may get stuck around buildings and cannot solve scripted objectives independently.

## Live administration

Use the server console or authorized loopback RCON. Slot numbers start at one.

| Command | Effect |
| --- | --- |
| `inspect 2` | Show the slot's address, bot flag, controls status, suppressed input count and score |
| `violations` | List slots whose action packets were filtered this round |
| `freeze 2` and `unfreeze 2` | Suspend or resume human controls while simulation and damage continue |
| `lock` and `unlock` | Close or reopen lobby admissions. Unlock to let outstanding human slots fill. |
| `skill 3` | Set bot difficulty without restarting |
| `bots` and `skill` | Read the current bot settings |

These commands start a new lobby after validating the settings. All players need to rejoin.

| Command | Allowed values |
| --- | --- |
| `bots 1` | Zero to 31, leaving a human slot |
| `slots 3` | Total slots including bots. See match rules above. |
| `rate 64` | 32, 40, 64 or 125 |
| `frags 15` | 1 to 100 in an arena |
| `minutes 10` | 1 to 120 in an arena |

An action burst or conflicting selection can be accidental. Check the logs before removing a player. Counters reset for each lobby and are included in completed round reports.
