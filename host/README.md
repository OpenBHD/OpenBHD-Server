# Dedicated multiplayer host

Use the same [OpenBHD](https://github.com/OpenBHD/OpenBHD) checkout for the server and each client. The dedicated host runs the shared simulation and leaves all two to four player slots free. The first client controls the lead slot. Clients built before dedicated hosting was added will reject the new lobby option.

## Build and run

Run commands from the server repository root. On Linux install GCC with C++17 support and GNU Make. Replace the example game directory with the location of your own installation.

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
dist/openbhd-host "$GAME_DIR" BH00 4 17480 --mode tdm --arena TDMM_01A --frag-limit 20 --time-limit 15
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

Use `--all-maps` to run 84 sessions across the range and both campaigns. Each session checks the first 90 simulation ticks.


The suite also runs two to four players in deathmatch and four players in team deathmatch. The range tests check kills, respawn, scoring and round termination. Add `--all-arenas` to exercise 90 ticks with four players on each archived multiplayer map.
