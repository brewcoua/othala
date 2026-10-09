//! `othala desktop …`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::cli::DesktopCmd;
use crate::context::Ctx;
use crate::desktop::{self, Fragments, Settings};
use crate::shell::{self, Vars};
use crate::theme::local_toml::{self, LocalToml};
use crate::txn::ops::fs::WriteFile;

pub fn run(ctx: &Ctx, cmd: Option<DesktopCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("desktop").entered();
    match cmd.unwrap_or(DesktopCmd::Show { json: false }) {
        DesktopCmd::Show { json } => show(ctx, json),
        DesktopCmd::Set { pairs } => {
            let mut local = LocalToml::read(&ctx.sys)?;
            desktop::set(&mut local, &pairs)?;
            write(ctx, &local)
        }
        DesktopCmd::Unset { keys } => {
            let mut local = LocalToml::read(&ctx.sys)?;
            desktop::unset(&mut local, &keys)?;
            write(ctx, &local)
        }
    }
}

/// local.toml and the two files rendered from it, in one transaction, then
/// the reloads.
fn write(ctx: &Ctx, local: &LocalToml) -> Result<ExitCode> {
    let text = local.render();
    let profile = match shell::active(&ctx.sys)? {
        Some(name) => shell::try_read(&ctx.sys, &name)?,
        None => None,
    };
    let lock = desktop::lock_cmd(profile.as_ref(), &Vars::from_sys(&ctx.sys)?);
    let fragments = Fragments::render(&LocalToml::parse(&text)?, &lock)?;
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("desktop");
    txn.push(WriteFile::new(local_toml::loc()?, text, 0o644));
    txn.extend(fragments.files());
    txn.extend(fragments.reloads(&ctx.sys, true)?);
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("desktop settings applied");
    }
    Ok(ExitCode::SUCCESS)
}

/// The settings that are set; the shell's Input and Power pages read the
/// JSON.
fn show(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let settings = Settings::read(&LocalToml::read(&ctx.sys)?)?;
    let mut out = std::io::stdout().lock();
    if json {
        writeln!(out, "{}", serde_json::to_string_pretty(&settings.to_json())?)?;
        return Ok(ExitCode::SUCCESS);
    }
    for (key, v) in settings.iter() {
        match v.as_str() {
            Some(s) => writeln!(out, "{key} = {s}")?,
            None => writeln!(out, "{key} = {v}")?,
        }
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    fn state(s: &Sandbox, rel: &str) -> Option<String> {
        s.read(&s.home().join(".local/state/othala").join(rel))
    }

    fn set(s: &Sandbox, pairs: &[&str]) -> Result<ExitCode> {
        let pairs = pairs.iter().map(|p| (*p).to_owned()).collect();
        run(&s.ctx("othala desktop set"), Some(DesktopCmd::Set { pairs }))
    }

    fn astral_with_lock(s: &Sandbox) {
        s.put(
            &s.shell().join("shells/astral/profile.json"),
            r#"{"name": "astral", "programs": {"lock": "qs ipc -c astral call lock lock"}}"#,
        );
        s.put(&s.home().join(".local/state/othala/shell"), "astral\n");
    }

    #[test]
    fn set_writes_local_toml_and_both_fragments() {
        let s = Sandbox::new();
        astral_with_lock(&s);
        set(&s, &["input.kb_layout", "fr", "idle.lock", "5"]).unwrap();
        let local = s.read(&s.home().join(".config/othala/local.toml")).unwrap();
        assert!(local.contains("[input]\nkb_layout = \"fr\"\n") && local.contains("[idle]\nlock = 5\n"), "{local}");
        assert!(state(&s, "generated/hypr-input.lua").unwrap().contains("kb_layout = \"fr\","));
        let idle = state(&s, "generated/hypridle.conf").unwrap();
        assert!(idle.contains("lock_cmd = qs ipc -c astral call lock lock\n"), "{idle}");
        assert!(idle.contains("timeout = 300\n"), "{idle}");

        run(&s.ctx("othala desktop unset"), Some(DesktopCmd::Unset { keys: vec!["idle.lock".into()] })).unwrap();
        assert!(!state(&s, "generated/hypridle.conf").unwrap().contains("listener"));
        assert!(!s.read(&s.home().join(".config/othala/local.toml")).unwrap().contains("idle"));
    }

    #[test]
    fn a_refused_set_writes_nothing() {
        let s = Sandbox::new();
        assert!(set(&s, &["input.sensitivity", "7"]).is_err());
        assert!(state(&s, "generated/hypr-input.lua").is_none());
        assert!(s.read(&s.home().join(".config/othala/local.toml")).is_none());
    }

    #[test]
    fn reloads_follow_the_files_that_changed_and_a_running_hyprland() {
        let mut s = Sandbox::new();
        set(&s, &["input.kb_layout", "fr"]).unwrap();
        assert!(s.commands().is_empty(), "{:?}", s.commands());

        s.sys.paths.session.hyprland = true;
        set(&s, &["input.kb_layout", "de"]).unwrap();
        let cmds = s.commands();
        assert!(cmds.iter().any(|c| c.starts_with("hyprctl reload")), "{cmds:?}");
        assert!(!cmds.iter().any(|c| c.contains("hypridle")), "idle.conf did not change: {cmds:?}");

        set(&s, &["idle.screen_off", "10"]).unwrap();
        let cmds = s.commands();
        let conf = s.home().join(".local/state/othala/generated/hypridle.conf");
        assert!(cmds.contains(&"pkill -x hypridle".to_owned()), "{cmds:?}");
        assert!(cmds.contains(&format!("setsid -f hypridle -c {}", conf.display())), "{cmds:?}");

        let before = s.commands().len();
        set(&s, &["idle.screen_off", "10"]).unwrap();
        assert_eq!(s.commands().len(), before, "same values, no reload");
    }
}
