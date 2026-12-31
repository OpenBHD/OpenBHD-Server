# Server directory proposal

The current native host is for trusted networks. This design describes a future public browser. It does not enable public hosting or publish anyone's LAN address.

## Classic games

Use [NovaHQ's documented server list](https://novalobby.net/#api) for the Classic tab. Request [active BHD games](https://novalobby.net/api/servers/active/BHD) only when the player opens or refreshes the tab. The response contains a top-level `BHD` object. Read `TotalServers`, `TotalPlayers` and `Servers`. Display clean names, map, mode, capacity and version requirements. Discard player lists and markup. Label the source and last refresh time. Use a short cache and back off on failure.

The [BHD lobby](https://nw.novahq.net/bhd) and NovaHQ's web list refer to the same community service. Its public guide describes read endpoints. Ask the operator before implementing a publisher. Keep the original client separate from native sessions until cross-client join tests pass.

## Native games

Run a small standalone HTTPS service on the forum host with its own service account, database and request limits. Keep the forum login and game credentials separate. SQLite is enough for an initial deployment. Losing the directory should leave direct connect, LAN discovery and active games working.

- Server operators explicitly opt in. Start with approved test hosts. Give each host a revocable credential. Use a short-lived lease with a fresh nonce, authenticate renewals and reject stale or repeated requests.
- Accept the public address observed on the connection and a validated game port. Handle trusted proxy headers only at a configured ingress. Verify ownership of the game endpoint before listing. Never fetch an arbitrary host URL or accept a request to probe another address.
- Renew once a minute with jitter. Drop the record after three missed renewals. Accept an authenticated shutdown message. Keep stale entries out of cached responses.
- Return a bounded, paginated list with server ID, name, game endpoint, protocol version, build, map, mode, required mod hashes, slots, bot count, join state and last update. Omit player identities, RCON endpoints, filesystem paths and secrets.
- The launcher filters by protocol, build and mod set. A fixed roster already in play is view-only. Treat labels as plain text. Joining and installing any required mods are separate decisions.
- Keep direct traffic between client and game server. A list does not provide NAT traversal, a relay or authentication of the gameplay connection. Keep public joins disabled until that connection is ready for untrusted peers.

## Cost and checks

Ten always-on servers with one renewal per minute generate 14,400 requests a day. Fifty generate 72,000 before browser requests. Reuse the forum host first. For a managed trial compare [Workers limits](https://developers.cloudflare.com/workers/platform/pricing/) and [D1 row charges](https://developers.cloudflare.com/d1/platform/pricing/). Count index writes and client refreshes separately.

Before deployment test lease expiry with a fake clock, duplicate registration, revoked hosts, forged proxy headers, invalid ports, oversized names, expired cache entries and mixed client versions. Verify that no LAN game contacts the directory without consent. Confirm direct join still works during an outage. Document retention and operator removal before opening registration.
