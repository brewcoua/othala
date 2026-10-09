//! Running other programs.
//!
//! A [`Cmd`] is a program and its arguments, never a string for a shell. It
//! runs with a cleared environment plus an allowlist and whatever the caller
//! adds on purpose; its output is captured up to a cap; it can be given a
//! timeout. `sudo` is a property of the command ([`Cmd::privileged`]), which
//! becomes `sudo -- /abs/program args…` — no `-E`, so nothing from our
//! environment crosses into root's.
//!
//! Everything goes through the [`Runner`] trait so tests can script and
//! record commands with [`FakeRunner`].
#![allow(clippy::disallowed_methods, clippy::disallowed_types)]

use std::collections::VecDeque;
use std::ffi::{OsStr, OsString};
use std::fmt;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Mutex, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

use anyhow::{Context, Result, anyhow};

/// Captured output is truncated past this many bytes per stream.
pub const OUTPUT_CAP: usize = 1 << 20;

/// Variables a child inherits from our environment. Everything else is
/// dropped unless the command sets it.
const ENV_ALLOW: &[&str] = &[
    "HOME",
    "PATH",
    "USER",
    "LOGNAME",
    "SHELL",
    "LANG",
    "LANGUAGE",
    "TERM",
    "COLORTERM",
    "NO_COLOR",
    "TZ",
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "HYPRLAND_INSTANCE_SIGNATURE",
    "DBUS_SESSION_BUS_ADDRESS",
    "SSH_AUTH_SOCK",
    "GNUPGHOME",
    "TMUX",
    "TMUX_TMPDIR",
    "EDITOR",
    "VISUAL",
    "SUDO_ASKPASS",
    "GIT_SSH_COMMAND",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
];
const ENV_ALLOW_PREFIX: &[&str] = &["LC_", "XDG_", "OTHALA_"];

/// Leave now, skipping destructors. Only for the third Ctrl-C and `main`.
pub fn exit_now(code: i32) -> ! {
    std::process::exit(code)
}

fn allowed(name: &str) -> bool {
    ENV_ALLOW.contains(&name) || ENV_ALLOW_PREFIX.iter().any(|p| name.starts_with(p))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Stdin {
    /// `/dev/null`: the default, so nothing ever waits on a keyboard by accident.
    #[default]
    Null,
    /// Ours: for pacman, sudo's password prompt and the like.
    Inherit,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Output {
    /// Capture stdout and stderr.
    #[default]
    Capture,
    /// Let them through to the terminal (package builds, pacman).
    Inherit,
    /// Throw them away.
    Null,
}

#[derive(Clone, Debug, Default)]
pub struct Cmd {
    pub program: String,
    pub args: Vec<OsString>,
    pub env: Vec<(String, OsString)>,
    pub cwd: Option<PathBuf>,
    pub stdin: Stdin,
    pub output: Output,
    pub privileged: bool,
    pub timeout: Option<Duration>,
    /// Start in its own session and do not wait: a long-running service.
    pub detach: bool,
    /// The user's own command (`othala snapshot make install`): it keeps
    /// our whole environment, and a relative program is taken from the
    /// working directory, as a shell would.
    pub user: bool,
}

impl Cmd {
    pub fn new(program: impl Into<String>) -> Self {
        Self { program: program.into(), ..Self::default() }
    }

    #[must_use]
    pub fn arg(mut self, a: impl AsRef<OsStr>) -> Self {
        self.args.push(a.as_ref().to_owned());
        self
    }

    #[must_use]
    pub fn args<I, S>(mut self, it: I) -> Self
    where
        I: IntoIterator<Item = S>,
        S: AsRef<OsStr>,
    {
        self.args.extend(it.into_iter().map(|s| s.as_ref().to_owned()));
        self
    }

    #[must_use]
    pub fn env(mut self, k: impl Into<String>, v: impl AsRef<OsStr>) -> Self {
        self.env.push((k.into(), v.as_ref().to_owned()));
        self
    }

    #[must_use]
    pub fn cwd(mut self, p: impl Into<PathBuf>) -> Self {
        self.cwd = Some(p.into());
        self
    }

    #[must_use]
    pub fn stdin(mut self, s: Stdin) -> Self {
        self.stdin = s;
        self
    }

    #[must_use]
    pub fn output(mut self, o: Output) -> Self {
        self.output = o;
        self
    }

    /// Run as root through `sudo --`.
    #[must_use]
    pub fn privileged(mut self) -> Self {
        self.privileged = true;
        self
    }

    #[must_use]
    pub fn timeout(mut self, d: Duration) -> Self {
        self.timeout = Some(d);
        self
    }

    #[must_use]
    pub fn detach(mut self) -> Self {
        self.detach = true;
        self
    }

    /// The user's own command: see [`Cmd::user`].
    #[must_use]
    pub fn user_command(mut self) -> Self {
        self.user = true;
        self
    }

    /// The command line as a person would type it, for logs and dry runs.
    pub fn display(&self) -> String {
        let mut parts = Vec::new();
        if self.privileged {
            parts.push("sudo".to_owned());
        }
        parts.push(quote(&self.program));
        parts.extend(self.args.iter().map(|a| quote(&a.to_string_lossy())));
        parts.join(" ")
    }
}

impl fmt::Display for Cmd {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.display())
    }
}

