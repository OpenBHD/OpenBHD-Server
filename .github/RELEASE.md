## Dedicated host and administration console

Host a co-op session for two to four players or a competitive match for up to 32. The desktop console includes map rotation, player management and scheduled tasks.

### Deployment

Extract the folder for your platform. Start with a private practice server. Back up configuration, bans and rotation files before changing versions. Keep administration ports on a trusted network.

### Compatibility

Players need matching OpenBHD clients. Keep your own licensed game archives outside the distribution. The Linux package also includes systemd examples.

[Host setup](https://github.com/OpenBHD/OpenBHD-Server#readme) · [Administration](https://github.com/OpenBHD/OpenBHD-Server/blob/master/ADMIN.md)

### Verify the download

Compare the package with `SHA256SUMS`. To verify its GitHub provenance, replace `FILE` with the downloaded filename.

```sh
gh attestation verify FILE --repo OpenBHD/OpenBHD-Server
```
