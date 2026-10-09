//! `othala snapshot <cmd…>`: a snapper pre/post pair around a command.
//!
//! Not a transaction: the command is the user's, and the pair *is* the way
//! back. What matters is that the post snapshot is taken whatever the
//! command did, and that the command's status, never snapper's, is what
//! othala exits with.

use std::ffi::OsString;

use anyhow::{Result, anyhow};

use crate::error::hinted;
use crate::paths;
use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Sys};

/// snap-pac truncates descriptions at 72 characters, and snapper's own
/// listing is no wider; the same limit keeps the pair's lines aligned.
const DESCRIPTION_MAX: usize = 72;

pub fn config() -> String {
    paths::var("OTHALA_SNAPPER_CONFIG").unwrap_or_else(|| "root".into())
}

pub fn describe(argv: &[OsString]) -> String {
    let joined = argv.iter().map(|a| a.to_string_lossy()).collect::<Vec<_>>().join(" ");
    joined.chars().take(DESCRIPTION_MAX).collect()
}

/// `--cleanup-algorithm number` puts the pair under `NUMBER_LIMIT`, so
/// snapper-cleanup.timer can expire it; without it a pair is kept forever.
fn create(config: &str, pre: Option<&str>, description: &str) -> Cmd {
    let c = Cmd::new("snapper").privileged().stdin(Stdin::Inherit).args(["--config", config, "create", "--type"]);
    let c = match pre {
        None => c.args(["pre", "--cleanup-algorithm", "number"]),
        Some(n) => c.args(["post", "--cleanup-algorithm", "number", "--pre-number", n]),
    };
    c.args(["--print-number", "--description", description])
}

fn user_cmd(argv: &[OsString]) -> Result<Cmd> {
    let (first, rest) = argv.split_first().ok_or_else(|| anyhow!("no command"))?;
    let program = first.to_str().ok_or_else(|| anyhow!("the command's name is not UTF-8"))?;
    Ok(Cmd::new(program).args(rest).user_command().stdin(Stdin::Inherit).output(Output::Inherit))
}

/// Run `argv` between a pre and a post snapshot, and return its status.
pub fn run(sys: &Sys, dry_run: bool, argv: &[OsString]) -> Result<i32> {
    if argv.is_empty() {
        return Err(crate::error::user("othala snapshot needs a command: othala snapshot make install"));
    }
    if !sys.run.has("snapper") {
        return Err(hinted("snapper is not installed", "install it with othala sync pkg"));
    }
    let config = config();
    let desc = describe(argv);
    let cmd = user_cmd(argv)?;

    // A dry run cannot get a number out of snapper, so the pair is described
    // with the placeholder --pre-number would receive.
    if dry_run {
        tracing::info!("would run: {}", create(&config, None, &desc).display());
        tracing::info!("would run: {}", cmd.display());
        tracing::info!("would run: {}", create(&config, Some("<pre>"), &desc).display());
        return Ok(0);
    }

    let pre = match sys.run.run(&create(&config, None, &desc).output(Output::Capture)) {
        Ok(o) if o.ok() => o.stdout_str().trim().to_owned(),
        _ => {
            return Err(crate::error::user(format!(
                "snapper could not create the pre snapshot; snapper -c {config} list"
            )));
        }
    };
    if pre.is_empty() {
        return Err(crate::error::user("snapper created the pre snapshot but printed no number"));
    }
    tracing::info!("pre snapshot {pre}: {desc}");

    let status = match sys.run.run(&cmd) {
        Ok(o) => o.status(),
        Err(e) => {
            tracing::error!("{e:#}");
            127
        }
    };

    // Taken whether the command worked or not: a failed command is exactly
    // when `snapper status pre..post` matters. The number is asked for, not
    // computed, since snap-pac or the timeline can take one in between.
    match sys.run.run(&create(&config, Some(&pre), &desc).output(Output::Capture)) {
        Ok(o) if o.ok() => {
            let post = o.stdout_str().trim().to_owned();
            if post.is_empty() {
                tracing::info!("post snapshot taken; snapper -c {config} list");
            } else {
                tracing::info!("post snapshot {post}; snapper -c {config} status {pre}..{post}");
            }
        }
        _ => tracing::warn!("the post snapshot failed; check snapper -c {config} list"),
    }
    if status != 0 {
        tracing::warn!("the command exited {status}; the pair above is what changed before it did");
    }
    Ok(status)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    fn argv(s: &[&str]) -> Vec<OsString> {
        s.iter().map(OsString::from).collect()
    }

    #[test]
    fn the_pair_brackets_the_command_and_its_status_passes_through() {
        let s = Sandbox::new();
        s.fake.once("sudo snapper --config root create --type pre", FakeRunner::stdout(0, "41\n"));
        s.fake.once("sudo snapper --config root create --type post", FakeRunner::stdout(0, "43\n"));
        s.fake.on("make", FakeRunner::fail(2, ""));
        assert_eq!(run(&s.sys, false, &argv(&["make", "install"])).unwrap(), 2);
        assert_eq!(
            s.commands(),
            [
                "sudo snapper --config root create --type pre --cleanup-algorithm number --print-number --description 'make install'",
                "make install",
                "sudo snapper --config root create --type post --cleanup-algorithm number --pre-number 41 --print-number --description 'make install'",
            ]
        );
    }

    #[test]
    fn a_failed_post_snapshot_does_not_change_the_status() {
        let s = Sandbox::new();
        s.fake.once("sudo snapper --config root create --type pre", FakeRunner::stdout(0, "7\n"));
        s.fake.once("sudo snapper --config root create --type post", FakeRunner::fail(1, "boom"));
        assert_eq!(run(&s.sys, false, &argv(&["true"])).unwrap(), 0);
    }

    #[test]
    fn no_pre_number_stops_before_the_command() {
        let s = Sandbox::new();
        s.fake.once("sudo snapper", FakeRunner::stdout(0, ""));
        assert!(run(&s.sys, false, &argv(&["make"])).is_err());
        assert_eq!(s.commands().len(), 1);
    }

    #[test]
    fn a_dry_run_runs_nothing() {
        let s = Sandbox::new();
        assert_eq!(run(&s.sys, true, &argv(&["make"])).unwrap(), 0);
        assert!(s.commands().is_empty());
    }

    #[test]
    fn descriptions_are_cut_at_72() {
        let long = "x".repeat(100);
        assert_eq!(describe(&argv(&["echo", &long])).chars().count(), 72);
    }
}
