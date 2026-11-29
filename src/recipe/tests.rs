use super::*;
use crate::module;
use crate::sys::Loc;
use crate::sys::net::fake;
use crate::testing::Sandbox;
use crate::txn::op::Precheck;
use crate::txn::ops::recipe::Manager;

const LIBREWOLF: &str = "[librewolf]\nname=LibreWolf Software Repository\nbaseurl=https://repo.librewolf.net\n\
    gpgcheck=1\nrepo_gpgcheck=1\ngpgkey=https://repo.librewolf.net/pubkey.gpg\nenabled=1\n";
const URL: &str = "https://repo.librewolf.net/librewolf.repo";

fn module_with(s: &Sandbox, install: &str) -> module::Module {
    let body = format!(r#"{{"label":"x","description":"d","install":{install}}}"#);
    s.put(&s.repo().join("modules/tools/x/module.json"), &body);
    module::all(&s.sys).unwrap().remove(0)
}

fn distro(s: &Sandbox, id: &str) {
    s.put(&s.etc().join("os-release"), &format!("ID={id}\n"));
}

fn kinds(ops: &[Op]) -> Vec<&'static str> {
    ops.iter()
        .map(|o| match o {
            Op::NpmInstall(_) => "npm",
            Op::CloneInto(_) => "git",
            Op::AddRepo(_) => "repo",
            Op::ReleaseFetch(_) => "release",
            Op::Symlink(_) => "link",
            _ => "other",
        })
        .collect()
}

/// The tests that set the distribution by file cannot run when the
/// environment overrides it.
fn overridden() -> bool {
    crate::paths::var("OTHALA_OS_ID").is_some()
}

#[test]
fn an_existing_repository_plans_no_op() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    distro(&s, "fedora");
    fake::serve(URL, LIBREWOLF.as_bytes());
    let m = module_with(&s, &format!(r#"[{{"kind":"repo","fedora":"{URL}"}}]"#));
    // Same section id.
    s.put(&s.etc().join("yum.repos.d/librewolf.repo"), "[librewolf]\nbaseurl=https://mirror.example/lw\n");
    assert!(plan(&s.sys, &m, true).unwrap().is_empty());
    // Same baseurl under another id.
    s.put(&s.etc().join("yum.repos.d/librewolf.repo"), "[lw]\nbaseurl=https://repo.librewolf.net/\n");
    assert!(plan(&s.sys, &m, true).unwrap().is_empty());
    // Neither.
    s.remove(&s.etc().join("yum.repos.d/librewolf.repo"));
    let ops = plan(&s.sys, &m, true).unwrap();
    assert_eq!(kinds(&ops), ["repo"]);
    assert!(is_repo(&ops[0]));
    assert_eq!(ops[0].action().precheck(&s.sys).unwrap(), Precheck::Ready);
}

#[test]
fn a_repository_needs_approval() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    distro(&s, "fedora");
    fake::serve(URL, LIBREWOLF.as_bytes());
    let m = module_with(&s, &format!(r#"[{{"kind":"repo","fedora":"{URL}"}}]"#));
    let err = plan(&s.sys, &m, false).unwrap_err();
    assert!(err.to_string().contains("not approved"), "{err}");
}

#[test]
fn recipes_apply_per_distribution_in_order() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    let m = module_with(
        &s,
        r#"[{"kind":"pkg","arch":["a"]},
            {"kind":"npm","packages":["pyright"],"distros":["fedora"]},
            {"kind":"git","url":"https://h/z.git","dest":"~/.local/share/z"},
            {"kind":"npm","packages":["other"],"distros":["arch"]}]"#,
    );
    distro(&s, "fedora");
    assert_eq!(kinds(&plan(&s.sys, &m, true).unwrap()), ["npm", "git"]);
    distro(&s, "arch");
    assert_eq!(kinds(&plan(&s.sys, &m, true).unwrap()), ["git", "npm"]);
    let Op::NpmInstall(n) = &plan(&s.sys, &m, true).unwrap()[1] else { panic!() };
    assert_eq!(n.packages, ["other"]);
}

