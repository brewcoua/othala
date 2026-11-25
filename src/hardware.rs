//! What hardware this machine has, and the configuration that follows from
//! it (config repo SPECS.md §2.4, §9).
//!
//! Detection reads sysfs and `/proc/cpuinfo` rather than calling `lspci`:
//! pciutils is not a declared package, and this has to work on a machine
//! that has just been pacstrapped. `OTHALA_HARDWARE` overrides it, the way
//! `OTHALA_OS_ID` overrides the distribution (`platform.rs`).
//!
//! Everything this module generates is a pure function of [`Hardware`], so
//! the files `othala hardware` installs can be tested without a machine to
//! detect.

use std::fmt::{self, Write as _};
use std::path::Path;

use crate::paths;
use crate::sys::fs::{Ambient, ambient_read, ambient_subdirs};

/// Who made a CPU or a GPU. Anything else is `None`: othala has nothing to
/// install for it, and guessing would install the wrong driver.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Vendor {
    Amd,
    Intel,
    Nvidia,
}

impl Vendor {
    /// The key in `modules/system/hardware/hardware.json`.
    pub fn key(self) -> &'static str {
        match self {
            Self::Amd => "amd",
            Self::Intel => "intel",
            Self::Nvidia => "nvidia",
        }
    }

    /// A PCI vendor id, as sysfs writes it.
    fn from_pci(id: &str) -> Option<Self> {
        match id.trim() {
            "0x1002" => Some(Self::Amd),
            "0x8086" => Some(Self::Intel),
            "0x10de" => Some(Self::Nvidia),
            _ => None,
        }
    }

    fn from_cpuinfo(id: &str) -> Option<Self> {
        match id.trim() {
            "AuthenticAMD" => Some(Self::Amd),
            "GenuineIntel" => Some(Self::Intel),
            _ => None,
        }
    }

    fn from_key(key: &str) -> Option<Self> {
        [Self::Amd, Self::Intel, Self::Nvidia].into_iter().find(|v| v.key() == key)
    }
}

impl fmt::Display for Vendor {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Amd => "AMD",
            Self::Intel => "Intel",
            Self::Nvidia => "NVIDIA",
        })
    }
}

/// This machine's CPU and every GPU in it, in PCI order, so that a hybrid
/// machine is visible as one rather than reduced to its first card.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Hardware {
    pub cpu: Option<Vendor>,
    pub gpus: Vec<Vendor>,
}

impl fmt::Display for Hardware {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.cpu {
            Some(v) => write!(f, "{v} CPU")?,
            None => f.write_str("unknown CPU")?,
        }
        if self.gpus.is_empty() {
            return f.write_str(", no GPU");
        }
        for g in &self.gpus {
            write!(f, ", {g} GPU")?;
        }
        Ok(())
    }
}

impl Hardware {
    pub fn has(&self, v: Vendor) -> bool {
        self.gpus.contains(&v)
    }

    /// The vendors to take package groups for, each once.
    pub fn gpu_vendors(&self) -> Vec<Vendor> {
        let mut out = self.gpus.clone();
        out.sort_unstable();
        out.dedup();
        out
    }
}

/// `OTHALA_HARDWARE=amd-cpu,amd-gpu,nvidia-gpu` in place of detection, for
/// tests, CI and a machine othala reads wrongly.
fn from_env(spec: &str) -> Hardware {
    let mut hw = Hardware::default();
    for item in spec.split(',').map(str::trim).filter(|s| !s.is_empty()) {
        let (key, what) = item.rsplit_once('-').unwrap_or((item, ""));
        let Some(v) = Vendor::from_key(key) else {
            tracing::warn!("OTHALA_HARDWARE: ignoring {item:?}");
            continue;
        };
        match what {
            "cpu" => hw.cpu = Some(v),
            "gpu" => hw.gpus.push(v),
            _ => tracing::warn!("OTHALA_HARDWARE: ignoring {item:?}; expected <vendor>-cpu or <vendor>-gpu"),
        }
    }
    hw
}

pub fn detect() -> Hardware {
    if let Some(spec) = paths::var("OTHALA_HARDWARE") {
        return from_env(&spec);
    }
    detect_at(Path::new("/"))
}

/// Detection against `base` as the root, which is what makes it testable.
pub fn detect_at(base: &Path) -> Hardware {
    Hardware { cpu: cpu_at(base), gpus: gpus_at(base) }
}

fn cpu_at(base: &Path) -> Option<Vendor> {
    let text = match ambient_read(&base.join("proc/cpuinfo"), 1024 * 1024) {
        Ambient::Found(b) => String::from_utf8_lossy(&b).into_owned(),
        _ => return None,
    };
    text.lines()
        .filter_map(|l| l.split_once(':'))
        .find(|(k, _)| k.trim() == "vendor_id")
        .and_then(|(_, v)| Vendor::from_cpuinfo(v))
}

/// Every PCI device whose class is display (`0x03`), which covers both a
/// VGA-compatible card (`0x0300`) and the `0x0380` a second GPU with no
/// console attached reports.
fn gpus_at(base: &Path) -> Vec<Vendor> {
    let mut out = Vec::new();
    for dev in ambient_subdirs(&base.join("sys/bus/pci/devices")) {
        let field = |name: &str| match ambient_read(&dev.join(name), 64) {
            Ambient::Found(b) => Some(String::from_utf8_lossy(&b).trim().to_owned()),
            _ => None,
        };
        let Some(class) = field("class") else { continue };
        if !class.starts_with("0x03") {
            continue;
        }
        if let Some(v) = field("vendor").as_deref().and_then(Vendor::from_pci) {
            out.push(v);
        }
    }
    out
}

const BANNER: &str = "Generated by othala hardware. Do not edit: it is rewritten from detection.";

