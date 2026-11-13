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
└── searxng/
    ├── settings.yml                       # merged over SearXNG's defaults: engines, favicons
    └── favicons.toml                      # the favicon resolvers and their cache
```

## Set up

Requires Podman (the module's `pkg` recipe installs it, with `curl` and `chromium`). The steps are the same on Arch
and Fedora.

1. Add the module. It installs the packages, links the files, then runs `systemctl --user
   daemon-reload`, which turns the quadlet into `searxng.service`, and enables and starts the
   socket, now and at every login:
   ```sh
   othala module add searxng
   ```
   `systemctl --user is-active searxng.socket` prints `active`. If the socket failed to start,
   `module add` warns and keeps the module; `othala module start searxng` retries.
2. Check it answers. The first request ever pulls the image (about 270 MB), which can outlast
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
- `settings.yml` and `favicons.toml` are mounted read-only, each file on its own. The image's
  entrypoint changes the owner of a mounted `/etc/searxng` directory, which would hand the module's
  directory to a subordinate user ID.
- The Podman volume `searxng-cache` holds `/var/cache/searxng`, where the favicon cache lives, so
  icons outlive the container, which is removed at each stop. `podman volume rm searxng-cache`
  empties it, with the container stopped.
- The secret SearXNG signs with is new at each start, written by `ExecStartPre` to
  `$XDG_RUNTIME_DIR/searxng.env`. It signs only what one local browser keeps, so nothing needs it
  to last, and none is committed.
- The limiter, the image proxy and Valkey are off: one local user.

## Engines

`settings.yml` keeps the engines below, under `use_default_settings.engines.keep_only`; SearXNG's
others do not exist here. The `engines` list after it turns some on or off against SearXNG's
default. An engine that is off still runs when asked for by name: `web_search`'s `engines`
parameter, `&engines=` in a request, or its `!shortcut` in the query (`!gl tokio` searches
gitlab).

| Category | On | Off, on demand |
|---|---|---|
| `general` | bing, brave, duckduckgo, wikipedia, wikidata, currency | google, qwant, yahoo, yandex, mwmbl, wiby |
| `it` | github, stackoverflow, superuser, askubuntu, hackernews, mdn, mankier, gentoo, crates.io, npm, pkg.go.dev, docker hub | gitlab, codeberg, sourcehut, discuss.python, microsoft learn, nixos wiki, lib.rs, packagist, pub.dev, hex, hoogle, huggingface, alpine linux packages, voidlinux, fdroid, free software directory, national vulnerability database |
| `science` | arxiv, semantic scholar, openalex, europepmc | crossref, google scholar |
| `news` | bing news, duckduckgo news, wikinews | google news, qwant news |

wiktionary is on too, in the `dictionaries` category, which `web_search` does not offer. google,
qwant and their news and scholar engines are off because they answer "access denied" from many
addresses; from yours they may work.

Left out, because with the pinned image they return nothing whatever the query (tested November
2026):

- startpage and mojeek: inactive upstream, they answer with a proof-of-work captcha.
- arch linux wiki and lobste.rs sit behind Anubis, pypi behind a JavaScript challenge.
- pubmed times out: NCBI stalls the TLS handshake SearXNG makes. reuters, metacpan and
  wolframalpha answer HTTP errors, searchmysite access denied.
- rubygems, anaconda, ollama and bitbucket return no results.

A new image can fix or break any engine. To check one, ask it alone:

```sh
curl -s 'http://127.0.0.1:8888/search?q=tokio&format=json&engines=gitlab' | jq '.results | length, .unresponsive_engines'
```

An engine that blocks a request (duckduckgo often answers with a CAPTCHA) is listed under
`unresponsive_engines`; `web_search` names it, and the other engines' results still come back.
SearXNG ignores `engines` when `categories` is also set, so `web_search` sends one or the other. To
see which engines are on:

```sh
curl -s http://127.0.0.1:8888/config | jq -r '.engines[] | "\(.enabled) \(.name)"'
```

## Favicons

The browser UI at `http://127.0.0.1:8888` shows each result's site icon, fetched through
SearXNG's `/favicon_proxy` from duckduckgo (`search.favicon_resolver` in `settings.yml`).
`favicons.toml` lists the resolvers the preferences page offers: duckduckgo, allesedv, google and
yandex. The JSON that `web_search` reads carries no icons.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `web_search`: "SearXNG is not running" | The module is not added, or the socket is stopped | `othala module add searxng`, or `othala module start searxng` |
| A search hangs, then fails | The first start is pulling the image, or the pull failed | `journalctl --user -u searxng.service`; `podman pull` the image named in `searxng.container` by hand |
| `Unit searxng.service not found` | No `daemon-reload` since the quadlet was linked | `systemctl --user daemon-reload`, or `othala module start searxng`, which runs it |
| Every search answers with no results | All engines blocked the requests | Look at `unresponsive_engines` in the JSON; wait, or turn other engines on in `settings.yml` |
| `web_search` says some results were left out | An engine returned links with no host (brave did, `http:///go/v1/...`, in October 2026) | None needed; turn that engine off in `settings.yml` if it persists |

Memory: about 170 MB while running, nothing while stopped.
