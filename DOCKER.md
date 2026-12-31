# Dedicated server container

Use rootless Docker Compose or rootless Podman Compose on Linux AMD64 or ARM64. Run commands from the OpenBHD-Server checkout. Match clients to the [engine revision used by this build](https://github.com/OpenBHD/OpenBHD/tree/e8fb7bdfbc1d829f9cf093cfadfa837c21e06835). No game data goes into the image.

## Build desktop bundles

From the server checkout, run this command with Docker Buildx. Use a new output directory. On ARM hosts, use a builder with AMD64 emulation or a remote AMD64 builder.

```sh
docker buildx build --platform linux/amd64 -f Dockerfile.build --output type=local,dest=out .
```

The Ubuntu 26.04 builder downloads a checksum-verified engine snapshot, compiles both hosts and runs the Python tests. Set `--build-arg JOBS=4` to use four compiler processes. The final stage exports files without starting a server. No game installation is needed to build.

Copy the appropriate `OpenBHD-Server` folder to the target computer. Install Python 3.10 or newer with Tk for the desktop console. On Ubuntu 26.04, install `python3-tk`. Keep the folder beside `OpenBHD-Launcher` if you use the launcher.

| Bundle | Start the console from the export directory |
| --- | --- |
| Linux x64 | `python3 linux-x64/OpenBHD-Server/server.py` |
| Windows x64 | `py -3 windows-x64\OpenBHD-Server\server.py` |

Select your installed game folder in the console. To run the command line server, append `--headless --game "PATH_TO_GAME"`. See [server administration](ADMIN.md) for settings. The separate `Dockerfile` builds the headless service used by Compose.

## Verify the image index

The container workflow publishes SLSA build provenance for the multi-platform manifest index in GHCR. Sign in to GitHub CLI and authenticate your container client with GHCR. Inspect the desired version and copy the top-level **Digest** including `sha256:`. The architecture entries each have a different digest.

```sh
docker buildx imagetools inspect ghcr.io/openbhd/openbhd-server:dev
```

Replace `DIGEST` below with the full index digest. Use [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) to verify the repository, then compare the reported commit and workflow with the expected container build.

```sh
export SERVER_IMAGE=ghcr.io/openbhd/openbhd-server@DIGEST
gh attestation verify "oci://$SERVER_IMAGE" --repo OpenBHD/OpenBHD-Server
```

Stop if verification fails. Keep `SERVER_IMAGE` set in this shell so Compose pulls the same verified index even if the tag moves.

## Choose the game type

Compose defaults to cooperative play. For a four-slot team deathmatch set these variables before starting the service.

```sh
export MODE=tdm PLAYERS=4 ROTATION=TDMM_01A,TDMR_01A
export FRAG_LIMIT=20 TIME_LIMIT=15
```

For free-for-all play use `MODE=dm`, choose two to four players and set `ROTATION=DMM_01H,DMR_01A`. Use `MISSION` for a single match without rotation. An empty mission selects the range for competitive play or Marka Breakdown for co-op.

## Start a session

Set `GAME_DIR` to an absolute path readable by the container. A separate folder containing copies of `resource.pff`, `localres.pff` and `EXP1.PFF` keeps unrelated files out of the mount. Preserve file names and capitalization. Never use the game directory as a build context.

```sh
export GAME_DIR="$HOME/Games/Delta Force Black Hawk Down"
docker compose pull server
docker compose up --no-build -d
docker compose logs -f server
```

The package currently requires registry access. If you cannot pull it, use the local build below. The default image is `ghcr.io/openbhd/openbhd-server:dev`. Set `SERVER_IMAGE` before pulling to select a specific published version or digest. For a local build without registry access, use the following commands instead. The build still needs internet access for the compiler, runtime and pinned engine source.

```sh
export SERVER_IMAGE=localhost/openbhd-server:local
docker compose up --build -d
```

For Podman use `podman compose` in place of `docker compose`. The server starts BH01 with two slots. Connect matching OpenBHD clients to `127.0.0.1` on TCP port `17480`. Use `docker compose down` to stop. The named state volume preserves bans between sessions.

The default port is local to this machine. To accept players on a trusted LAN, set `HOST_IP` to an address assigned to the host's LAN interface. Keep the port restricted to that network. For example, replace the address below with your own.

```sh
HOST_IP=192.168.1.50 HOST_PORT=17480 PLAYERS=4 MISSION=TS01 docker compose up -d
```

Set `ROTATION=BH01,TS01` for a two-mission rotation. The first entry overrides `MISSION`. Leave `ROTATION` empty for one mission.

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

## Image publication

The [container workflow](.github/workflows/container.yml) builds on native AMD64 and ARM64 runners. Each runner exports a Zstandard-compressed OCI image and scans it with checksum-verified Trivy 0.77.0. A fixable high or critical vulnerability blocks publication. This check excludes findings with no available fix.

After both scans pass, a separate job copies the scanned images by digest and creates a multi-platform index. Pushes to `master` update `dev`. A tag such as `v1.2.3` on a commit in master publishes `1.2.3`. Pull requests and manual runs only build and scan. Use a recent container runtime that supports OCI Zstandard layers.

## Bot slots and sandbox

`PLAYERS=2 BOTS=1 SKILL=2 MODE=dm MISSION=BH00 docker compose up` runs a practice match when `GAME_DIR` is set. The player count includes bots. Set `OPENBHD_SANDBOX=required` for a fail-closed native host or `OPENBHD_SANDBOX=report` to inspect support. Keep the game port bound to loopback for local testing.
