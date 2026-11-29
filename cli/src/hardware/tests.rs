//! Detection fixtures: a sysfs tree on disk, which is why these live in a
//! `tests.rs` (tests/layering.rs).
#![allow(clippy::disallowed_methods)]

use super::*;

fn fixture(dir: &Path, cpu: &str, gpus: &[(&str, &str)]) {
    let proc = dir.join("proc");
    std::fs::create_dir_all(&proc).unwrap();
    std::fs::write(proc.join("cpuinfo"), format!("processor\t: 0\nvendor_id\t: {cpu}\n")).unwrap();
    for (i, (class, vendor)) in gpus.iter().enumerate() {
        let dev = dir.join("sys/bus/pci/devices").join(format!("0000:0{i}:00.0"));
        std::fs::create_dir_all(&dev).unwrap();
        std::fs::write(dev.join("class"), format!("{class}\n")).unwrap();
        std::fs::write(dev.join("vendor"), format!("{vendor}\n")).unwrap();
    }
}

#[test]
fn reads_an_amd_machine_from_sysfs() {
    let dir = tempfile::tempdir().unwrap();
    fixture(dir.path(), "AuthenticAMD", &[("0x060000", "0x1022"), ("0x030000", "0x1002")]);
    let hw = detect_at(dir.path());
    assert_eq!(hw, Hardware { cpu: Some(Vendor::Amd), gpus: vec![Vendor::Amd] });
    assert_eq!(hw.to_string(), "AMD CPU, AMD GPU");
}

#[test]
fn reads_a_hybrid_machine() {
    let dir = tempfile::tempdir().unwrap();
    fixture(dir.path(), "GenuineIntel", &[("0x030000", "0x8086"), ("0x038000", "0x10de")]);
    let hw = detect_at(dir.path());
    assert_eq!(hw.gpu_vendors(), [Vendor::Intel, Vendor::Nvidia]);
    assert!(environment_fragment(&hw).contains("KWIN_DRM_DEVICES"));
    assert!(environment_fragment(&hw).contains("GBM_BACKEND"));
}

#[test]
fn an_unknown_machine_detects_nothing() {
    let dir = tempfile::tempdir().unwrap();
    let hw = detect_at(dir.path());
    assert_eq!(hw, Hardware::default());
    assert_eq!(hw.to_string(), "unknown CPU, no GPU");
    assert!(mkinitcpio_dropin(&hw).contains("nothing is added"));
}

#[test]
fn the_environment_override_wins() {
    let hw = from_env("amd-cpu, nvidia-gpu, bogus, intel-sound");
    assert_eq!(hw, Hardware { cpu: Some(Vendor::Amd), gpus: vec![Vendor::Nvidia] });
}

#[test]
fn an_amd_machine_needs_a_module_and_no_parameter() {
    let hw = Hardware { cpu: Some(Vendor::Amd), gpus: vec![Vendor::Amd] };
    assert!(mkinitcpio_dropin(&hw).contains("MODULES+=(amdgpu)"));
    let grub = grub_dropin(&hw);
    assert!(!grub.contains("GRUB_CMDLINE"), "{grub}");
    assert!(grub.contains("grub.local"));
    assert!(environment_fragment(&hw).contains("Nothing to set"));
}

#[test]
fn nvidia_gets_the_modeset_parameter_and_its_modules() {
    let hw = Hardware { cpu: Some(Vendor::Intel), gpus: vec![Vendor::Nvidia] };
    assert!(
        grub_dropin(&hw).contains("GRUB_CMDLINE_LINUX_DEFAULT=\"$GRUB_CMDLINE_LINUX_DEFAULT nvidia_drm.modeset=1\"")
    );
    assert!(mkinitcpio_dropin(&hw).contains("MODULES+=(nvidia nvidia_modeset nvidia_uvm nvidia_drm)"));
}
