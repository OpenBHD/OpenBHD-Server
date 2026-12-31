# Linux service

Each named instance has its own settings, saved reports and bans. The host runs under a temporary unprivileged account. Keep the game data under `/srv/openbhd/game` and make it readable to the service. Home directories are hidden. Keep all binaries and scripts owned by root.

From the server checkout or extracted Linux bundle, install a local practice instance.

```sh
sudo install -d /opt/openbhd-server/dist /etc/openbhd-server
sudo install -m 755 dist/openbhd-host /opt/openbhd-server/dist/
sudo install -m 644 server.py control.py rotation.py /opt/openbhd-server/
sudo install -m 644 systemd/*.service systemd/*.timer /etc/systemd/system/
sudo install -m 640 systemd/practice.conf /etc/openbhd-server/practice.conf
sudo systemctl daemon-reload
sudo systemctl enable --now openbhd-server@practice.service
journalctl -u openbhd-server@practice.service -f
```

Join `127.0.0.1` on port 17480. The example requires both Landlock and seccomp. The host fails closed if either is unavailable. Check support before deploying to a restricted system. The game protocol is intended for trusted networks.

To add a second instance, copy the example configuration to `/etc/openbhd-server/squad.conf`, select another port and change `MODE` to `coop` and `ROTATION` to `BH01,TS01`. Set `BIND` to your private LAN IPv4 address for a LAN match. Then start `openbhd-server@squad.service`. Restart the named unit after editing its settings.

Use `systemctl status openbhd-server@practice.service` to inspect the process. Local records live in `/var/lib/openbhd-server/practice`. The supervisor restarts after failures. Clean stops stay stopped. RCON is disabled in the example.

## Optional daily restart

```sh
sudo systemctl enable --now openbhd-server-restart@practice.timer
systemctl list-timers openbhd-server-restart@practice.timer
```

At 04:30 local time the timer restarts a running instance. Players must reconnect. It never starts an inactive instance or makes up missed runs. Disable the timer with `sudo systemctl disable --now openbhd-server-restart@practice.timer`. Choose either this timer or the console's daily schedule.
