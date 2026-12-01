# Browser

The browser is [LibreWolf](https://librewolf.net/) — a Firefox fork with telemetry removed,
strict privacy defaults and no Mozilla services wired in. It comes from the Arch `extra`
repository as a standard package, so it updates with the system and needs no AUR entry.

It is the one application in othala whose configuration cannot be arranged the usual way, and the
reason is worth stating up front because every decision below follows from it.

## Why the profile cannot be linked

A Firefox-family profile directory is named `<random>.<profile>` — for example
`k3f9ab2q.default-release`. The random part is generated on first launch, so **no path inside a
profile is known at the time the repository is written.** A module's `home/` targets fixed paths; there is no
fixed path to target.

Worse, a profile is not a config directory. It is a working directory: `places.sqlite`,
`cookies.sqlite`, session store, caches, and the extension state that holds logged-in sessions.
Tracking any of it would put browsing history and credentials in git. **Profile data is never
tracked**, and no credential or account setting is written to any tracked file.

So the browser gets two files, both at fixed paths in `~/.librewolf/`, which is *not* inside a
profile:

```
modules/tools/librewolf/home/.librewolf/
├── librewolf.overrides.cfg   # preferences, read at startup
└── chrome.css                # optional browser chrome style
```

## Browser chrome

LibreWolf uses its own appearance by default. To use the optional Othala chrome stylesheet,
find the profile's root directory in `about:profiles` and edit its `chrome/userChrome.css`.
Add the following as its first rule. Replace `/home/USER` with your home directory's absolute
path.

```css
@import url("file:///home/USER/.librewolf/chrome.css");
```

Restart LibreWolf to load the stylesheet. The module enables
`toolkit.legacyUserProfileCustomizations.stylesheets` so LibreWolf reads it. Existing profile
stylesheets keep their imports, variables, and edits. The shared stylesheet uses system colours
and shape defaults when the profile supplies no `--othala-*` properties.

## Preferences

`librewolf.overrides.cfg` is read by LibreWolf's own `librewolf.cfg` at startup. Everything uses
`defaultPref`, not `lockPref`: the value is set but not locked, so it stays changeable from
`about:preferences`. Locking would mean the repository quietly overriding a decision made in the UI.

| Preference | Value | Why |
|---|---|---|
| `toolkit.legacyUserProfileCustomizations.stylesheets` | `true` | without it `userChrome.css` is never read |
| `widget.use-xdg-desktop-portal.file-picker` | `1` | file dialogs come from the desktop portal |
| `widget.use-xdg-desktop-portal.mime-handler` | `1` | a clicked link opens in the application XDG says owns it, matching the rest of the desktop |
| `media.ffmpeg.vaapi.enabled` | `true` | hardware video decoding under Wayland; without it a 1080p video is a CPU load |
| `gfx.webrender.all` | `true` | GPU compositing, same reason |
| `browser.newtabpage.activity-stream.showSponsored`, `…showSponsoredTopSites`, `…feeds.topsites`, `…feeds.section.topstories` | `false` | a new tab is a blank page, not a feed |
| `browser.urlbar.suggest.quicksuggest.sponsored`, `…nonsponsored`, `…suggest.engines` | `false` | the address bar searches local history and bookmarks; it does not phone out and it does not advertise |
| `browser.urlbar.trimURLs` | `false` | show the real URL, scheme included — hiding `https://` hides the useful case where it is missing |
| `browser.toolbars.bookmarks.visibility` | `never` | bookmarks are reached from the address bar; the toolbar is vertical space spent on nothing |
| `browser.aboutConfig.showWarning` | `false` | the "here be dragons" page, dismissed once per profile forever |
| `full-screen-api.warning.timeout` | `0` | removes the fullscreen notification overlay, which lingers over video |

What is deliberately **not** here: anything that touches `privacy.resistFingerprinting`, the
cookie policy, HTTPS-only mode or the WebRTC leak settings. LibreWolf already sets those the way
this repository would, and duplicating them means two places to look when a site breaks, with the
duplicate silently going stale after a LibreWolf release changes a default.

## Editing the chrome

Firefox's chrome is a XUL document, and the useful selectors are not guessable. Use the **Browser
Toolbox**: set `devtools.chrome.enabled` and `devtools.debugger.remote-enabled` to true in
`about:config`, then `Ctrl+Alt+Shift+I`. It inspects the browser window itself, so you can find
the id of the thing you want to restyle instead of searching forums.

Write profile-specific rules after the `@import` in `userChrome.css`. For example, set
`--othala-primary` in `:root` to recolour borders and links that use the accent. The shared
stylesheet uses `!important` because it overrides Firefox's built-in chrome styles. Restart
LibreWolf after editing.

## Extensions

Extensions are **not** provisioned by othala. They live in the profile, they carry logged-in
state, and installing them from a manifest would mean either tracking profile data or running a
browser headlessly at bootstrap to accept each one. Both are worse than a checklist.

This is the working set, captured from the profile being migrated. Install them from
[addons.mozilla.org](https://addons.mozilla.org/) after the first launch:

| Extension | What it is for |
|---|---|
| uBlock Origin | content blocking. The one non-negotiable entry |
| SponsorBlock | skips sponsor segments in YouTube videos |
| Return YouTube Dislike | restores the dislike count |
| h264ify | forces H.264 so video decoding stays on the GPU (see `media.ffmpeg.vaapi.enabled`) |
| ClearURLs | strips tracking parameters from links |
| Decentraleyes | serves common CDN libraries locally |
| Proton Pass | password manager; the vault is Proton's, nothing local is tracked |
| Startpage | private search, and the source of the default engine below |
| Web Archives | theme a page up in the Wayback Machine and friends from the context menu |
| DownThemAll! | bulk downloads |
| Violentmonkey | user scripts |
| Zotero Connector | saves references into Zotero |
| Augmented Steam | Steam store pages, with the information the store omits |
| React Developer Tools | web development |

Installed but **disabled**, kept for occasional use rather than as part of the baseline:
Firefox Multi-Account Containers, NoScript, CanvasBlocker, Chameleon, Firefox Relay,
AB Download Manager integration, Redux DevTools. On LibreWolf several of these overlap with
built-in behaviour — LibreWolf enables fingerprinting resistance and first-party isolation by
default — so they are off deliberately, not by accident.

Use LibreWolf's built-in appearance or a theme extension if the profile uses its stock chrome.

## Search engines

Search engines live in `search.json.mozlz4` inside the profile — a compressed binary blob,
rewritten by the browser, and not something to track or generate. There is no supported
declarative form for them.

One manual step after the first launch, in `Settings → Search`:

1. Add Startpage as the default engine (the extension offers to do this on install).
2. Keep the keyword shortcuts you use: `@w` Wikipedia, `@aw` the Arch Wiki, `@gh` GitHub.
3. Remove the engines you will never use, so the address bar's one-off buttons stay short.

Recorded here as a checklist rather than automated, because the profile is exactly the kind of
mutable state othala deliberately does not own.

## What is deliberately left alone

- **Profile data** — history, cookies, sessions, caches. Never tracked, for the reasons at the top.
- **Sync** — no Mozilla account, no LibreWolf sync. Bookmarks are not the problem this repository
  solves.
- **Other browsers** — the old Fedora setup carried bespoke upgrade scripts and systemd timers for
  portable Helium and Zen builds. On Arch the AUR packages both, so those scripts are dropped
  ([99-migration.md](99-migration.md)).