/// POSIX shell quoting, for display and for the rare generated file that
/// another program hands to a shell (the Hyprland exec line).
pub fn quote(s: &str) -> String {
    if !s.is_empty() && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_./=:,+@%^".contains(&b)) {
        return s.to_owned();
    }
    format!("'{}'", s.replace('\'', r"'\''"))
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Out {
    /// The exit code; `None` when killed by a signal or detached.
    pub code: Option<i32>,
    /// The signal that killed it, if one did.
    pub signal: Option<i32>,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

impl Out {
    pub fn ok(&self) -> bool {
        self.code == Some(0)
    }

    /// The status a shell would report: the exit code, or 128 plus the
    /// signal that killed it.
    pub fn status(&self) -> i32 {
        self.code.or_else(|| self.signal.map(|s| 128 + s)).unwrap_or(1)
    }

    pub fn stdout_str(&self) -> String {
        String::from_utf8_lossy(&self.stdout).into_owned()
    }

    /// The first non-empty line of stderr, for error messages.
    pub fn stderr_line(&self) -> String {
        String::from_utf8_lossy(&self.stderr).lines().map(str::trim).find(|l| !l.is_empty()).unwrap_or("").to_owned()
    }
}

pub trait Runner: Send + Sync {
    /// Run to completion (or detach). An `Err` means the program could not
    /// be started or timed out; a non-zero exit is an `Ok` with that code.
    fn run(&self, cmd: &Cmd) -> Result<Out>;

    /// Whether `program` is on PATH.
    fn has(&self, program: &str) -> bool;

    /// Replace this process with `cmd`, keeping our whole environment plus
    /// what the command adds: `update` handing over to the binary it just
    /// installed. Returns only when that could not be done.
    fn exec(&self, cmd: &Cmd) -> anyhow::Error;

    /// Run, and fail with the program's own complaint on a non-zero exit.
    fn check(&self, cmd: &Cmd) -> Result<Out> {
        let out = self.run(cmd)?;
        if out.ok() {
            return Ok(out);
        }
        let why = out.stderr_line();
        let code = out.code.map_or_else(|| "a signal".to_owned(), |c| format!("status {c}"));
        if why.is_empty() {
            Err(anyhow!("{} failed with {code}", cmd.display()))
        } else {
            Err(anyhow!("{} failed with {code}: {why}", cmd.display()))
        }
    }

    /// Run and return stdout, trimmed, on success.
    fn stdout(&self, cmd: &Cmd) -> Result<String> {
        Ok(self.check(cmd)?.stdout_str().trim_end().to_owned())
    }
}

/// The running binary, resolved through symlinks (`oth` → `othala`).
pub fn current_exe() -> Result<PathBuf> {
    let p = std::env::current_exe().context("finding the running othala")?;
    std::fs::canonicalize(&p).with_context(|| format!("resolving {}", p.display()))
}

/// Runs real processes.
pub struct RealRunner {
    /// Whether we are root already, so `privileged` needs no sudo.
    is_root: bool,
}

impl RealRunner {
    pub fn new() -> Self {
        Self { is_root: rustix::process::getuid().is_root() }
    }

    fn resolve(program: &str, user: bool) -> Result<PathBuf> {
        if program.contains('/') {
            let p = Path::new(program);
            if user {
                return std::path::absolute(p).with_context(|| format!("resolving {program}"));
            }
            if !p.is_absolute() {
                return Err(anyhow!("refusing a relative program path: {program}"));
            }
            return Ok(p.to_path_buf());
        }
        which::which(program).with_context(|| format!("{program} is not installed (not found on PATH)"))
    }
}

impl Default for RealRunner {
    fn default() -> Self {
        Self::new()
    }
}

impl Runner for RealRunner {
    fn has(&self, program: &str) -> bool {
        Self::resolve(program, false).is_ok()
    }

    fn exec(&self, cmd: &Cmd) -> anyhow::Error {
        let program = match Self::resolve(&cmd.program, false) {
            Ok(p) => p,
            Err(e) => return e,
        };
        let mut c = Command::new(&program);
        c.args(&cmd.args);
        for (k, v) in &cmd.env {
            c.env(k, v);
        }
        if let Some(d) = &cmd.cwd {
            c.current_dir(d);
        }
        tracing::debug!("exec: {}", cmd.display());
        let e = std::os::unix::process::CommandExt::exec(&mut c);
        anyhow!(e).context(format!("starting {}", cmd.display()))
    }

    fn run(&self, cmd: &Cmd) -> Result<Out> {
        let program = Self::resolve(&cmd.program, cmd.user)?;
        let mut c = if cmd.privileged && !self.is_root {
            let sudo = Self::resolve("sudo", false).context("this needs root, and sudo is not installed")?;
            let mut c = Command::new(sudo);
            c.arg("--").arg(&program);
            c
        } else {
            Command::new(&program)
        };
        c.args(&cmd.args);
        if !cmd.user {
            c.env_clear();
            for (k, v) in std::env::vars_os() {
                if let Some(k) = k.to_str()
                    && allowed(k)
                {
                    c.env(k, v);
                }
            }
        }
        for (k, v) in &cmd.env {
            c.env(k, v);
        }
        if let Some(d) = &cmd.cwd {
            c.current_dir(d);
        }
        c.stdin(match cmd.stdin {
            Stdin::Null => Stdio::null(),
            Stdin::Inherit => Stdio::inherit(),
        });
        let (so, se) = match (cmd.detach, cmd.output) {
            (true, _) | (_, Output::Null) => (Stdio::null(), Stdio::null()),
            (_, Output::Inherit) => (Stdio::inherit(), Stdio::inherit()),
            (_, Output::Capture) => (Stdio::piped(), Stdio::piped()),
        };
        c.stdout(so).stderr(se);
        if cmd.detach {
            std::os::unix::process::CommandExt::process_group(&mut c, 0);
        }
        tracing::debug!("run: {}", cmd.display());
        let mut child = c.spawn().with_context(|| format!("starting {}", cmd.display()))?;
        if cmd.detach {
            // Reap it in the background so it does not linger as a zombie
            // while we run; it outlives us once we exit.
            thread::spawn(move || {
                let _ = child.wait();
            });
            return Ok(Out { code: Some(0), ..Out::default() });
        }
        wait(&mut child, cmd)
    }
}

fn drain(r: Option<impl Read + Send + 'static>) -> thread::JoinHandle<Vec<u8>> {
    thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(r) = r {
            let mut r = r.take(OUTPUT_CAP as u64);
            let _ = r.read_to_end(&mut buf);
            // Keep reading past the cap so the child never blocks on a full pipe.
            let _ = std::io::copy(&mut r.into_inner(), &mut std::io::sink());
        }
        buf
    })
}

