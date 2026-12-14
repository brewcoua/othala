# Installing Arch

From the ISO to a machine that can run the bootstrap. Everything here is done once per machine,
by hand, from the installer's root shell.

This is the guide for *this* setup, not a general Arch tutorial: it fixes the choices othala
assumes — UEFI, GRUB, btrfs with snapper snapshots, a user in `wheel` — and skips the
alternatives. The [Arch installation
guide](https://wiki.archlinux.org/title/Installation_guide) covers the rest.

`archinstall` is deliberately not used. It makes different choices each release, and the point
of writing the steps down is that the next machine comes out the same as this one.

**Every command is spelled out, optional ones included.** Sections marked *optional* are
skippable in full; nothing later depends on them except where the text says so. The disk is
`/dev/nvme0n1` throughout, with `p1` the EFI system partition and `p2` the root — substitute
what `lsblk` shows and check twice, because sections 2 to 4 destroy whatever is there.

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

`cfdisk` writes nothing until you choose **Write** and type `yes`. 1G is more than this ESP
needs — the kernels and initramfs images live on btrfs, not here, so all it holds is GRUB's own
image and modules — but an ESP cannot be grown without moving everything after it, and a
gigabyte costs nothing on any disk this decade.

## 3. Encryption (optional)

Worth it on a laptop, pointless on a desktop that never leaves the room. Skip this section
entirely to install unencrypted; everything below says which of its steps to skip with it.

LUKS goes on the **root partition only**. The ESP cannot be encrypted — the firmware has to
read it — and nothing secret belongs there.

```sh
cryptsetup luksFormat /dev/nvme0n1p2          # type YES in capitals, then the passphrase twice
cryptsetup open --type luks /dev/nvme0n1p2 cryptroot
```

`luksFormat` defaults to LUKS2 on current cryptsetup, which is what the `sd-encrypt` hook in
section 10 expects. GRUB has read LUKS2 with Argon2 key derivation since 2.14, which is what
Arch ships, so the defaults need no weakening. The name `cryptroot` is arbitrary but must match
the `/etc/crypttab` line in section 11 — pick it once and use it everywhere.

Read the LUKS part of section 11 before going further, because this layout puts `/boot` *inside*
the encrypted volume and that costs a second passphrase prompt at every boot unless you set up a
keyfile. It is a decision, not a surprise to discover later.

Back the header up **before writing a filesystem**, to a stick or another machine. A LUKS
header is 16 MiB of metadata holding the key slots: corrupt it and the data is gone, passphrase
or not.

```sh
cryptsetup luksHeaderBackup /dev/nvme0n1p2 --header-backup-file /root/cryptroot-header.img
```

Copy that file off the machine and keep it somewhere you would keep a backup key, because it is
one: anyone with the header and the passphrase can open the disk.

## 4. Filesystems

btrfs on the root, because snapshots are the whole reason for it: `snapper` takes a pre/post pair
around every pacman transaction and `grub-btrfs` puts those snapshots in the boot menu, so a
broken update is one reboot away from being undone ([snapshots](https://github.com/brewcoua/othala/blob/master/docs/cli.md#snapshots)). With LUKS the
filesystem goes on the mapper device rather than the partition; that is the only difference.

```sh
mkfs.fat -F32 /dev/nvme0n1p1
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
| `@swap` | `/swap` | no | a swapfile cannot live in a snapshotted subvolume — section 6 |

Those exclusions are what keep the storage numbers in
[`90-maintenance.md`](90-maintenance.md#snapshots) true. A snapshot costs nothing when it is
taken and then grows by whatever the live tree replaces afterwards, so the directories that churn
hardest are exactly the ones to keep out of it.

Then mount the layout the installed system will use:

```sh
mount -o noatime,compress=zstd,subvol=@ /dev/nvme0n1p2 /mnt
mount --mkdir -o noatime,compress=zstd,subvol=@home /dev/nvme0n1p2 /mnt/home
mount --mkdir -o noatime,compress=zstd,subvol=@var_log /dev/nvme0n1p2 /mnt/var/log
mount --mkdir -o noatime,compress=zstd,subvol=@var_cache /dev/nvme0n1p2 /mnt/var/cache
mount --mkdir -o noatime,subvol=@swap /dev/nvme0n1p2 /mnt/swap
mount --mkdir /dev/nvme0n1p1 /mnt/efi
```

With LUKS, every `/dev/nvme0n1p2` above is `/dev/mapper/cryptroot`.

`@snapshots` is deliberately **not** mounted yet. `snapper create-config` in section 12
refuses to run when `/.snapshots` already exists, so it goes up afterwards; section 7 adds its
fstab line by hand for the same reason.

`compress=zstd` is left off `@swap`, because a swapfile must be neither compressed nor
copy-on-write. Elsewhere it is worth having: measured on this package set it takes binaries and
libraries down to 42% of their size, and does nothing at all for kernel modules, which pacman
already ships zstd-compressed.

**The ESP is mounted at `/efi`, not `/boot`.** This is the one place the layout differs visibly
from most Arch installs, and grub-btrfs is the reason. It boots the kernel *out of the snapshot*
— its `GRUB_BTRFS_BOOT_DIRNAME` is `/boot` — so `/boot` has to be an ordinary directory inside
`@` that a snapshot captures. An ESP mounted there would be one shared FAT partition that no
snapshot can contain, and every snapshot entry in the boot menu would find no kernel to load.

## 5. pacstrap

The kernel, firmware, an editor, the network stack, and `git` and `base-devel`,
which the installer and the bootstrap would otherwise install on first boot. Everything else arrives with the bootstrap and `othala setup`, so this list stays
short on purpose.

```sh
pacstrap -K /mnt base linux linux-lts linux-firmware \
    btrfs-progs grub efibootmgr snapper \
    sudo vim networkmanager \
    git base-devel
```

`linux-lts` alongside `linux` is one always-bootable kernel that a bad `linux` build cannot
break. It is cheap insurance independent of snapshots, and the `base` module's `module.json` declares it too,
so the bootstrap will not try to install it again.

`btrfs-progs`, `grub` and `efibootmgr` are needed *in this chroot* — by sections 4, 11 and 12 —
which is why they are here rather than left to the bootstrap. `snapper` is here for the same
reason and one more: section 12 has to generate its configuration **before** the bootstrap
installs `snap-pac`, because `snap-pac`'s pre-transaction hook carries `AbortOnFail` and a
snapper config that does not work takes `pacman` down with it.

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
mkswap --size 4G --file /mnt/swap/swapfile
swapon /mnt/swap/swapfile
```

It goes on `@swap`, not at `/swapfile` on `@`, and btrfs is strict about why: the kernel refuses
to activate a swapfile whose extents are shared with a snapshot, and refuses to snapshot a
subvolume holding an active swapfile. One subvolume of its own, which nothing snapshots, satisfies
both.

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

`genfstab` copies each mount's options verbatim, so the `subvol=` and `compress=zstd` from
section 4 are exactly what the installed system gets. Read them back rather than assuming: a
missing `subvol=` mounts the filesystem's top level and nothing boots.

Then add `@snapshots` by hand, because section 4 left it unmounted. Copy the root line, change
the mount point to `/.snapshots` and `subvol=@` to `subvol=@snapshots`:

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

`/etc/vconsole.conf` is what makes the keymap survive the reboot — `loadkeys` in section 0 only
applied to the ISO's session. With LUKS it is also what the initramfs passphrase prompt at boot
reads, and mistyping a passphrase on the wrong layout is a hard failure to diagnose from the prompt
alone. GRUB's own unlock prompt in section 11 runs before Linux starts and still uses US QWERTY.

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

The login shell stays `bash` here on purpose. `othala bootstrap` runs `chsh` once zsh and its
configuration are both in place, so a failed bootstrap never leaves an account whose shell
cannot start.

## 10. initramfs

**Without LUKS, skip this section** — but read the note on the `btrfs` hook at the end of it
first. The default `HOOKS` already handle a plain btrfs root and `pacstrap` generated the
initramfs, so there is nothing to do; the note is there because adding that hook is the obvious
wrong guess and nothing tells you it was unnecessary.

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
grub-install --target=x86_64-efi --efi-directory=/efi --bootloader-id=GRUB
grub-mkconfig -o /boot/grub/grub.cfg
```

`--efi-directory=/efi` is where section 4 mounted the ESP; `/boot/grub`, on btrfs, is where the
generated configuration and the modules go. `grub-mkconfig` reads **only** `/etc/default/grub` —
there is no `/etc/default/grub.d/` drop-in directory, that is Debian patching — and othala tracks
that file, so section 14 replaces whatever is there now with the repository's copy and
regenerates. Anything set by hand here is scaffolding for this one boot — the repository's copy
ends by sourcing `/etc/default/grub.hardware` (othala's, written by `othala hardware`) and
`/etc/default/grub.local` (yours, never written by othala), which is where a parameter that has
to survive belongs.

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

This is where the snapshot layout costs something, and this doc would rather say so than let you
find out at the prompt.

`/boot` is now *inside* the encrypted volume, so **GRUB itself** has to unlock the disk before it
can read a kernel. That needs `GRUB_ENABLE_CRYPTODISK=y`, and it has to be set **before**
`grub-install`, because `grub-install` is what embeds the LUKS modules and the `cryptomount` line
into the image it writes:

```sh
sed -i 's|^#\?GRUB_ENABLE_CRYPTODISK=.*|GRUB_ENABLE_CRYPTODISK=y|' /etc/default/grub
grub-install --target=x86_64-efi --efi-directory=/efi --bootloader-id=GRUB
grub-mkconfig -o /boot/grub/grub.cfg
```

Left unset, `grub-install` refuses outright — *attempt to install to encrypted disk without
cryptodisk enabled* — rather than producing something that fails at boot. The tracked
`/etc/default/grub` already carries the key, so this edit only covers the gap until section 14.

**You will be asked for the passphrase twice**: once by GRUB, to read `/boot`, and once by
`systemd-cryptsetup`, to mount the root filesystem. GRUB's prompt ignores `/etc/vconsole.conf` and
uses US QWERTY by default, so on a non-US layout such as `fr` either pick a layout-safe passphrase
or type it in QWERTY at GRUB's prompt. That double prompt is inherent — two separate programs
unlocking the same volume, with no way for GRUB to hand a key to the initramfs. The mitigation is
a keyfile in a second key slot, baked into the initramfs so the second prompt disappears:

```sh
mkdir -p /etc/cryptsetup-keys.d
dd if=/dev/urandom of=/etc/cryptsetup-keys.d/cryptroot.key bs=512 count=4
chmod 000 /etc/cryptsetup-keys.d/cryptroot.key
cryptsetup luksAddKey /dev/nvme0n1p2 /etc/cryptsetup-keys.d/cryptroot.key
```

Add it to the initramfs in `/etc/mkinitcpio.conf`:

```sh
FILES=(/etc/cryptsetup-keys.d/cryptroot.key)
```

```sh
mkinitcpio -P
chmod 600 /boot/initramfs-linux*.img
```

`systemd-cryptsetup` themes in `/etc/cryptsetup-keys.d/<name>.key` by itself when the crypttab
password field is `none`, so nothing else has to name the file.

This is safe *because of* this layout rather than in spite of it: the initramfs lives on `/boot`,
inside the encrypted volume, so the key is only readable once GRUB's passphrase has already
unlocked the disk. On the older ESP-at-`/boot` layout the same keyfile would sit in plaintext on
an unencrypted FAT partition, which is why the technique is usually advised against.

The LUKS volume is named in `/etc/crypttab`, **not** on the kernel command line:

```
# <name>   <device>            <password>  <options>
cryptroot  UUID=<luks uuid>    none        x-initrd.attach
```

```sh
blkid -s UUID -o value /dev/nvme0n1p2   # the LUKS superblock UUID, not the filesystem's
```

`x-initrd.attach` is what makes the `sd-encrypt` hook read the line from inside the initramfs;
`/etc/crypttab.initramfs` is deprecated and does not need to exist. On an SSD where you enable
`fstrim.timer` (section 12), change the options field to `x-initrd.attach,discard` so TRIM passes
through LUKS; leave `discard` off if you prefer not to reveal which disk blocks are free. This
matters beyond tidiness:
it is what keeps `system/etc/default/grub` free of any machine-specific UUID, and therefore
trackable in the repository at all. The older `encrypt` hook has no crypttab path — it wants
`cryptdevice=UUID=<luks uuid>:cryptroot` in `GRUB_CMDLINE_LINUX`, which makes the command line
machine-specific — and that is the second reason section 10 prefers `sd-encrypt`. On the older
hook that line goes in `/etc/default/grub.local`, appended rather than assigned, because
`othala system` replaces `/etc/default/grub` itself.

Finally, `grub-btrfs` has its **own** cryptodisk switch, separate from GRUB's, and othala keeps it
off: `GRUB_BTRFS_ENABLE_CRYPTODISK="false"` in `/etc/default/grub-btrfs/config`, which othala
tracks and section 14 installs. Leave it off. Turned on, it expects a
`cryptdevice=UUID=<luks uuid>:cryptdev...` in `GRUB_CMDLINE_LINUX_DEFAULT`, which this layout never
has, and `grub-mkconfig` then stops silently after `Detecting snapshots ...`. GRUB's own
`GRUB_ENABLE_CRYPTODISK=y` already unlocks the volume before the snapshot entries run.

### Dual-boot (optional)

For Windows, on this disk or another one. `os-prober` is off by default — `grub-mkconfig`
hardcodes `GRUB_DISABLE_OS_PROBER="true"` and `30_os-prober` exits unless it is `false` — and
othala's tracked `/etc/default/grub` sets it to `false`, so after section 14 this is two commands:

```sh
pacman -S os-prober
os-prober                          # confirm it finds the other install first
grub-mkconfig -o /boot/grub/grub.cfg
```

`os-prober` is in the `base` module's `module.json`, so the bootstrap installs it anyway; the `pacman -S` above
is only for doing this before section 14. Doing it before section 14 also means setting the key by
hand, the same way `GRUB_ENABLE_CRYPTODISK` was set above.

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
here, for the same reason as the greeter below: `othala system` enables them, from the same one
list that installs their configuration ([SPECS.md](../SPECS.md) §2.4). Enabling them by hand now
would work and then drift.

The greeter is **not** enabled here. `othala bootstrap` installs and enables `greetd` in section
14, from a configuration tracked in the repository — see
[`01-bootstrap.md`](01-bootstrap.md#the-greeter). Until then this machine boots to a TTY, which
is exactly what section 13 needs.

## 13. Reboot

```sh
exit                               # leave the chroot
swapoff /mnt/swap/swapfile         # only if section 6 was done
umount -R /mnt
cryptsetup close cryptroot         # only if section 3 was done
reboot
```

Remove the stick. GRUB's menu comes up first — with LUKS, its passphrase prompt comes before the
menu, and `systemd-cryptsetup` asks again afterwards unless the keyfile from section 11 is in
place. Log in as the user created in section 9 on tty1, and bring the network up with `nmtui` if it
did not come up on its own.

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

Bootstrap installs the tracked `/etc/default/grub`, `/etc/default/grub-btrfs/config`, the snapper
configuration and the `grub-mkconfig` pacman hook, and enables `greetd.service`,
`grub-btrfsd.service`, `snapper-timeline.timer` and `snapper-cleanup.timer`, as well as the
network, Bluetooth, power-profile and time-sync units — everything section 11 and section 12
deliberately left to it. Regenerate the menu once afterwards, because the
tracked `/etc/default/grub` is not the one the `grub-mkconfig` in section 11 read:

```sh
sudo grub-mkconfig -o /boot/grub/grub.cfg
```

From then on the pacman hook does it. Bootstrap also enables `greetd`, so **the next reboot lands
on the greeter** rather than this TTY, and logging in there starts Plasma. That reboot is the
point at which the machine stops being an Arch install and starts being one of these machines.

```sh
othala doctor                      # confirm the result before rebooting
```
