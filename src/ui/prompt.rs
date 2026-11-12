//! Asking questions, only of a person.
//!
//! Prompts appear only when stdin and stderr are both terminals and neither
//! `--no-input` nor `CI` says otherwise. Anywhere else a question with a
//! default takes it, and a destructive confirmation fails with a hint to pass
//! `--yes` — a script must say what it wants rather than hang on a prompt.

use std::io::IsTerminal;

use anyhow::Result;

use crate::error::hinted;

#[derive(Clone, Copy, Debug)]
pub struct Prompter {
    interactive: bool,
    yes: bool,
}

impl Prompter {
    pub fn new(no_input: bool, yes: bool) -> Self {
        let interactive =
            !no_input && !crate::paths::flag("CI") && std::io::stdin().is_terminal() && std::io::stderr().is_terminal();
        Self { interactive, yes }
    }

    pub fn non_interactive(yes: bool) -> Self {
        Self { interactive: false, yes }
    }

    pub fn is_interactive(&self) -> bool {
        self.interactive
    }

    pub fn assume_yes(&self) -> bool {
        self.yes
    }

    /// Confirm something that cannot be taken back. `--yes` answers it;
    /// without a terminal and without `--yes`, it is refused.
    pub fn confirm_destructive(&self, question: &str) -> Result<bool> {
        if self.yes {
            return Ok(true);
        }
        if !self.interactive {
            return Err(hinted(format!("{question} needs confirmation"), "pass --yes to confirm without a prompt"));
        }
        Ok(inquire::Confirm::new(question).with_default(false).prompt()?)
    }

    /// A question about going on without a check that was promised. `--yes`
    /// does not answer it, the default is no, and without a terminal it is
    /// refused.
    pub fn confirm_unchecked(&self, question: &str) -> Result<bool> {
        if !self.interactive {
            return Err(hinted(format!("{question} needs an answer"), "run again in a terminal to answer it"));
        }
        Ok(inquire::Confirm::new(question).with_default(false).prompt()?)
    }

    /// A yes/no question with a default taken when nobody is there to answer.
    pub fn confirm(&self, question: &str, default: bool) -> Result<bool> {
        if self.yes {
            return Ok(true);
        }
        if !self.interactive {
            return Ok(default);
        }
        Ok(inquire::Confirm::new(question).with_default(default).prompt()?)
    }

    /// Pick one of `options`; `default` is an index into it, taken when
    /// nobody is there to answer.
    pub fn select(&self, question: &str, options: Vec<String>, default: usize) -> Result<String> {
        if !self.interactive || self.yes {
            return options.get(default).cloned().ok_or_else(|| anyhow::anyhow!("{question}: nothing to choose from"));
        }
        Ok(inquire::Select::new(question, options).with_starting_cursor(default).prompt()?)
    }

    /// Pick any of `options`; `defaults` are indices ticked at the start,
    /// and what is taken when nobody is there to answer. Returns the chosen
    /// indices, ascending.
    pub fn multi_select(&self, question: &str, options: Vec<String>, defaults: &[usize]) -> Result<Vec<usize>> {
        if !self.interactive || self.yes {
            return Ok(defaults.to_vec());
        }
        let picked = inquire::MultiSelect::new(question, options).with_default(defaults).raw_prompt()?;
        Ok(picked.into_iter().map(|o| o.index).collect())
    }
}
