# Installing Arch

From the ISO to a machine that can run the bootstrap. Everything here is done once per machine,
by hand, from the installer's root shell.

This is the guide for *this* setup, not a general Arch tutorial: it fixes the choices othala
assumes (UEFI with an unencrypted `/boot` ESP, GRUB, btrfs with snapper snapshots or plain ext4,
and a user in `wheel`) and skips the other alternatives. The [Arch installation
guide](https://wiki.archlinux.org/title/Installation_guide) covers the rest.

`archinstall` is deliberately not used. It makes different choices each release, and the point
of writing the steps down is that the next machine comes out the same as this one.

**Every command is spelled out, optional ones included.** Sections marked *optional* are
skippable in full; nothing later depends on them except where the text says so. The disk is
`/dev/nvme0n1` throughout, with `p1` the EFI system partition and `p2` the root — substitute
what `lsblk` shows and check twice, because sections 2 to 4 destroy whatever is there.

## Automated install

`install.sh` detects the Arch live ISO (`/run/archiso`) and launches an interactive two-phase
installer instead of the post-install bootstrap. It executes the same layout and defaults
documented in sections 0 to 14 below.

1. Boot the Arch ISO with Secure Boot disabled.
2. Set the console keymap if your keyboard is not US, and connect to Wi-Fi if you are not on
   wired Ethernet (needed before `curl` can fetch `install.sh`; wired Ethernet connects
   automatically):

```sh
loadkeys fr                        # optional if US; the installer prompts for keymap too
iwctl station wlan0 connect <ssid> # Wi-Fi only; run `iwctl device list` if not wlan0
```

   The installer skips its built-in Wi-Fi picker when already online (the picker only runs if
   launched offline from a local checkout).

3. Run the installer:

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://raw.githubusercontent.com/brewcoua/othala/master/install.sh | sh
```

Pass `--dry-run` (`... | sh -s -- --dry-run`) to review the generated configuration without
modifying any disk.

**Warning:** Phase 1 wipes the target disk in whole-disk mode or formats the selected root
partition (and ESP when requested) in custom mode. Verify the device paths before confirming the
plan summary.

**Phase 1 (on the live ISO)** checks UEFI boot and configures:

- Disks: whole-disk GPT (`1G` FAT32 ESP at `/boot` plus root) or custom partitions for dual-boot.
- Encryption: optional LUKS2 root (`sd-encrypt` and `/etc/crypttab`) with a header backup saved to
  `/root/cryptroot-header.img` and optionally copied to a USB stick.
- Root filesystem: btrfs with the `@`, `@home`, `@snapshots`, `@var_log`, `@var_cache`, and `@swap`
  subvolumes plus snapper initialization, or plain ext4.
- Base system: `linux-lts` (default GRUB entry) and `linux`, CPU microcode, optional swapfile,
  locale, keymap, hostname, user in `wheel`, and GRUB.
- Carry-over: active `iwd` WPA2-PSK and WPA3-SAE credentials (`/var/lib/iwd/*.psk`) exported to
  NetworkManager (`0600` keyfiles), `hostname`/`profile` written to `~/.config/othala/local.toml`,
  and pre-selected modules queued in `/etc/profile.d/99-othala-resume.sh`. If Wi-Fi does not
  reconnect automatically on first boot (for example open or 802.1X networks), Phase 2 launches
  `nmtui` before resuming.

Phase 1 writes the install log to `/var/log/othala-install.log` on the target system, unmounts
cleanly, and prompts to reboot. Remove the installation media before booting.

**Phase 2 (first login on `tty1`)** starts automatically via `/etc/profile.d/99-othala-resume.sh`
when you log in as the new user:

1. Runs `install.sh` (with `OTHALA_NO_PROMPT_NEXT=1`) to install the managed `othala` checkout.
2. Runs `othala bootstrap --yes` (`base`, `helper`, `checkout`, `hardware`), then
   `othala setup --yes` with the pre-selected modules, then `othala bootstrap --yes --only system`
   so system files and systemd units apply after every package is installed.
3. Regenerates `/boot/grub/grub.cfg` with `sudo grub-mkconfig -o /boot/grub/grub.cfg`.
4. Runs `othala doctor` to verify the system, cleans up `/etc/profile.d/99-othala-resume.sh`,
   `/etc/issue.d/99-othala-resume.issue`, and `/var/lib/othala/install-resume.json`, and offers to
   reboot into Plasma.

Sections 0 to 14 below remain the manual reference and match what the installer executes.

## 0. Boot the ISO

Write the current ISO to a stick and boot it with Secure Boot off. The installer drops into a
root shell on tty1.

```sh
loadkeys fr                        # or whatever the keyboard is; the ISO defaults to us
ls /sys/firmware/efi/efivars       # must exist: these steps assume UEFI
timedatectl                        # check the clock; NTP is on by default
```

If the clock is wrong, nothing signed verifies — including the package database:

```sh
timedatectl set-ntp true
```

## 1. Network

Wired needs nothing; the ISO runs `systemd-networkd` and `systemd-resolved`. For wifi, the ISO
ships `iwd`:

```sh
iwctl device list                  # find the interface name; wlan0 below
iwctl station wlan0 scan           # scanning and listing are two commands
iwctl station wlan0 get-networks
iwctl station wlan0 connect <ssid>
```

`get-networks` prints the last scan's results, so running it without `scan` on a cold interface
shows an empty list rather than an error. Then, either way:

```sh
ping -c1 archlinux.org
```

### Mirrors (optional)

The ISO sorts the mirrorlist at boot with `reflector.service`, which is usually enough. To
re-sort it for where you actually are:

```sh
reflector --country France --age 12 --protocol https --sort rate --save /etc/pacman.d/mirrorlist
```

`--age 12` drops mirrors more than twelve hours behind, `--sort rate` downloads from each
candidate to rank them, which takes a minute. Do it before `pacstrap`, because `pacstrap`
copies this file into the new system.

## 2. Partition

One EFI system partition and one root. No swap partition: a swapfile is easier to resize later,
and it can be created after the fact, which a partition cannot.

```sh
lsblk                              # identify the disk
cfdisk /dev/nvme0n1                # gpt label, then:
                                   #   1G   EFI System
                                   #   rest Linux filesystem
```

`cfdisk` writes nothing until you choose **Write** and type `yes`. The 1G FAT32 ESP mounts
directly at `/boot` in section 4, holding the kernels (`linux-lts` and `linux`), initramfs
images, microcode, and GRUB. An ESP cannot be grown without moving everything after it, and 1G
leaves headroom for multiple kernels and fallback images.

## 3. Encryption (optional)

Worth it on a laptop, pointless on a desktop that never leaves the room. Skip this section
entirely to install unencrypted; everything below says which of its steps to skip with it.

LUKS goes on the **root partition only**. The `/boot` ESP stays unencrypted FAT32 so the firmware
and GRUB can read the kernel and initramfs directly without unlocking LUKS.

```sh
cryptsetup luksFormat /dev/nvme0n1p2          # type YES in capitals, then the passphrase twice
cryptsetup open --type luks /dev/nvme0n1p2 cryptroot
```

`luksFormat` defaults to LUKS2 with Argon2id on current cryptsetup, which the `sd-encrypt` hook
in section 10 unlocks directly with no weakening of the defaults. Because `/boot` is unencrypted,
GRUB never prompts for a passphrase: Linux initramfs (`sd-vconsole` + `sd-encrypt`) prompts once
at boot using the keymap from `/etc/vconsole.conf` (for example, AZERTY `fr`). The name
`cryptroot` is arbitrary but must match the `/etc/crypttab` line in section 11, where you can
also add `discard` for SSD TRIM passthrough; pick it once and use it everywhere.

Back the header up **before writing a filesystem**, to a stick or another machine. A LUKS
header is 16 MiB of metadata holding the key slots: corrupt it and the data is gone, passphrase
or not.

```sh
cryptsetup luksHeaderBackup /dev/nvme0n1p2 --header-backup-file /root/cryptroot-header.img
```

Copy that file off the machine and keep it somewhere you would keep a backup key, because it is
one: anyone with the header and the passphrase can open the disk.

## 4. Filesystems

Format the 1G ESP as FAT32 regardless of your root filesystem choice:

```sh
mkfs.fat -F32 /dev/nvme0n1p1
```

Choose one of two root filesystem layouts (with LUKS, substitute `/dev/mapper/cryptroot` for
`/dev/nvme0n1p2` in every root command below):

- **Option A: btrfs + snapper snapshots.** `snapper` takes a pre/post pair around every pacman
  transaction and `grub-btrfs` adds those snapshots to the boot menu, so a broken update is one
  reboot away from rollback ([snapshots](https://github.com/brewcoua/othala/blob/master/docs/cli.md#snapshots)). Enable the `snapper` module during `othala setup`.
- **Option B: ext4 (plain root, no snapshots).** Simpler layout without subvolumes or snapshot
  overhead. Skip the btrfs subvolume steps below, skip `btrfs-progs` and `snapper` in section 5,
  skip the `@snapshots` fstab line in section 7, skip "Snapper, once" in section 12, and leave
  the `snapper` module disabled during `othala setup`.

### Option A: btrfs + snapper snapshots

```sh
mkfs.btrfs -L arch /dev/nvme0n1p2  # with LUKS: mkfs.btrfs -L arch /dev/mapper/cryptroot
```

`mkfs.btrfs` writes metadata twice (`DUP`) on a single device by default, which is what lets
`btrfs scrub` repair a bad metadata block rather than only report it. It costs one to two
gigabytes on a system this size and is not worth turning off.

Subvolumes are created through a plain mount of the filesystem's top level, which is why it is
mounted twice here:

```sh
mount /dev/nvme0n1p2 /mnt          # with LUKS: mount /dev/mapper/cryptroot /mnt
btrfs subvolume create /mnt/@
btrfs subvolume create /mnt/@home
btrfs subvolume create /mnt/@snapshots
btrfs subvolume create /mnt/@var_log
btrfs subvolume create /mnt/@var_cache
btrfs subvolume create /mnt/@swap
umount /mnt
```

| Subvolume | Mount | Snapshotted | Why |
|---|---|---|---|
| `@` | `/` | yes | the system a rollback restores |
| `@home` | `/home` | **no** | a snapshot pins deleted data, and `$HOME` holds the wallpapers and the browser profiles. Protecting data is a backup's job |
| `@snapshots` | `/.snapshots` | never | it holds the snapshots. Rolling `@` back must not roll back the history you are rolling back through |
| `@var_log` | `/var/log` | no | a rollback that rewinds the log deletes the evidence of whatever you were diagnosing |
| `@var_cache` | `/var/cache` | no | the pacman cache is pure churn: gigabytes that change every update and that no rollback wants back |
| `@swap` | `/swap` | no | a swapfile cannot live in a snapshotted subvolume (section 6) |

Those exclusions are what keep the storage numbers in
[`90-maintenance.md`](90-maintenance.md#snapshots) true. A snapshot costs nothing when it is
taken and then grows by whatever the live tree replaces afterwards, so the directories that churn
hardest are exactly the ones to keep out of it.

Then mount the subvolumes and the ESP at `/mnt/boot`:

```sh
mount -o noatime,compress=zstd,subvol=@ /dev/nvme0n1p2 /mnt
mount --mkdir -o noatime,compress=zstd,subvol=@home /dev/nvme0n1p2 /mnt/home
mount --mkdir -o noatime,compress=zstd,subvol=@var_log /dev/nvme0n1p2 /mnt/var/log
mount --mkdir -o noatime,compress=zstd,subvol=@var_cache /dev/nvme0n1p2 /mnt/var/cache
mount --mkdir -o noatime,subvol=@swap /dev/nvme0n1p2 /mnt/swap
mount --mkdir /dev/nvme0n1p1 /mnt/boot
```

With LUKS, every `/dev/nvme0n1p2` above is `/dev/mapper/cryptroot`.

`@snapshots` is deliberately **not** mounted yet. `snapper create-config` in section 12
refuses to run when `/.snapshots` already exists, so it goes up afterwards; section 7 adds its
fstab line by hand for the same reason.

`compress=zstd` is left off `@swap`, because a swapfile must be neither compressed nor
copy-on-write. Elsewhere it is worth having: measured on this package set it takes binaries and
libraries down to 42% of their size, and does nothing at all for kernel modules, which pacman
already ships zstd-compressed.

### Option B: ext4 (plain root)

```sh
mkfs.ext4 -L arch /dev/nvme0n1p2   # with LUKS: mkfs.ext4 -L arch /dev/mapper/cryptroot
mount /dev/nvme0n1p2 /mnt          # with LUKS: mount /dev/mapper/cryptroot /mnt
mount --mkdir /dev/nvme0n1p1 /mnt/boot
```

### Why the ESP mounts at `/boot`

Mount the 1G FAT32 ESP directly at `/mnt/boot` (not `/mnt/efi`) for both layouts. Leaving `/boot`
unencrypted lets GRUB load the kernel and initramfs without unlocking LUKS, so Linux initramfs
(`sd-vconsole` + `sd-encrypt`) handles LUKS unlock in the native keymap (for example, AZERTY
`fr`) with a single passphrase prompt and full default Argon2id, avoiding GRUB's US-QWERTY prompt
and initramfs keyfile hacks. On btrfs + snapper installs, `grub-btrfs` still supports a separate
`/boot` partition.

## 5. pacstrap

The kernel, firmware, an editor, the network stack, and `git` and `base-devel`,
which the installer and the bootstrap would otherwise install on first boot. Everything else arrives with the bootstrap and `othala setup`, so this list stays
short on purpose.

```sh
pacstrap -K /mnt base linux-lts linux linux-firmware \
    grub efibootmgr \
    sudo vim networkmanager \
    git base-devel
```

Both `linux-lts` (the default boot kernel, pinned via `GRUB_TOP_LEVEL` in section 11) and `linux`
are installed. `linux-lts` is cheap insurance against a bad `linux` release independent of
snapshots, and the `base` module's `module.json` declares it too, so the bootstrap will not try
to install it again. `grub` and `efibootmgr` are needed inside this chroot by section 11.

For **btrfs + snapper snapshots** (Option A in section 4), add `btrfs-progs` and `snapper` now
(skip this command on ext4):

```sh
pacstrap /mnt btrfs-progs snapper
```

`btrfs-progs` belongs to the `snapper` module rather than `base`, and `snapper` must generate its
configuration in section 12 **before** `othala setup` installs `snap-pac`, because `snap-pac`'s
pre-transaction hook carries `AbortOnFail` and a broken snapper config takes `pacman` down with
it.

Add the microcode package for the CPU — it is loaded by the boot entry in section 11 and is not
optional on any machine made this decade:

```sh
pacstrap /mnt intel-ucode          # or: pacstrap /mnt amd-ucode
```

Section 14's bootstrap installs the right one anyway — its `hardware` step reads the CPU vendor
and installs `amd-ucode` or `intel-ucode` from `modules/system/hardware/hardware.json` — but it is cheap to do
here, and it means the first boot after this install already loads it.

With LUKS, add `cryptsetup` as well, so the installed system can open its own disk from a
rescue shell:

```sh
pacstrap /mnt cryptsetup
```

## 6. Swapfile (optional)

Skip it on a machine with plenty of RAM and no interest in hibernation; add it later with the
same two commands if you change your mind. Create it before `genfstab`, so that `genfstab`
picks it up.

```sh
# btrfs (on the @swap subvolume):
mkswap --size 4G --file /mnt/swap/swapfile
swapon /mnt/swap/swapfile

# ext4 (plain root):
mkswap --size 4G --file /mnt/swapfile
swapon /mnt/swapfile
```

On btrfs, the swapfile goes on `@swap` (`/mnt/swap/swapfile`), not at `/swapfile` on `@`: the
kernel refuses to activate a swapfile whose extents are shared with a snapshot, and refuses to
snapshot a subvolume holding an active swapfile. On ext4, `/mnt/swapfile` sits directly on root
and needs no special attributes.

`mkswap --size … --file` creates, sizes and formats the file in one command, and on btrfs it also
sets the no-datacow attribute the kernel requires — since util-linux 2.41, so check `mkswap
--version` if the machine is older. Doing it by hand is:

```sh
truncate -s 0 /mnt/swap/swapfile
chattr +C /mnt/swap/swapfile       # must happen while the file is still empty
fallocate -l 4G /mnt/swap/swapfile
chmod 600 /mnt/swap/swapfile
mkswap /mnt/swap/swapfile
```

Hibernation needs more than this — a `resume=` kernel parameter and a `resume` hook in the
initramfs — and is out of scope here. This swapfile is for memory pressure, not for suspending to
disk.

## 7. fstab

```sh
genfstab -U /mnt >> /mnt/etc/fstab
cat /mnt/etc/fstab
```

`-U` writes UUIDs rather than device names, which survive a disk moving to another port. Read
the result before rebooting; a wrong UUID is a rescue-shell boot. With LUKS, the root line
names `/dev/mapper/cryptroot` — that is correct, because the mapper device is what exists by
the time the root filesystem is mounted.

On btrfs, `genfstab` copies each mount's options verbatim, so the `subvol=` and `compress=zstd`
from section 4 are exactly what the installed system gets. Read them back rather than assuming: a
missing `subvol=` mounts the filesystem's top level and nothing boots.

**btrfs + snapper snapshots only** (skip on ext4): add `@snapshots` by hand, because section 4
left it unmounted. Copy the root line, change the mount point to `/.snapshots` and `subvol=@` to
`subvol=@snapshots`:

```
UUID=<root uuid>  /.snapshots  btrfs  rw,noatime,compress=zstd,subvol=@snapshots  0 0
```

With LUKS the first field is `/dev/mapper/cryptroot`, matching whatever `genfstab` wrote on the
root line. The mount point stays empty until section 12 creates it.

## 8. Inside the install

```sh
arch-chroot /mnt
```

Time, locale, keyboard, hostname:

```sh
ln -sf /usr/share/zoneinfo/Europe/Paris /etc/localtime
hwclock --systohc

sed -i 's/^#en_US.UTF-8/en_US.UTF-8/' /etc/locale.gen
locale-gen
echo 'LANG=en_US.UTF-8' > /etc/locale.conf
echo 'KEYMAP=fr' > /etc/vconsole.conf

echo thurisaz > /etc/hostname      # machines are named for runes
```

`/etc/vconsole.conf` makes the keymap survive the reboot (`loadkeys` in section 0 only applied to
the ISO session). With LUKS, `sd-vconsole` loads this keymap in the initramfs before `sd-encrypt`
asks for the passphrase, so the single unlock prompt at boot uses your native layout (for example,
AZERTY `fr`).

Hostnames follow the Elder Futhark scheme — `thurisaz` is the laptop. The name goes into
`~/.config/othala/local.toml` later, so pick it deliberately.

`/etc/hosts`, which some software still wants to resolve the hostname locally:

```
127.0.0.1   localhost
::1         localhost
127.0.1.1   thurisaz
```

## 9. Users

Never bootstrap as root: `install.sh` refuses, and everything othala writes belongs to a user.

```sh
passwd                                  # root
useradd -m -G wheel -s /bin/bash brewen # zsh comes later, from the bootstrap
passwd brewen
EDITOR=vim visudo                       # uncomment %wheel ALL=(ALL:ALL) ALL
```

The login shell stays `bash` here on purpose. `othala setup` runs `chsh` once zsh and its
configuration are both in place, so a failed setup never leaves an account whose shell
cannot start.

## 10. initramfs

**Without LUKS, skip this section**, though btrfs users should read the note on the `btrfs` hook
at the end of it first. The default `HOOKS` already handle a plain btrfs or ext4 root and
`pacstrap` generated the initramfs, so there is nothing to do; the note is there because adding
that hook is the obvious wrong guess and nothing tells you it was unnecessary.

With LUKS, `/etc/mkinitcpio.conf` needs a hook that can open the volume before the root
filesystem is mounted. mkinitcpio ships two, and `mkinitcpio.conf` gives both as comments —
these are those lines verbatim:

```sh
# systemd-based initramfs, which is what to use:
HOOKS=(base systemd autodetect microcode modconf kms keyboard sd-vconsole block sd-encrypt filesystems fsck)

# the older busybox-based equivalent:
HOOKS=(base udev microcode modconf keyboard keymap consolefont block encrypt filesystems fsck)
```

Pick one — the two are not mixable, because `systemd` and `udev` are alternatives to each other
and each encryption hook belongs to one of them. `sd-encrypt` is the better default: it reads
the same kernel command line options systemd uses everywhere else, and it can unlock with a
TPM2 or FIDO2 token later without changing the initramfs again. Note that with `systemd`,
`sd-vconsole` replaces `keymap consolefont`, which is why both lines are quoted in full rather
than as a diff.

Then rebuild every preset:

```sh
mkinitcpio -P
```

`-P` rebuilds for all installed kernels, so `linux` and `linux-lts` are both covered and there is
no separate step after installing another one.

`MODULES=` is deliberately left empty here. The GPU's early-KMS module is section 14's job:
`othala hardware` writes `/etc/mkinitcpio.conf.d/00-othala-hardware.conf` from what it detects —
`MODULES+=(amdgpu)` on these machines — and runs `mkinitcpio -P` itself. A drop-in is read after
`mkinitcpio.conf`, so whatever `HOOKS` line was chosen above survives untouched
([SPECS.md](../SPECS.md) §2.4).

### The `btrfs` hook is not needed

`mkinitcpio.conf` lists a `btrfs` hook, and on a btrfs root it looks mandatory. It is not. The
hook's own help text says it "provides support for multi-device btrfs volumes" and that it "is
only needed for initramfs images which do not use udev" — both `HOOKS` lines above use `systemd`
or `udev`, and this is a single-device volume. Adding it puts an extra copy of `btrfs` in every
initramfs and changes nothing else.

## 11. Boot loader

GRUB, for two reasons that both come from this repository rather than from taste. It is the only
boot loader `grub-btrfs` targets, so it is what turns a snapper snapshot into a menu entry. And it
is the only one that can find Windows on a *different disk*: systemd-boot structurally cannot,
because it looks for `\EFI\Microsoft\Boot\bootmgfw.efi` only on the ESP it was itself loaded
from, plus an XBOOTLDR partition. A second SSD's ESP is invisible to it.

```sh
grub-install --target=x86_64-efi --efi-directory=/boot --bootloader-id=GRUB
echo 'GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"' >> /etc/default/grub
grub-mkconfig -o /boot/grub/grub.cfg
```

`--efi-directory=/boot` is where section 4 mounted the 1G FAT32 ESP; `/boot/grub` on that same
partition holds the generated configuration and modules. Setting
`GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"` puts `linux-lts` first in the menu (`GRUB_DEFAULT=0`)
so it boots by default while `linux` stays available under Advanced options. `grub-mkconfig`
reads **only** `/etc/default/grub` (Arch has no `/etc/default/grub.d/` drop-in directory), and
othala tracks that file with `GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"` already set, so section
14 replaces whatever is here with the repository's copy and regenerates. Anything set by hand
here is scaffolding for this first boot: the repository's copy ends by sourcing
`/etc/default/grub.hardware` (written by `othala hardware`) and `/etc/default/grub.local` (yours,
never written by othala), which is where any machine-specific parameter belongs.

A new kernel does not appear in the menu on its own: `grub.cfg` is generated, and pacman only
writes `/boot/vmlinuz-linux`. othala tracks
`/etc/pacman.d/hooks/95-grub-mkconfig.hook` for that, which re-runs `grub-mkconfig` after any
transaction that touches a kernel — installed by section 14, so until then a kernel update needs
`grub-mkconfig -o /boot/grub/grub.cfg` by hand.

systemd-boot's `editor no` has no GRUB equivalent, and the point it was making still stands:
without it, anyone at the keyboard can append `init=/bin/sh` and get a root shell, which would
make section 3 decorative. GRUB's answers are `GRUB_DISABLE_RECOVERY=true`, already in the tracked
file so there is no pre-filled single-user entry, and on a physically exposed machine a GRUB
password — `grub-mkpasswd-pbkdf2`, then `password_pbkdf2` in a script under `/etc/grub.d/`. The
password is not tracked, because a password in a repository is not a password.

### With LUKS

Because `/boot` is an unencrypted FAT32 ESP, GRUB reads the kernel and initramfs without
unlocking LUKS. Do **not** set `GRUB_ENABLE_CRYPTODISK=y` and do **not** embed a keyfile in the
initramfs (a keyfile on an unencrypted `/boot` would sit in plaintext on the ESP). At boot, GRUB
loads `linux-lts` and its initramfs, `sd-vconsole` loads `/etc/vconsole.conf`, and `sd-encrypt`
prompts once for your passphrase in your native keymap with full default Argon2id.

Name the LUKS volume in `/etc/crypttab`, **not** on the kernel command line:

```
# <name>   <device>            <password>  <options>
cryptroot  UUID=<luks uuid>    none        x-initrd.attach
```

```sh
blkid -s UUID -o value /dev/nvme0n1p2   # the LUKS superblock UUID, not the filesystem's
```

`x-initrd.attach` makes the `sd-encrypt` hook read this line inside the initramfs;
`/etc/crypttab.initramfs` is deprecated and does not need to exist. On an SSD where you enable
`fstrim.timer` (section 12), set the options field to `x-initrd.attach,discard` so TRIM passes
through LUKS; leave `discard` off if you prefer not to reveal which disk blocks are free. Keeping
the UUID in `/etc/crypttab` also keeps `system/etc/default/grub` free of machine-specific UUIDs
so it stays trackable in the repository. The older `encrypt` hook has no crypttab path and wants
`cryptdevice=UUID=<luks uuid>:cryptroot` in `GRUB_CMDLINE_LINUX` (which would belong in
`/etc/default/grub.local`, appended rather than assigned, because `othala system` replaces
`/etc/default/grub`), which is the second reason section 10 prefers `sd-encrypt`.

On btrfs + snapper installs, keep `GRUB_BTRFS_ENABLE_CRYPTODISK="false"` in
`/etc/default/grub-btrfs/config` (othala's tracked copy already sets it): `/boot` is unencrypted
and `sd-encrypt` unlocks root from `/etc/crypttab`, never from a `cryptdevice=` kernel parameter.

### Dual-boot (optional)

For Windows, on this disk or another one. `os-prober` is off by default (`grub-mkconfig`
hardcodes `GRUB_DISABLE_OS_PROBER="true"` and `30_os-prober` exits unless it is `false`), and
othala's tracked `/etc/default/grub` sets it to `false`, so after section 14 this is two commands:

```sh
pacman -S os-prober
os-prober                          # confirm it finds the other install first
grub-mkconfig -o /boot/grub/grub.cfg
```

`os-prober` is in the `base` module's `module.json`, so the bootstrap installs it anyway; the
`pacman -S` above is only for doing this before section 14. Doing it before section 14 also means
setting `GRUB_DISABLE_OS_PROBER=false` in `/etc/default/grub` by hand.

Two things actually break this, and neither is GRUB:

- **Windows Fast Startup.** It hibernates rather than shuts down, which leaves the NTFS partition
  in a dirty state. `os-prober` mounts it read-only to identify it and still works, but booting
  in and out of a hibernated Windows corrupts a shared ESP and can rewrite the firmware boot
  order. Turn Fast Startup off in Windows.
- **`os-prober` has to run as root with the other disk visible**, which in the installer means
  inside the chroot with the disk attached. It finds nothing in a VM that has no second disk
  passed through.

## 12. Services

```sh
systemctl enable NetworkManager
systemctl enable fstrim.timer      # optional, SSDs only
```

`fstrim.timer` runs a weekly discard. Prefer it to the `discard` mount option, which trims on
every delete and costs latency for the same result. It matters more on btrfs than on ext4, because
copy-on-write frees blocks constantly.

### Snapper, once

**btrfs + snapper snapshots only** (skip this subsection on ext4).

snapper's configuration for `/` has to be generated before it can be tracked, and the order here
is the step everyone gets wrong:

```sh
snapper --no-dbus -c root create-config /
btrfs subvolume delete /.snapshots
mkdir /.snapshots
mount /.snapshots
```

`--no-dbus` is what makes this work inside the chroot: snapper normally hands the request to
`snapperd` over D-Bus, and the chroot has no D-Bus to hand it to, so without the flag the command
fails before creating anything. It is a global option, so it comes before `-c`. On the booted
system in section 14 onwards, plain `snapper` is right again.

`create-config` creates `/.snapshots` as a nested subvolume *inside `@`*, which is not what
section 4 built. A nested subvolume is not captured by a snapshot of `@`, but it would still be
destroyed by a rollback that replaces `@` — so the snapshot history would go down with the system
it exists to rescue. Deleting it and mounting the real `@snapshots` over the empty directory in
its place is what fixes that, and the fstab line added in section 7 is why the last command needs
no options.

`create-config` also writes `/etc/snapper/configs/root` and adds `root` to
`/etc/conf.d/snapper`. Both of those are tracked, so `othala system` in section 14 replaces them
with the repository's copies — backing up what was there first — and that is what installs the
retention policy. Do not tune them here; the numbers live in the repository, and
[`90-maintenance.md`](90-maintenance.md#snapshots) explains them.

`grub-btrfsd.service`, `snapper-timeline.timer` and `snapper-cleanup.timer` are **not** enabled
here, for the same reason as the greeter below: `othala system` enables them when the `snapper`
module is enabled, from the same list that installs their configuration
([SPECS.md](../SPECS.md) §2.4). Enabling them by hand now would work and then drift.

The greeter is **not** enabled here. `othala bootstrap` installs and enables `greetd` in section
14, from a configuration tracked in the repository — see
[`01-bootstrap.md`](01-bootstrap.md#the-greeter). Until then this machine boots to a TTY, which
is exactly what section 13 needs.

## 13. Reboot

```sh
exit                               # leave the chroot
swapoff /mnt/swap/swapfile         # or /mnt/swapfile on ext4; only if section 6 was done
umount -R /mnt
cryptsetup close cryptroot         # only if section 3 was done
reboot
```

Remove the stick. GRUB's menu comes up first with `linux-lts` selected by default. With LUKS,
`systemd-cryptsetup` prompts once for the passphrase after the kernel starts, using the keymap
from `/etc/vconsole.conf`. Log in as the user created in section 9 on tty1, and bring the network
up with `nmtui` if it did not come up on its own.

## 14. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://raw.githubusercontent.com/brewcoua/othala/master/install.sh | sh
```

That is the last manual step. It installs the `othala` binary to `~/.local/bin` and
offers to run `othala bootstrap`, which builds the AUR helper, clones the config repository to `~/.local/share/othala/config`,
installs this machine's hardware support and the root-owned files, and ends by naming `othala setup`. `othala setup` then asks which
modules the machine uses and installs them, with the Plasma Global Themes and their wallpapers. Both are
documented step by step in [`01-bootstrap.md`](01-bootstrap.md).

Bootstrap runs `othala system`, which installs the tracked `/etc/default/grub`, the
`grub-mkconfig` pacman hook, greetd, firewalld, and i2c-dev configs, and enables `greetd.service`
along with the network, Bluetooth, power-profile, time-sync, firewall, and smartcard units. When
the `snapper` module is enabled, `othala system` also installs `/etc/default/grub-btrfs/config`,
`/etc/snapper/configs/root`, `/etc/conf.d/snapper`, and `/etc/snap-pac.ini`, and enables
`grub-btrfsd.service`, `snapper-timeline.timer`, and `snapper-cleanup.timer`. Regenerate the menu
once afterwards, because the tracked `/etc/default/grub` is not the one `grub-mkconfig` read in
section 11:

```sh
sudo grub-mkconfig -o /boot/grub/grub.cfg
```

From then on the pacman hook does it. Bootstrap also enables `greetd`, so **the next reboot lands
on the greeter** rather than this TTY, and logging in there starts Plasma. That reboot is the
point at which the machine stops being an Arch install and starts being one of these machines.

```sh
othala doctor                      # confirm the result before rebooting
```
