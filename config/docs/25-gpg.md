# GnuPG and YubiKey

The `gpg` module configures GnuPG and smartcard tooling following
[drduh/YubiKey-Guide](https://github.com/drduh/YubiKey-Guide): OpenPGP signing and encryption,
SSH authentication through `gpg-agent`, shared smartcard access through `pcscd`, desktop touch
notifications, and FIDO2/U2F tools. No key material or key IDs are committed; the config stays
key-ID-agnostic so annual key rotation does not require editing tracked GPG files.

```
modules/tools/gpg/home/
├── .gnupg/
│   ├── gpg.conf                                # drduh cipher/digest defaults, 0xlong, use-agent
│   ├── gpg-agent.conf                          # enable-ssh-support, 60s/120s cache TTLs
│   └── scdaemon.conf                           # disable-ccid (share reader via pcscd)
└── .config/
    ├── environment.d/20-gpg.conf               # SSH_AUTH_SOCK for Plasma and systemd user units
    └── yubikey-touch-detector/service.conf     # desktop notifications on touch requests
```

`othala link` creates `~/.gnupg` with mode `0700` when missing so GnuPG does not warn on a fresh
machine.

## Set up

1. Enable the module. This installs `gnupg`, `pinentry`, `pass`, `pcsclite`, `ccid`,
   `yubikey-manager`, `yubikey-touch-detector`, `libfido2` and `pam-u2f`, links the files above,
   and enables `yubikey-touch-detector.service`:
   ```sh
   othala module add gpg
   ```
2. Enable the PC/SC smartcard socket (system unit):
   ```sh
   othala system              # enables pcscd.socket alongside the other system units
   sudo systemctl start pcscd.socket
   ```
3. Reload the agent and verify the card is visible:
   ```sh
   gpgconf --kill gpg-agent
   gpg --card-status
   ```
4. Log out and back in once so systemd picks up `~/.config/environment.d/20-gpg.conf` for Plasma
   and user services (interactive zsh already sets `SSH_AUTH_SOCK` in `20-gpg.zsh`).

## New machine: importing the public key

The YubiKey holds the private subkeys, not the public key block. On a fresh machine, fetch the
public key (from your backup, keyserver, or URL stored on the card) and mark it ultimately trusted:

```sh
gpg --card-edit        # then: fetch -> quit   (if the card's URL field is set)
# or: gpg --import public.asc

gpg --edit-key <KEYID> # trust -> 5 (ultimate) -> y -> quit
gpg --card-status      # creates the private key stubs pointing at this card
ssh-add -L             # confirms the Authentication subkey is exposed to SSH
```

## Swapping between primary and backup YubiKeys

GnuPG caches the card serial number in its private key stubs under `~/.gnupg/private-keys-v1.d/`.
When switching to a backup YubiKey carrying the same subkeys, refresh the stubs against the inserted
card:

```sh
gpg-connect-agent "scd serialno" "learn --force" /bye
```

## Annual key rotation checklist

`gpg.conf`, `gpg-agent.conf` and `scdaemon.conf` contain no key IDs. When rotating keys:

1. Import the new public key and set ultimate trust on it (`gpg --edit-key`).
2. Refresh card stubs (`gpg-connect-agent "scd serialno" "learn --force" /bye`).
3. Update `signingkey` in [`modules/tools/git/home/.config/git/config`](../modules/tools/git/home/.config/git/config).
4. Export the new SSH public key (`ssh-add -L`) and update Git forges and remote
   `authorized_keys`.
5. If using `pass`, re-encrypt the store for the new key (`pass init <NEW_KEYID>`).

## Pinentry

`gpg-agent.conf` leaves `pinentry-program` unset so GnuPG calls Arch's `/usr/bin/pinentry` wrapper.
Under Plasma Wayland (`XDG_CURRENT_DESKTOP=KDE`) the wrapper selects `pinentry-qt`; over SSH or on
a bare TTY it falls back to `pinentry-curses` or `pinentry-tty`.

## Touch notifications

`yubikey-touch-detector.service` runs continuously in the user session (rather than via
`yubikey-touch-detector.socket`, which only starts when a status bar connects to its Unix socket)
with `YUBIKEY_TOUCH_DETECTOR_NOTIFY=true`, sending a Plasma desktop notification whenever GPG, SSH,
or U2F waits for a touch.

## Opt-in PAM U2F enrollment

`libfido2` and `pam-u2f` are installed, but othala does not edit `/etc/pam.d/*` automatically so a
machine without enrolled keys cannot lock itself out. To enroll primary and backup keys:

```sh
mkdir -p ~/.config/Yubico
pamu2fcfg > ~/.config/Yubico/u2f_keys          # touch primary key
pamu2fcfg -n >> ~/.config/Yubico/u2f_keys      # touch backup key
```

Then add `auth sufficient pam_u2f.so cue` to the desired PAM stack (for example `/etc/pam.d/sudo`)
and test in a second root shell before closing the first.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `gpg --card-status` reports reader busy or `LIBUSB_ERROR_BUSY` | `scdaemon` and `pcscd` fighting over CCID, or stale daemon state | Verify `disable-ccid` in `~/.gnupg/scdaemon.conf`, then `gpgconf --kill scdaemon && sudo systemctl restart pcscd.socket` |
| `gpg: decryption failed: No secret key` after swapping YubiKeys | Cached stubs still point at the other card's serial number | `gpg-connect-agent "scd serialno" "learn --force" /bye` |
| `ssh-add -L` shows no identities or wrong agent | `SSH_AUTH_SOCK` does not point at `gpg-agent`, or card not read yet | Check `echo $SSH_AUTH_SOCK`, run `gpg-connect-agent updatestartuptty /bye` and `gpg --card-status` |
| No desktop notification when YubiKey blinks | Service stopped or started before `SSH_AUTH_SOCK` was in user env | `systemctl --user restart yubikey-touch-detector.service` |