fn wait(child: &mut Child, cmd: &Cmd) -> Result<Out> {
    let so = drain(child.stdout.take());
    let se = drain(child.stderr.take());
    let status = match cmd.timeout {
        None => child.wait()?,
        Some(limit) => {
            let start = Instant::now();
            loop {
                if let Some(s) = child.try_wait()? {
                    break s;
                }
                if start.elapsed() >= limit {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(anyhow!("{} timed out after {}s", cmd.display(), limit.as_secs()));
                }
                thread::sleep(Duration::from_millis(20));
            }
        }
    };
    Ok(Out {
        code: status.code(),
        signal: std::os::unix::process::ExitStatusExt::signal(&status),
        stdout: so.join().unwrap_or_default(),
        stderr: se.join().unwrap_or_default(),
    })
}

/// A scripted runner for tests: records every command and answers from a
/// list of (prefix, response) rules; unmatched commands succeed silently.
#[derive(Default)]
pub struct FakeRunner {
    pub log: Mutex<Vec<String>>,
    rules: Mutex<VecDeque<(String, Out, bool)>>,
    pub missing: Mutex<Vec<String>>,
}

impl FakeRunner {
    pub fn new() -> Self {
        Self::default()
    }

    /// Answer commands whose display starts with `prefix` with `out`, every time.
    pub fn on(&self, prefix: &str, out: Out) -> &Self {
        self.rules.lock().unwrap_or_else(PoisonError::into_inner).push_back((prefix.to_owned(), out, false));
        self
    }

    /// Answer the next matching command only.
    pub fn once(&self, prefix: &str, out: Out) -> &Self {
        self.rules.lock().unwrap_or_else(PoisonError::into_inner).push_back((prefix.to_owned(), out, true));
        self
    }

    pub fn stdout(code: i32, s: &str) -> Out {
        Out { code: Some(code), stdout: s.as_bytes().to_vec(), ..Out::default() }
    }

