# OpenBHD Server

[![Nightly](https://github.com/OpenBHD/OpenBHD-Server/actions/workflows/nightly.yml/badge.svg)](https://github.com/OpenBHD/OpenBHD-Server/actions/workflows/nightly.yml)

A dedicated host and desktop console for up to 32 [OpenBHD](https://github.com/OpenBHD/OpenBHD) players. The host runs the simulation without taking a player slot. It reads your installed game data and accepts matching OpenBHD clients on a trusted network.

[![Team deathmatch with four connected players](screenshots/team-deathmatch.webp)](screenshots/team-deathmatch.webp)

[Co-op console during Marka Breakdown](screenshots/server.webp)

## Docker and nightly builds

[Build with Docker](DOCKER.md) or download a [nightly build](https://github.com/OpenBHD/OpenBHD-Server/actions/workflows/nightly.yml). Sign in to GitHub, open the latest run with a successful **build** job and download the artifact. Extract it and verify the files with `sha256sum -c SHA256SUMS`.

The nightly job checks `master` daily. Changes to the build container or nightly workflow trigger an immediate check. A commit that already built successfully is skipped. Failed builds retry on the next check. Artifacts expire after 14 days.

## Build

Clone the engine and server side by side. Use Python 3.10 or later with Tk for the desktop console.

```sh
git clone https://github.com/OpenBHD/OpenBHD.git
git clone https://github.com/OpenBHD/OpenBHD-Server.git
cd OpenBHD-Server
```

**Windows** requires the x64 Native Tools Command Prompt with the Visual Studio C++ workload and Windows SDK.

```bat
host\build.cmd ..\OpenBHD
py -3 server.py
```

**Linux** requires GCC, Make and Python. Install `python3-tk` for the console.

```sh
sh host/build.sh ../OpenBHD
python3 server.py
```

## Host a game

See the [administration guide](ADMIN.md) for mission rotation, scheduled restarts, custom packs, tick rates and local round reports.

Choose the game folder, game type, map and player count. The default address accepts local clients only. For a LAN game, enter your computer's private IPv4 address and allow TCP 17480 from that network. Click **Start server**. All players join with the same client build and game data.

```bat
BHD64.exe --join "C:\Games\Delta Force Black Hawk Down" 192.168.1.50
```

Replace the address with the host address. The mission starts when every slot is filled. A disconnect or kick ends the session. Press **F6** to focus the command line. Type `help` for commands. Use the up and down keys to recall commands. IPv4 bans persist in `~/.openbhd-server/bans.txt`.

For unattended use, see [Linux service units](systemd/README.md) or [Docker Compose](DOCKER.md). To run the host directly, use the command below.

```sh
python3 server.py --headless --game "$GAME_DIR" --mission BH01 --players 2 --revive
```

## Bots

Set **Players** to the total roster and **Bots** to the number of computer players. Leave one or more human slots. For a local duel on the weapons range, run the following command and join `127.0.0.1`.

```sh
python3 server.py --headless --game "$GAME_DIR" --mode dm --players 2 --bots 1 --skill 2
```

See [bot behavior and admin commands](ADMIN.md#practice-and-co-op-bots) for skill levels, co-op support and input controls.

## Deathmatch

Choose **Deathmatch** for 2 to 32 players or **Team deathmatch** for two equal teams of 2 to 16. Campaign co-op supports 2 to 4 players. Pick a stock multiplayer map from the mission list. BH00 is also available for practice. The game starts when all slots fill. Everyone joins with the same command shown above.

```sh
python3 server.py --headless --game "$GAME_DIR" --mode dm --arena DMM_01H --players 3
python3 server.py --headless --game "$GAME_DIR" --mode tdm --rotation TDMM_01A,TDMR_01A --frag-limit 20 --time-limit 15
```

Run one command at a time. The second example alternates between Black Hawk Down and Team Sabre. Each new round opens a fresh lobby. Players must reconnect. The initial arena rules use a common rifle loadout. Stock multiplayer rules, weapon pickups and original client interoperability are incomplete.

## Remote administration

RCON is off by default. OpenBHD uses its own token-authenticated line protocol on loopback. For remote use, forward TCP 17481 with SSH. Never expose the unencrypted control socket to the network. Source RCON clients are incompatible.

Create a private key file outside the checkout. Run the last command in a second terminal.

```sh
umask 077
python3 -c "import secrets; print(secrets.token_hex(32))" > "$HOME/.openbhd-key"
python3 server.py --rcon-key "$HOME/.openbhd-key"
python3 server.py --rcon-key "$HOME/.openbhd-key" --command status
```

Use `ssh -N -L 17481:127.0.0.1:17481 user@server` from another machine with a securely provisioned copy of the key. Use `help` for the list of remote commands. The control channel accepts no shell commands.

## Compatibility and testing

[Host checks](host/README.md) cover input validation, action rate limits and short multiplayer simulations. The host owns movement, health and ammunition. These checks cannot detect every cheat. Game traffic is unauthenticated and unencrypted. Original 32-bit clients cannot join. Full campaign parity is still in progress.

[MIT license](LICENSE) · [Security](SECURITY.md)
