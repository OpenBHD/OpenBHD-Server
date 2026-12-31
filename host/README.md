# Dedicated multiplayer host

Use the same [OpenBHD](https://github.com/OpenBHD/OpenBHD) checkout for the server and each client. The dedicated host leaves every player slot available. Deathmatch supports 2 to 32 players. Team deathmatch supports even rosters from 4 to 32. Campaign co-op retains its 2 to 4 player limit. The first client controls the lead slot. Clients built before dedicated hosting was added will reject the new lobby option.

## Build and run

Run commands from the server repository root. On Ubuntu 26.04 install `g++`, `make` and `libcurl4-openssl-dev`. Replace the example game directory with the location of your own installation.

```sh
sh host/build.sh ../OpenBHD
dist/openbhd-host "/games/Delta Force Black Hawk Down" BH01 3 17480 --revive
```

In the Visual Studio x64 Native Tools prompt on Windows use

```bat
host\build.cmd ..\OpenBHD
dist\openbhd-host.exe "C:\Games\Delta Force Black Hawk Down" BH01 3 17480 --revive
```

For team deathmatch the native host uses BH00 as its base and loads the selected map from the game archives.

```sh
dist/openbhd-host "$GAME_DIR" BH00 32 17480 --mode tdm --arena TDMM_01A --frag-limit 20 --time-limit 15
```

The default bind address is loopback. For LAN play append `--bind 192.168.1.45` using your server's private address. Allow TCP port 17480 only from trusted clients. Every player starts the matching client with

```bat
BHD64.exe --join "C:\Games\Delta Force Black Hawk Down" 192.168.1.45 17480
```

Use the same game installation contents on each machine, including optional CampaignCoop maps. The mission starts when every player has submitted input. A lobby that does not fill expires five minutes after the last admission.

## Administration

The host accepts one command per line on standard input and writes JSON events to standard output.

| Command | Effect |
| --- | --- |
| `status` | Emit current player and tick statistics |
| `kick 2` | Remove player two and end the fixed roster session |
| `ban 192.168.1.20` | Block an address and end the session if connected |
| `unban 192.168.1.20` | Allow an address |
| `stop` | Close the session |

Pass `--bans FILE` to seed the ban list from a text file containing one IPv4 address per line. The standalone binary keeps changes in memory. A supervising process can store these changes between runs.

## Network limits

Use current clients for rosters above four. Input packets and small sessions retain the original 320-byte size. At 32 players, the server sends each client a 2,328-byte frame per simulation tick. At 64 ticks per second, that requires about 38 Mbit/s of outbound capacity before TCP overhead. The slowest peer can delay the whole match.

The host operates one match at a time. It accepts one valid control packet per player per tick, checks movement ranges and rejects out-of-order inputs. It calculates elapsed time, health, ammunition, movement and revives itself. Each player has a budget of 24 discrete actions that refills at 20 per second. Movement and held fire use separate continuous controls.

Bans identify addresses, which can be shared by multiple players. The transport has no authentication or encryption. The server cannot detect aim assistance. A disconnect or invalid packet can end the entire match. Keep the game port on a trusted LAN. Retail multiplayer uses a different protocol.

## Tests

The policy unit test needs only the engine sources.

```sh
mkdir -p dist
g++ -std=c++17 -pthread -I../OpenBHD/native host/policy_test.cpp -o dist/policy_test
dist/policy_test
```

The Linux integration suite needs both campaigns. It uses the engine's QA client with the same networking and simulation code as the playable build. It checks bans, removal and malformed movement, then compares 90 ticks of movement, firing and reloading on BH00 and TS01 for two, three and four players. It does not test full mission completion.

```sh
BUILD_PEER=1 sh host/build.sh ../OpenBHD
python3 -B host/test.py "/games/Delta Force Black Hawk Down"
```

Use `--large` to run just the extended roster tests. They exercise slot 32 administration, launch up to 32 simultaneous native client processes and compare final player states on two arenas. The same maps also run with 31 bots and a single client. Two practice rounds verify kills, respawning and the winner with 32 clients.

On Linux x64, 32 local QA processes agreed after 90 ticks on DMM_01H and TDMM_01A. A rootless Podman host completed the 32-player team practice round at tick 225. The Windows host running under Wine also completed the DMM_01H opening with 32 Linux clients. These checks use scripted controls over loopback. They do not measure internet latency or full matches with human players.

Use `--all-maps` to run 84 sessions across the range and both campaigns. Each session checks the first 90 simulation ticks.


The suite also runs two to four players in deathmatch and four players in team deathmatch. The range tests check kills, respawn, scoring and round termination. Add `--all-arenas` to exercise 90 ticks with four players on each archived multiplayer map.

## Input checks and bots

The host validates wire revision, tick order, finite angles, action mask and movement axes before processing player controls. The server controls the simulation clock, health, hit tests, ammunition and scores. A separate trigger budget allows 12 immediate presses and replenishes at 15 presses per second. Sustained fire uses weapon cooldowns. Excessive action rates and mutually exclusive posture or equipment selections suppress action and trigger inputs for that tick and increment a per-slot counter. The session continues and all clients receive the same sanitized controls. Malformed wire packets still terminate the fixed roster.

These checks cannot determine intent or detect all aim assistance. They do not authenticate clients. Do not expose the game or RCON directly to the public internet.

The optional bot controller runs once per simulated frame. It reserves trailing slots before admitting players and emits normal controls into the existing frame stream. No separate client process is necessary. See [administration](../ADMIN.md) for limits and commands.

The integration suite now includes a practice duel where an ordinary client checks the bot's win and ammunition use. Mixed rosters cover one to three bots across co-op, DM and TDM. `BUILD_PEER=1` builds both required peers. Use `--bot-peer FILE` for a separate practice client.

On Linux, the host applies Landlock and seccomp at startup when available. Use `OPENBHD_SANDBOX=report` to print the result or `OPENBHD_SANDBOX=required` to refuse startup without both protections. The Python supervisor still needs write access to the state directory.
