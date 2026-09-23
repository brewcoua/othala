# Installing Arch

From the ISO to a machine that can run the bootstrap. Everything here is done once per machine,
by hand, from the installer's root shell.

This is the guide for *this* setup, not a general Arch tutorial: it fixes the choices othala
assumes — UEFI, systemd-boot, ext4, a user in `wheel` — and skips the alternatives. The
[Arch installation guide](https://wiki.archlinux.org/title/Installation_guide) covers the rest.

`archinstall` is deliberately not used. It makes different choices each release, and the point
of writing the steps down is that the next machine comes out the same as this one.

## 0. Boot the ISO

Write the current ISO to a stick and boot it with Secure Boot off. The installer drops into a
root shell on tty1.

```sh
loadkeys fr            # or whatever the keyboard is; the ISO defaults to us
ls /sys/firmware/efi   # must exist: these steps assume UEFI
timedatectl            # check the clock; NTP is on by default
```

## 1. Network

Wired needs nothing. For wifi, the ISO ships `iwd`:

```sh
iwctl station wlan0 get-networks
iwctl station wlan0 connect <ssid>
ping -c1 archlinux.org
```

## 2. Partition

One EFI system partition and one root. No swap partition: a swapfile is easier to resize later,
and hibernation is not used.

```sh
lsblk                  # identify the disk; /dev/nvme0n1 below
cfdisk /dev/nvme0n1    # gpt label, then:
                       #   1G   EFI System
                       #   rest Linux filesystem
```

LUKS is optional and worth it on a laptop. When used, `cryptsetup luksFormat` the root
partition, open it as `cryptroot`, and make the filesystem on `/dev/mapper/cryptroot` instead —
then add `encrypt` to `HOOKS` in `/etc/mkinitcpio.conf` before `filesystems`, and pass
`cryptdevice=UUID=<luks uuid>:cryptroot` on the kernel command line in step 7.

```sh
mkfs.fat -F32 /dev/nvme0n1p1
mkfs.ext4 /dev/nvme0n1p2
mount /dev/nvme0n1p2 /mnt
mount --mkdir /dev/nvme0n1p1 /mnt/boot
```

## 3. pacstrap

The kernel, firmware, a bootloader-capable init, an editor and the network stack. Everything
else arrives with the bootstrap, so this list stays short on purpose.

```sh
pacstrap -K /mnt base linux linux-firmware \
    sudo vim networkmanager \
    git base-devel jq stow
```

`intel-ucode` or `amd-ucode` belongs here too, matching the CPU.

## 4. fstab

```sh
genfstab -U /mnt >> /mnt/etc/fstab
```

Check it before rebooting; a wrong UUID is a rescue-shell boot.

## 5. Inside the install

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

echo thurisaz > /etc/hostname          # machines are named for runes
```

Hostnames follow the Elder Futhark scheme — `thurisaz` is the laptop. The name goes into
`~/.config/othala/local.toml` later, so pick it deliberately.

## 6. Users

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

## 7. Boot loader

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

`/boot/loader/entries/arch.conf`:

```
title   Arch Linux
linux   /vmlinuz-linux
initrd  /intel-ucode.img
initrd  /initramfs-linux.img
options root=UUID=<root partition uuid> rw
```

Get the UUID with `blkid -s UUID -o value /dev/nvme0n1p2`. With LUKS, this is where the
`cryptdevice=` option from step 2 goes, and `root=` points at `/dev/mapper/cryptroot`.

## 8. Reboot

```sh
systemctl enable NetworkManager
exit
umount -R /mnt
reboot
```

Remove the stick. Log in as the user created in step 6, and bring the network up with
`nmtui` if it is not already.

## 9. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

That is the last manual step: everything after it is [`01-bootstrap.md`](01-bootstrap.md).

**`install.sh` does not exist yet** (SPECS.md §10 specifies it; no roadmap phase implements it).
Until it does, the same point is reached by hand:

```sh
sudo pacman -S --needed git base-devel jq stow
mkdir -p ~/cwd && git clone https://gitlab.com/brewcoua/othala.git ~/cwd/othala
cd ~/cwd/othala
sudo pacman -S --needed - < <(jq -r '.pacman[]' packages/base.json packages/desktop.json)
bin/othala link
bin/othala assets fetch
bin/othala shell use astral
bin/othala look use nocturne
chsh -s /bin/zsh
```

This is the manual expansion of what `othala bootstrap` will do, in the same order and for the
same reasons; [`01-bootstrap.md`](01-bootstrap.md) explains each step.
