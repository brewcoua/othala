//! Picking out what the eye looks for in a message, in colour mode only.
//!
//! The same rules `log_highlight` applied with sed, in the same order: the
//! config repo SPECS.md and docs/ references dimmed as asides, the paths underlined, the
//! subject before the first colon in bold, counts ("12 file(s)") in magenta,
//! and the package to install and the command to run in cyan. Each span
//! closes only its own attribute, so a path inside a command keeps the
//! command's colour.

use std::sync::LazyLock;

use regex::Regex;

struct Rule {
    re: Regex,
    rep: &'static str,
}

#[allow(clippy::expect_used)] // the patterns are constants; a typo fails every test
static RULES: LazyLock<Vec<Rule>> = LazyLock::new(|| {
    let r = |p: &str, rep: &'static str| Rule { re: Regex::new(p).expect("highlight pattern"), rep };
    vec![
        r(r"((config repo )?SPECS\.md §[0-9.]+|docs/[0-9a-z-]+\.md( §[0-9.]+)?)", "\x1b[2m${1}\x1b[22m"),
        r(r"(^|[ (=])((~|/)[^ ;,)]*)", "${1}\x1b[4m${2}\x1b[24m"),
        r(r"^([A-Za-z0-9._-]+):( |$)", "\x1b[1m${1}\x1b[22m:${2}"),
        r(r"(^|[ (])([0-9]+ [a-z-]+(\([a-z]+\))?)", "${1}\x1b[35m${2}\x1b[39m"),
        r(r"(; install )([^ ;,()]+)", "${1}\x1b[36m${2}\x1b[39m"),
        r(r"(run |\()((sudo [^ ;,()]+|othala|oth|snapper)( [^ ;,()]+)+)", "${1}\x1b[36m${2}\x1b[39m"),
    ]
});

/// `msg` with `home` shortened to `~` and its parts highlighted.
pub fn highlight(msg: &str, home: &str) -> String {
    let mut s = if home.len() > 1 { msg.replace(&format!("{home}/"), "~/") } else { msg.to_owned() };
    for rule in RULES.iter() {
        // regex's first-match-only `^` rule mirrors sed's without /g.
        s = if rule.re.as_str().starts_with('^') && !rule.re.as_str().starts_with("^|") {
            rule.re.replace(&s, rule.rep).into_owned()
        } else {
            rule.re.replace_all(&s, rule.rep).into_owned()
        };
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn highlights_like_the_bash_did() {
        let s = highlight("foot: wrote /home/u/.config/foot/foot.ini; run othala theme use x", "/home/u");
        insta::assert_snapshot!(s.replace('\x1b', "⎋"), @"⎋[1mfoot⎋[22m: wrote ⎋[4m~/.config/foot/foot.ini⎋[24m; run ⎋[36mothala theme use x⎋[39m");
    }

    #[test]
    fn counts_and_specs() {
        let s = highlight("linked 12 file(s), see config repo SPECS.md §2.1", "/h");
        assert!(s.contains("\x1b[35m12 file(s)\x1b[39m"));
        assert!(s.contains("\x1b[2mconfig repo SPECS.md §2.1\x1b[22m"));
    }
}
