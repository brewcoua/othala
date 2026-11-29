//! An op that fails on demand, for testing what the transaction does around
//! a failure.

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::Sys;
use crate::txn::op::{Action, Precheck, Reversibility, Stash, Undo};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum Fail {
    #[default]
    Never,
    Precheck,
    Apply,
    Verify,
    Revert,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Fault {
    pub fail: Fail,
    pub reversibility: Option<Reversibility>,
}

impl Action for Fault {
    fn describe(&self, _: &Sys) -> String {
        format!("fault ({:?})", self.fail).to_lowercase()
    }

    fn reversibility(&self) -> Reversibility {
        self.reversibility.clone().unwrap_or(Reversibility::Full)
    }

    fn precheck(&self, _: &Sys) -> Result<Precheck> {
        Ok(if self.fail == Fail::Precheck { Precheck::blocked("told to block") } else { Precheck::Ready })
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, _: &Sys, _: &Undo) -> Result<Option<String>> {
        if self.fail == Fail::Apply {
            bail!("told to fail");
        }
        Ok(None)
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        if self.fail == Fail::Verify {
            bail!("told to fail verification");
        }
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        if self.fail == Fail::Revert {
            bail!("told to fail the revert");
        }
        Ok(())
    }
}
