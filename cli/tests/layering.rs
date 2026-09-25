//! A canary for the layering rule: only `src/sys/` talks to the operating
//! system. `clippy.toml` bans `std::fs`, `std::process::Command` and friends;
//! this makes sure nobody quietly opts out of that ban outside `sys/` (test
//! fixtures in a `tests.rs`, and the `testing.rs` sandbox, excepted).
#![allow(clippy::disallowed_methods, clippy::unwrap_used)]

use std::path::Path;

fn rust_files(dir: &Path, out: &mut Vec<std::path::PathBuf>) {
    for e in std::fs::read_dir(dir).unwrap() {
        let p = e.unwrap().path();
        if p.is_dir() {
            rust_files(&p, out);
        } else if p.extension().is_some_and(|x| x == "rs") {
            out.push(p);
        }
    }
}

#[test]
fn only_sys_opts_out_of_the_os_ban() {
    let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
    let mut files = Vec::new();
    rust_files(&src, &mut files);
    let offenders: Vec<_> = files
        .iter()
        .filter(|p| !p.starts_with(src.join("sys")) && !p.ends_with("tests.rs") && !p.ends_with("testing.rs"))
        .filter(|p| {
            let s = std::fs::read_to_string(p).unwrap();
            s.contains("clippy::disallowed_methods") || s.contains("clippy::disallowed_types")
        })
        .collect();
    assert!(offenders.is_empty(), "outside src/sys/, these opt out of the OS ban: {offenders:?}");
}

#[test]
fn unsafe_is_forbidden() {
    let lib = std::fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("src/lib.rs")).unwrap();
    assert!(lib.contains("#![forbid(unsafe_code)]"));
}