#[test]
fn an_npm_prefix_reaches_the_install() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    let m = module_with(&s, r#"[{"kind":"npm","packages":["pi"],"prefix":"~/.local/share/pi"}]"#);
    distro(&s, "arch");
    let Op::NpmInstall(n) = &plan(&s.sys, &m, true).unwrap()[0] else { panic!() };
    assert_eq!(n.prefix.as_ref().map(Loc::rel_str), Some(".local/share/pi"));
    assert_eq!(n.manager, Manager::Npm);
}

#[test]
fn a_pnpm_manager_reaches_the_install() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    let m = module_with(&s, r#"[{"kind":"npm","manager":"pnpm","packages":["@a/web"],"prefix":"~/.local/share/a"}]"#);
    distro(&s, "arch");
    let Op::NpmInstall(n) = &plan(&s.sys, &m, true).unwrap()[0] else { panic!() };
    assert_eq!(n.manager, Manager::Pnpm);
}

#[test]
fn a_release_alone_makes_a_module_run() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    let arch = std::env::consts::ARCH;
    fake::serve("https://r.example/stable", b"1.2.3\n");
    let m = module_with(
        &s,
        &format!(
            r#"[{{"kind":"pkg","fedora":[]}},
            {{"kind":"release","version":"https://r.example/stable","url":"https://r.example/{{version}}/{{platform}}/b",
              "platforms":{{"{arch}":"p"}},"dest":"~/.local/share/b/{{version}}",
              "links":{{"~/.local/bin/b":"{{dir}}"}},"distros":["fedora"]}}]"#
        ),
    );
    distro(&s, "fedora");
    assert!(m.runs_here(&s.sys));
    assert_eq!(kinds(&plan(&s.sys, &m, true).unwrap()), ["release", "link"]);
    distro(&s, "arch");
    assert!(!m.runs_here(&s.sys));
    assert!(plan(&s.sys, &m, true).unwrap().is_empty());
}

#[test]
fn repo_is_fedora_only_and_bad_recipes_are_refused() {
    if overridden() {
        return;
    }
    let s = Sandbox::new();
    let m = module_with(&s, &format!(r#"[{{"kind":"repo","fedora":"{URL}"}}]"#));
    distro(&s, "arch");
    assert!(!m.runs_here(&s.sys));
    for bad in [
        r#"[{"kind":"npm","packages":[]}]"#,
        r#"[{"kind":"npm","packages":["--x"]}]"#,
        r#"[{"kind":"npm","packages":["a@1"]}]"#,
        r#"[{"kind":"npm","packages":["a"],"prefix":"/opt/x"}]"#,
        r#"[{"kind":"npm","packages":["a"],"prefix":"~/../x"}]"#,
        r#"[{"kind":"git","url":"http://h/z","dest":"~/z"}]"#,
        r#"[{"kind":"git","url":"https://h/z","dest":"/z"}]"#,
        r#"[{"kind":"git","url":"https://h/z","dest":"~/z","links":{".a":"a"}}]"#,
        r#"[{"kind":"git","url":"https://h/z","dest":"~/z","links":{"~/.a":"../a"}}]"#,
        r#"[{"kind":"git","url":"https://h/z","dest":"~/z","links":{"~/.a":"/a"}}]"#,
        r#"[{"kind":"repo","fedora":"http://x/y.repo"}]"#,
        r#"[{"kind":"npm","packages":["a"],"distros":["debian"]}]"#,
        r#"[{"kind":"npm","packages":["a"],"manager":"yarn"}]"#,
    ] {
        let body = format!(r#"{{"label":"x","description":"d","install":{bad}}}"#);
        s.put(&s.repo().join("modules/tools/x/module.json"), &body);
        assert!(module::all(&s.sys).is_err(), "{bad}");
    }
    s.put(
        &s.repo().join("modules/tools/x/module.json"),
        r#"{"label":"x","description":"d","install":[{"kind":"npm","packages":["@a/b","c.d"]}]}"#,
    );
    assert!(module::all(&s.sys).is_ok());
}
