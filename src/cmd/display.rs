//! `othala display`: the monitor layout, which `KScreen` keeps itself.

use std::process::ExitCode;

use anyhow::{Result, bail};

use crate::cli::{DisplayCmd, ThemeCmd};
use crate::cmd;
use crate::context::Ctx;
use crate::sys::Cmd;
use crate::theme::{self, model::Mode, screens};

pub fn run(ctx: &Ctx, cmd: DisplayCmd) -> Result<ExitCode> {
    let _span = tracing::info_span!("display").entered();
    match cmd {
        DisplayCmd::Primary { output } => {
            let monitors = screens::all(&ctx.sys)?;
            if !monitors.iter().any(|m| m.name == output) {
                let names: Vec<_> = monitors.iter().map(|m| m.name.as_str()).collect();
                bail!("no output named {output}; there are {}", names.join(", "));
            }
            if !ctx.dry_run {
                let arg = format!("output.{output}.priority.1");
                ctx.sys.run.stdout(&Cmd::new("kscreen-doctor").arg(&arg))?;
            }
        }
    }
    // A split wallpaper takes its colours from the primary; follow the new layout.
    if theme::read_state(&ctx.sys).is_some_and(|s| s.wallpaper.mode != Mode::Duplicate) {
        return cmd::theme::run(ctx, Some(ThemeCmd::Reapply));
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    fn plasma(s: &Sandbox) {
        s.fake.on("pgrep -x plasmashell", FakeRunner::stdout(0, "123\n"));
        s.fake.on(
            "kscreen-doctor -j",
            FakeRunner::stdout(0, r#"{"outputs":[{"name":"DP-2","connected":true,"enabled":true,"priority":1,"pos":{"x":0,"y":0},"scale":1,"rotation":1,"currentModeId":"1","size":{"width":1920,"height":1080},"modes":[]}]}"#),
        );
    }

    #[test]
    fn primary_goes_to_kscreen() {
        let s = Sandbox::new();
        plasma(&s);
        run(&s.ctx("othala display primary"), DisplayCmd::Primary { output: "DP-2".into() }).unwrap();
        assert!(s.commands().iter().any(|c| c == "kscreen-doctor output.DP-2.priority.1"), "{:?}", s.commands());
    }

    #[test]
    fn primary_must_be_an_output() {
        let s = Sandbox::new();
        plasma(&s);
        let err = run(&s.ctx("othala display primary"), DisplayCmd::Primary { output: "DP-9".into() }).unwrap_err();
        assert!(format!("{err:#}").contains("no output named DP-9"), "{err:#}");
        assert!(!s.commands().iter().any(|c| c.contains("priority")), "{:?}", s.commands());
    }
}