    pub fn fail(code: i32, err: &str) -> Out {
        Out { code: Some(code), stderr: err.as_bytes().to_vec(), ..Out::default() }
    }

    pub fn commands(&self) -> Vec<String> {
        self.log.lock().unwrap_or_else(PoisonError::into_inner).clone()
    }
}

impl Runner for FakeRunner {
    fn has(&self, program: &str) -> bool {
        !self.missing.lock().unwrap_or_else(PoisonError::into_inner).iter().any(|m| m == program)
    }

    /// Recorded as `exec <command>`; the test goes on, so it returns the
    /// error a failed exec would.
    fn exec(&self, cmd: &Cmd) -> anyhow::Error {
        self.log.lock().unwrap_or_else(PoisonError::into_inner).push(format!("exec {}", cmd.display()));
        anyhow!("exec is not run in tests")
    }

    fn run(&self, cmd: &Cmd) -> Result<Out> {
        let line = cmd.display();
        self.log.lock().unwrap_or_else(PoisonError::into_inner).push(line.clone());
        if !self.has(&cmd.program) {
            return Err(anyhow!("{} is not installed (not found on PATH)", cmd.program));
        }
        let mut rules = self.rules.lock().unwrap_or_else(PoisonError::into_inner);
        let hit = rules.iter().position(|(p, _, _)| line.starts_with(p.as_str()));
        match hit {
            Some(i) => {
                let out = rules[i].1.clone();
                if rules[i].2 {
                    rules.remove(i);
                }
                Ok(out)
            }
            None => Ok(Out { code: Some(0), ..Out::default() }),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quoting() {
        assert_eq!(quote("plain-arg"), "plain-arg");
        assert_eq!(quote("two words"), "'two words'");
        assert_eq!(quote("it's"), r"'it'\''s'");
        assert_eq!(quote(""), "''");
        assert_eq!(quote("$(rm -rf ~)"), "'$(rm -rf ~)'");
    }

    #[test]
    fn display_shows_sudo() {
        let c = Cmd::new("pacman").args(["-S", "--needed", "git"]).privileged();
        assert_eq!(c.display(), "sudo pacman -S --needed git");
    }

    #[test]
    fn env_is_allowlisted() {
        assert!(allowed("XDG_RUNTIME_DIR"));
        assert!(allowed("LC_ALL"));
        assert!(!allowed("LD_PRELOAD"));
        assert!(!allowed("BASH_ENV"));
    }

    #[test]
    fn real_runner_clears_env_and_captures() {
        let r = RealRunner::new();
        let out = r.check(&Cmd::new("env").env("OTHALA_PROBE", "1")).unwrap();
        let s = out.stdout_str();
        assert!(s.contains("OTHALA_PROBE=1"));
        assert!(!s.contains("LD_PRELOAD="));
    }

    #[test]
    fn real_runner_times_out() {
        let r = RealRunner::new();
        let err = r.run(&Cmd::new("sleep").arg("5").timeout(Duration::from_millis(100))).unwrap_err();
        assert!(err.to_string().contains("timed out"));
    }

    #[test]
    fn real_runner_reports_failure_with_stderr() {
        let r = RealRunner::new();
        let err = r.check(&Cmd::new("ls").arg("/definitely/not/here")).unwrap_err();
        assert!(err.to_string().contains("ls /definitely/not/here failed with status"));
    }

    #[test]
    fn relative_programs_are_refused() {
        let r = RealRunner::new();
        assert!(r.run(&Cmd::new("./evil")).is_err());
    }

    #[test]
    fn a_signal_is_reported_as_a_shell_would() {
        let r = RealRunner::new();
        let out = r.run(&Cmd::new("sh").args(["-c", "kill -TERM $$"])).unwrap();
        assert_eq!((out.code, out.signal, out.status()), (None, Some(15), 143));
        let out = r.run(&Cmd::new("sh").args(["-c", "exit 3"])).unwrap();
        assert_eq!(out.status(), 3);
    }

    #[test]
    fn a_user_command_keeps_the_environment() {
        let r = RealRunner::new();
        let out = r.check(&Cmd::new("env").user_command()).unwrap();
        assert!(out.stdout_str().contains("CARGO_PKG_NAME="));
    }

    #[test]
    fn fake_runner_scripts_and_records() {
        let f = FakeRunner::new();
        f.once("pacman -Q", FakeRunner::fail(1, "error: package 'x' was not found"));
        assert!(!f.run(&Cmd::new("pacman").args(["-Q", "x"])).unwrap().ok());
        assert!(f.run(&Cmd::new("pacman").args(["-Q", "x"])).unwrap().ok());
        assert_eq!(f.commands(), ["pacman -Q x", "pacman -Q x"]);
    }
}
