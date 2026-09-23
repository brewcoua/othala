# Installing Arch

From the ISO to a machine that can run the bootstrap. Everything here is done once per machine,
by hand, from the installer's root shell.

This is the guide for *this* setup, not a general Arch tutorial: it fixes the choices othala
assumes — UEFI, systemd-boot, ext4, a user in `wheel` — and skips the alternatives. The
[Arch installation guide](https://wiki.archlinux.org/title/Installation_guide) covers the rest.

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

`cfdisk` writes nothing until you choose **Write** and type `yes`. 1G for the ESP is more than
systemd-boot needs and leaves room for a second kernel and its initramfs.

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
section 10 expects. The name `cryptroot` is arbitrary but must match the kernel command line in
section 11 — pick it once and use it everywhere.

Back the header up **before writing a filesystem**, to a stick or another machine. A LUKS
header is 16 MiB of metadata holding the key slots: corrupt it and the data is gone, passphrase
or not.

```sh
cryptsetup luksHeaderBackup /dev/nvme0n1p2 --header-backup-file /root/cryptroot-header.img
```

Copy that file off the machine and keep it somewhere you would keep a backup key, because it is
one: anyone with the header and the passphrase can open the disk.

## 4. Filesystems

With LUKS, the root filesystem goes on the mapper device rather than the partition; that is the
only difference.

```sh
mkfs.fat -F32 /dev/nvme0n1p1
mkfs.ext4 /dev/nvme0n1p2           # with LUKS: mkfs.ext4 /dev/mapper/cryptroot

mount /dev/nvme0n1p2 /mnt          # with LUKS: mount /dev/mapper/cryptroot /mnt
mount --mkdir /dev/nvme0n1p1 /mnt/boot
```

The ESP is mounted at `/boot`, not `/efi`. systemd-boot reads the kernel and initramfs from the
ESP, so mounting it at `/boot` means pacman's kernel updates land where the boot loader looks
with no copying step in between.

## 5. pacstrap

The kernel, firmware, an editor, the network stack, and the four packages `install.sh` would
otherwise install on first boot. Everything else arrives with the bootstrap, so this list stays
short on purpose.

```sh
pacstrap -K /mnt base linux linux-firmware \
    sudo vim networkmanager \
    git base-devel jq stow
```

Add the microcode package for the CPU — it is loaded by the boot entry in section 11 and is not
optional on any machine made this decade:

```sh
pacstrap /mnt intel-ucode          # or: pacstrap /mnt amd-ucode
```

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
mkswap --size 4G --file /mnt/swapfile
swapon /mnt/swapfile
```

`mkswap --size … --file` creates, sizes and formats the file in one command. The older
`dd`/`chmod 600`/`mkswap` sequence still works and is what to use on anything shipping
util-linux older than 2.40.

## 7. fstab

```sh
genfstab -U /mnt >> /mnt/etc/fstab
cat /mnt/etc/fstab
```

`-U` writes UUIDs rather than device names, which survive a disk moving to another port. Read
the result before rebooting; a wrong UUID is a rescue-shell boot. With LUKS, the root line
names `/dev/mapper/cryptroot` — that is correct, because the mapper device is what exists by
the time the root filesystem is mounted.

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
applied to the ISO's session. With LUKS it is also what the passphrase prompt at boot reads, and
mistyping a passphrase on the wrong layout is a hard failure to diagnose from the prompt alone.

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

**Without LUKS, skip this section.** The default `HOOKS` already handle a plain root filesystem,
and `pacstrap` generated the initramfs.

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

`-P` rebuilds for all installed kernels, so there is no separate step after installing a second
one.

## 11. Boot loader

systemd-boot, because it is already installed and needs no separate package.

```sh
bootctl install
```

`/boot/loader/loader.conf`:

```
default arch.conf
timeout 2
console-mode max
editor no
```

`editor no` matters: without it, anyone at the machine can append `init=/bin/sh` at the boot
menu and get a root shell, which would make section 3 decorative.

`/boot/loader/entries/arch.conf` — the unencrypted form:

```
title   Arch Linux
linux   /vmlinuz-linux
initrd  /intel-ucode.img
initrd  /initramfs-linux.img
options root=UUID=<root partition uuid> rw
```

The microcode `initrd` line must come **before** the initramfs line, and names the package
installed in section 5 (`/amd-ucode.img` on AMD). Get the UUID with:

```sh
blkid -s UUID -o value /dev/nvme0n1p2
```

With LUKS, that UUID is the **LUKS partition's**, not the filesystem's — `blkid` on
`/dev/nvme0n1p2` returns the LUKS superblock UUID, which is the one both hooks want. The
`options` line then depends on which hook section 10 chose:

```
# sd-encrypt:
options rd.luks.name=<luks uuid>=cryptroot root=/dev/mapper/cryptroot rw

# encrypt:
options cryptdevice=UUID=<luks uuid>:cryptroot root=/dev/mapper/cryptroot rw
```

`rd.luks.name=<uuid>=<name>` implies `rd.luks.uuid=<uuid>` and additionally makes the volume
appear under that name, which is why one option covers what `cryptdevice=device:dmname` does
for the older hook. Both names must match the `cryptsetup open` in section 3.

## 12. Services

```sh
systemctl enable NetworkManager
systemctl enable fstrim.timer      # optional, SSDs only
```

`fstrim.timer` runs a weekly discard. Prefer it to the `discard` mount option, which trims on
every delete and costs latency for the same result.

The greeter is **not** enabled here. `othala bootstrap` installs and enables `greetd` in section
14, from a configuration tracked in the repository — see
[`01-bootstrap.md`](01-bootstrap.md#the-greeter). Until then this machine boots to a TTY, which
is exactly what section 13 needs.

## 13. Reboot

```sh
exit                               # leave the chroot
swapoff /mnt/swapfile              # only if section 6 was done
umount -R /mnt
cryptsetup close cryptroot         # only if section 3 was done
reboot
```

Remove the stick. With LUKS, the passphrase prompt comes first, before any login prompt. Log in
as the user created in section 9 on tty1, and bring the network up with `nmtui` if it did not
come up on its own.

## 14. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

That is the last manual step. It clones the repository to `~/cwd/othala` and runs
`othala bootstrap`, which is documented step by step in [`01-bootstrap.md`](01-bootstrap.md).

Bootstrap ends by enabling `greetd`, so **the next reboot lands on the greeter** rather than
this TTY, and logging in there starts Hyprland. That reboot is the point at which the machine
stops being an Arch install and starts being one of these machines.

```sh
othala doctor                      # confirm the result before rebooting
```
