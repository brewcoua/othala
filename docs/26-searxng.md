# SearXNG

The `searxng` module runs a local [SearXNG](https://docs.searxng.org), a metasearch engine, for
Pi's `web_search` tool ([`25-pi.md`](25-pi.md#web)). It listens on `127.0.0.1:8888` only. The
container starts on the first request and stops after 15 minutes without one, so it costs nothing
while unused, and any number of Pi sessions share it. The module also installs chromium, which
Pi's `web_render` runs headless.

```
modules/tools/searxng/home/.config/
├── containers/systemd/searxng.container   # the Podman quadlet: image, port, settings, secret
├── systemd/user/searxng.socket            # 127.0.0.1:8888, the module's service
├── systemd/user/searxng-proxy.service     # forwards to the container, exits when idle
└── searxng/settings.yml                   # merged over SearXNG's defaults
```

## Set up

Requires Podman (the module's `pkg` recipe installs it, with `curl` and `chromium`). The steps are the same on Arch
and Fedora.

1. Add the module, which installs its packages and links its files:
   ```sh
   othala module add searxng
   ```
2. Start the socket now, and at every login:
   ```sh
   othala module enable searxng
   othala module start searxng
   ```
   Both run `systemctl --user daemon-reload` first, which turns the quadlet into `searxng.service`.
3. Check it answers. The first request ever pulls the image (about 270 MB), which can outlast
   `web_search`'s 2 minute timeout on a slow link, so make that request here; later cold starts
   take about a second.
   ```sh
   curl -s 'http://127.0.0.1:8888/search?q=test&format=json' | jq '.results | length'
   ```
   A number above 0 means it works.

## How it starts and stops

```text
searxng.socket          ListenStream=127.0.0.1:8888, always on
searxng-proxy.service   systemd-socket-proxyd --exit-idle-time=15min 127.0.0.1:8889
                        Requires= and After=searxng.service; PartOf=searxng.socket
searxng.service         the container on 127.0.0.1:8889, StopWhenUnneeded=yes
```

A connection to the socket starts the proxy, which pulls in the container. The proxy waits for
SearXNG's `/healthz` before it counts as started, since the container is up a moment before
SearXNG listens. After 15 minutes with no connection the proxy exits, and with nothing needing it
the container stops. `othala module stop searxng` stops the socket, and with it the proxy and the
container.

The quadlet sets `DefaultDependencies=false`. Without it, `searxng.service` waits for
`podman-user-wait-network-online.service`, which can take its full 90 second timeout on a machine
where `network-online.target` never becomes active, and every cold search with it.

## The container

- Image `docker.io/searxng/searxng`, pinned by digest in `searxng.container`; the tag it came from is
  in the comment above it. Updating means a new digest there: nothing pulls a newer image on its
  own.
- Only `settings.yml` is mounted, read-only. The image's entrypoint changes the owner of a mounted
  `/etc/searxng` directory, which would hand the module's directory to a subordinate user ID.
- The secret SearXNG signs with is new at each start, written by `ExecStartPre` to
  `$XDG_RUNTIME_DIR/searxng.env`. It signs only what one local browser keeps, so nothing needs it
  to last, and none is committed.
- The limiter, the image proxy and Valkey are off: one local user.

## Engines

`settings.yml` keeps, under `use_default_settings.engines.keep_only`: duckduckgo, brave, bing,
wikipedia, github, stackoverflow, arch linux wiki, mdn, pypi, crates.io, npm and docker hub. bing,
crates.io and npm are off in SearXNG's defaults, so the file turns them on. startpage and mojeek
are marked inactive upstream because they answer with a proof-of-work captcha.

An engine that blocks a request (duckduckgo often answers with a CAPTCHA) is listed under
`unresponsive_engines`; `web_search` names it, and the other engines' results still come back. To
see which engines are on:

```sh
curl -s http://127.0.0.1:8888/config | jq -r '.engines[] | "\(.enabled) \(.name)"'
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `web_search`: "SearXNG is not running" | The socket is not started | `othala module start searxng` |
| A search hangs, then fails | The first start is pulling the image, or the pull failed | `journalctl --user -u searxng.service`; `podman pull` the image named in `searxng.container` by hand |
| `Unit searxng.service not found` | No `daemon-reload` since the quadlet was linked | `systemctl --user daemon-reload`, or `othala module start searxng`, which runs it |
| Every search answers with no results | All engines blocked the requests | Look at `unresponsive_engines` in the JSON; wait, or keep other engines in `settings.yml` |

Memory: about 170 MB while running, nothing while stopped.