/// `/etc/mkinitcpio.conf.d/00-othala-hardware.conf`: the GPU's module in
/// the initramfs, so the console is on the real driver before userspace
/// starts rather than switching mode halfway through the boot. Drop-ins are
/// sourced after `mkinitcpio.conf`, so `+=` keeps whatever it set.
pub fn mkinitcpio_dropin(hw: &Hardware) -> String {
    let mut modules: Vec<&str> = Vec::new();
    for v in hw.gpu_vendors() {
        match v {
            Vendor::Amd => modules.push("amdgpu"),
            Vendor::Intel => modules.push("i915"),
            Vendor::Nvidia => modules.extend(["nvidia", "nvidia_modeset", "nvidia_uvm", "nvidia_drm"]),
        }
    }
    let mut s = format!("# {BANNER}\n#\n# Early KMS for {hw}.\n");
    if modules.is_empty() {
        s.push_str("#\n# No GPU othala knows a module for, so nothing is added here.\n");
    } else {
        let _ = writeln!(s, "MODULES+=({})", modules.join(" "));
    }
    s
}

/// `/etc/default/grub.hardware`, sourced by `/etc/default/grub`. Appends,
/// never assigns: an assignment here would drop `loglevel=3 quiet` and
/// anything `/etc/default/grub.local` added.
pub fn grub_dropin(hw: &Hardware) -> String {
    let mut params: Vec<&str> = Vec::new();
    // Required for a Wayland compositor on the proprietary stack; the open
    // modules set it themselves, and setting it twice is harmless.
    if hw.has(Vendor::Nvidia) {
        params.push("nvidia_drm.modeset=1");
    }
    let mut s = format!("# {BANNER}\n#\n# Kernel parameters for {hw}.\n");
    if params.is_empty() {
        s.push_str(
            "#\n# Nothing to add: amdgpu and i915 are in-tree, load themselves, and need no\n# parameter. Put this \
             machine's own parameters in /etc/default/grub.local,\n# which othala never writes.\n",
        );
    } else {
        let _ = writeln!(s, "GRUB_CMDLINE_LINUX_DEFAULT=\"$GRUB_CMDLINE_LINUX_DEFAULT {}\"", params.join(" "));
    }
    s
}

/// `generated/hypr-hardware.lua`, required by `hyprland.lua` before
/// `local.lua` so that the machine's own file still wins. Not an emitter:
/// an emitter renders from the resolved theme and re-renders on every theme
/// switch (config repo SPECS.md §3.5), and hardware is neither.
pub fn hypr_fragment(hw: &Hardware) -> String {
    let mut s = format!("-- {BANNER}\n--\n-- Session environment for {hw}.\n");
    if hw.has(Vendor::Nvidia) {
        s.push_str(
            "\n-- The proprietary stack needs to be named explicitly: GBM for the backend,\n-- and its own VA-API \
             and GLX vendors.\nhl.env(\"GBM_BACKEND\", \"nvidia-drm\")\nhl.env(\"__GLX_VENDOR_LIBRARY_NAME\", \
             \"nvidia\")\nhl.env(\"LIBVA_DRIVER_NAME\", \"nvidia\")\nhl.env(\"NVD_BACKEND\", \"direct\")\n",
        );
    }
    if hw.gpus.len() > 1 {
        s.push_str(
            "\n-- More than one GPU, and which one should drive the session is a choice\n-- othala cannot make for \
             you: the discrete card is faster, the integrated one\n-- lasts longer on battery. Pick one in \
             ~/.config/hypr/local.lua:\n--\n--   hl.env(\"AQ_DRM_DEVICES\", \
             \"/dev/dri/by-path/pci-<primary>-card\")\n--\n-- ls -l /dev/dri/by-path lists the candidates.\n",
        );
    }
    if !hw.has(Vendor::Nvidia) && hw.gpus.len() <= 1 {
        s.push_str("--\n-- Nothing to set: mesa needs no help naming its own driver.\n");
    }
    s
}

/// `~/.config/environment.d/90-othala-hardware.conf`, read by the systemd
/// user manager, which is where a Plasma session gets its environment. The
/// same decisions as [`hypr_fragment`] in `KEY=value` form; both are
/// written until the Hyprland one is removed.
pub fn environment_fragment(hw: &Hardware) -> String {
    let mut s = format!("# {BANNER}\n#\n# Session environment for {hw}.\n");
    if hw.has(Vendor::Nvidia) {
        s.push_str(
            "\n# The proprietary stack needs to be named explicitly: GBM for the backend,\n# and its own VA-API \
             and GLX vendors.\nGBM_BACKEND=nvidia-drm\n__GLX_VENDOR_LIBRARY_NAME=nvidia\nLIBVA_DRIVER_NAME=nvidia\n\
             NVD_BACKEND=direct\n",
        );
    }
    if hw.gpus.len() > 1 {
        s.push_str(
            "\n# More than one GPU, and which one should drive the session is a choice\n# othala cannot make for \
             you: the discrete card is faster, the integrated one\n# lasts longer on battery. KWin uses the boot \
             GPU unless told otherwise.\n# To pick one, set KWIN_DRM_DEVICES in a later file of this directory, \
             such as\n# ~/.config/environment.d/95-local.conf (a colon-separated list; the first is\n# the \
             primary):\n#\n#   KWIN_DRM_DEVICES=/dev/dri/by-path/pci-<primary>-card\n#\n# ls -l /dev/dri/by-path \
             lists the candidates.\n",
        );
    }
    if !hw.has(Vendor::Nvidia) && hw.gpus.len() <= 1 {
        s.push_str("#\n# Nothing to set: mesa needs no help naming its own driver.\n");
    }
    s
}

#[cfg(test)]
mod tests;
