# Dedicated server container

Build from the OpenBHD-Server checkout on a Linux x86-64 host with Docker Compose or Podman Compose. The image compiles the host against a [pinned OpenBHD revision](https://github.com/OpenBHD/OpenBHD/tree/0aeaba6e25e69f28085af1257bf27ef7ba5e3a0f). The build needs internet access. No game data goes into the image.

## Start a session

Set `GAME_DIR` to an absolute path readable by the container. A separate folder containing copies of `resource.pff`, `localres.pff` and `EXP1.PFF` keeps unrelated files out of the mount. Preserve file names and capitalization. Never use the game directory as a build context.

```sh
export GAME_DIR="$HOME/Games/Delta Force Black Hawk Down"
docker compose up --build -d
docker compose logs -f server
```

For Podman use `podman compose` in place of `docker compose`. The server starts BH01 with two slots. Connect matching OpenBHD clients to `127.0.0.1` on TCP port `17480`. Use `docker compose down` to stop. The named state volume preserves bans between sessions.

The default port is local to this machine. To accept players on a trusted LAN, set `HOST_IP` to an address assigned to the host's LAN interface. Keep the port restricted to that network. For example, replace the address below with your own.

```sh
HOST_IP=192.168.1.50 HOST_PORT=17480 PLAYERS=4 MISSION=TS01 docker compose up -d
```

Choose two, three or four players. The host waits for the selected roster. With rootless networking, several clients can appear under one translated IP. Check player addresses before applying an IP ban.

## Optional administration

RCON is off by default. To enable it for one session, first stop the usual service. Generate a private key once inside the state volume. The exclusive file mode prevents overwriting an existing key.

```sh
docker compose down
docker compose run --rm --entrypoint python3 server -c 'import os,secrets
os.umask(0o077)
with open("/state/rcon.key","x") as key:
    key.write(secrets.token_hex(32))'
docker compose run -d --name openbhd-admin --service-ports server --players 2 --mission BH01 --rcon-key /state/rcon.key
docker exec openbhd-admin python3 -B server.py --rcon-key /state/rcon.key --command status
```

Use `--command help` to list commands. The listener stays on the container's loopback interface. For remote use, connect to the host over SSH and run the same exec command. Keep TCP port 17481 unpublished. Stop and remove the one-off container with `docker stop openbhd-admin` followed by `docker rm openbhd-admin`.

## Storage

The process runs as UID 10001 with no Linux capabilities. Compose mounts the root filesystem and game directory read-only. Only the state volume and temporary storage are writable. If a mount is denied, check host permissions and SELinux labels on a separate copy of the game data. Avoid relabeling the installed game.
