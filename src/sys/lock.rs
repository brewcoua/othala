//! One othala at a time.
//!
//! Every command that changes something holds an exclusive `flock` on
//! `$XDG_STATE_HOME/othala/othala.lock` for as long as it runs. The theme
//! switcher and a `theme use` typed by hand used to be able to interleave their
//! writes; now the second waits, and gives up after a timeout with a message
//! rather than hanging.
#![allow(clippy::disallowed_methods, clippy::disallowed_types)]

use std::fs::OpenOptions;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;
use std::thread;
use std::time::{Duration, Instant};

use anyhow::{Context, Result};
use rustix::fs::{FlockOperation, flock};

use crate::error::hinted;

/// Released when dropped: closing the descriptor drops the lock.
pub struct Lock {
    _file: std::fs::File,
}

impl Lock {
    pub fn acquire(state_dir: &Path, wait: Duration) -> Result<Self> {
        let mut b = std::fs::DirBuilder::new();
        std::os::unix::fs::DirBuilderExt::mode(&mut b, 0o700);
        b.recursive(true).create(state_dir).with_context(|| format!("creating {}", state_dir.display()))?;
        let path = state_dir.join("othala.lock");
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .mode(0o600)
            .custom_flags(rustix::fs::OFlags::NOFOLLOW.bits().cast_signed())
            .open(&path)
            .with_context(|| format!("opening {}", path.display()))?;
        let start = Instant::now();
        let mut told = false;
        loop {
            match flock(&file, FlockOperation::NonBlockingLockExclusive) {
                Ok(()) => return Ok(Self { _file: file }),
                Err(rustix::io::Errno::WOULDBLOCK) => {
                    if start.elapsed() >= wait {
                        return Err(hinted(
                            format!("another othala is still running after {}s", wait.as_secs()),
                            "wait for it to finish, or find it with: pgrep -a othala",
                        ));
                    }
                    if !told {
                        tracing::info!("waiting for another othala to finish");
                        told = true;
                    }
                    thread::sleep(Duration::from_millis(100));
                }
                Err(e) => return Err(e).with_context(|| format!("locking {}", path.display())),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn second_lock_waits_then_fails() {
        let t = tempfile::tempdir().unwrap();
        let first = Lock::acquire(t.path(), Duration::from_secs(1)).unwrap();
        let err = Lock::acquire(t.path(), Duration::from_millis(200)).err().unwrap();
        assert!(err.to_string().contains("another othala"));
        drop(first);
        Lock::acquire(t.path(), Duration::from_millis(200)).unwrap();
    }
}
