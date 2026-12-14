# TU Delft and research

Two optional modules separate university connectivity (`tud`) from general academic tooling
(`research`). Neither stores credentials or account state in the repository: eduroam, eduVPN,
Mattermost, and Zotero each keep their logins on the machine.

## `tud`

```sh
othala module add tud
```

Installs:
- **`mattermost-desktop`** (`extra`) — desktop chat client. Mattermost rewrites
  `~/.config/Mattermost/config.json` at runtime, so servers (for example
  `https://mattermost.ewi.tudelft.nl`) are added in the app rather than tracked.
- **`python-eduvpn-client`** (AUR) and **`wireguard-tools`** (`extra`) — eduVPN over WireGuard or
  OpenVPN through NetworkManager (`libnm`, `networkmanager-openvpn`). Before building from the AUR,
  othala fetches `https://app.eduvpn.org/linux/v4/deb/app+linux@eduvpn.org.asc`, verifies its
  fingerprint (`227FF3F8F829D9A9314D9EBA02BB8048BBFF222C`) in a temporary keyring, and imports it.
- **`app.eduroam.geteduroam`** (Flathub, `--user` Flatpak, with `flatpak` from `extra`) — official
  geteduroam client with host NetworkManager D-Bus access (`org.freedesktop.NetworkManager`).

### Conditional Git identity

`modules/tools/tud/for/git/home/.config/git/config.tud` sets the TU Delft commit email for
repositories under `~/cwd/tud/` (included by `modules/tools/git/home/.config/git/config`). It is
linked only when **both** `tud` and `git` are enabled, and unlinked automatically if either module
is removed.

### First-time setup

1. **eduroam:** Launch **geteduroam** (`flatpak run app.eduroam.geteduroam`), select **Technische
   Universiteit Delft**, and sign in with `<NetID>@tudelft.nl` and your NetID password. geteduroam
   installs the CA certificate and NetworkManager profile directly.
   - Fallback if geteduroam is unavailable: download the TU Delft Linux installer from
     `https://cat.eduroam.org/`, or configure WPA2/3-Enterprise manually in Plasma's network applet
     (PEAP/MSCHAPv2 or TTLS/PAP, identity `<NetID>@tudelft.nl`).
2. **eduVPN:** Launch `eduvpn-gui` (or `eduvpn-cli`), choose **TU Delft**, and complete OAuth
   sign-in in the browser.
3. **Mattermost:** Open Mattermost Desktop and add your faculty or group server URL.
4. **DelftBlue / GitLab (`gitlab.tudelft.nl`):** SSH authentication uses the YubiKey key exposed by
   `gpg-agent` ([25-gpg.md](25-gpg.md)); connect to DelftBlue with
   `ssh <NetID>@login.delftblue.tudelft.nl`.

### Maintenance notes

- **Arch Python minor upgrades:** Because `python-eduvpn-client` and `python-eduvpn_common` are AUR
  Python packages, rebuild them if `eduvpn-gui` hits `ModuleNotFoundError` after a Python upgrade:
  ```sh
  paru -S --rebuild python-eduvpn-client python-eduvpn_common
  ```
- **Flatpak updates:** `othala update` runs `flatpak update --user --noninteractive` for declared
  Flatpak apps during its recipe-updates step.

## `research`

```sh
othala module add research
```

Installs from `extra`:
- **`zotero`** — reference manager. Pairs with Zotero Connector ([23-browser.md](23-browser.md))
  and the `zotero-cli` skill. If an existing machine has the deprecated AUR `zotero-bin` package,
  pacman prompts to replace it with `extra/zotero`; your `~/.zotero` library is untouched.
- **`okular`** — KDE PDF reader and annotator.
- **TeX Live** (`texlive-basic`, `texlive-binextra`, `texlive-fontsrecommended`, `texlive-latex`,
  `texlive-latexextra`, `texlive-latexrecommended`) — LaTeX toolchain.
