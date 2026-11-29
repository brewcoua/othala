//! Downloads.
//!
//! https only, redirects included; a timeout on every request; a byte cap on
//! every body. Files stream into a temporary beside their destination while
//! being hashed and are renamed into place only once the hash is accepted, so
//! an interrupted or tampered download never replaces anything.

use std::io::Read;
use std::time::Duration;

use anyhow::{Context, Result, anyhow};

use super::fs::{Digest256, Fs, sha256_hex};
use super::path::Loc;

const USER_AGENT: &str = concat!("othala/", env!("CARGO_PKG_VERSION"));

fn agent(timeout: Duration) -> ureq::Agent {
    ureq::Agent::config_builder()
        .https_only(true)
        .max_redirects(5)
        .timeout_global(Some(timeout))
        .user_agent(USER_AGENT)
        .build()
        .new_agent()
}

fn check_url(url: &str) -> Result<()> {
    if !url.starts_with("https://") {
        return Err(anyhow!("refusing a non-https URL: {url}"));
    }
    Ok(())
}

/// A small body, in memory: API responses, checksum lists, signatures.
pub fn get(url: &str, cap: u64, timeout: Duration) -> Result<Vec<u8>> {
    check_url(url)?;
    #[cfg(test)]
    if let Some(body) = fake::lookup(url)? {
        return if body.len() as u64 > cap {
            Err(anyhow!("{url} is larger than the {cap} bytes allowed"))
        } else {
            Ok(body)
        };
    }
    let mut resp = agent(timeout).get(url).call().with_context(|| format!("fetching {url}"))?;
    let mut buf = Vec::new();
    resp.body_mut().as_reader().take(cap + 1).read_to_end(&mut buf).with_context(|| format!("reading {url}"))?;
    if buf.len() as u64 > cap {
        return Err(anyhow!("{url} is larger than the {cap} bytes allowed"));
    }
    Ok(buf)
}

/// What a download must turn out to be.
pub struct Expect<'a> {
    /// Lowercase hex SHA-256, when known in advance.
    pub sha256: Option<&'a str>,
    /// The exact size, when known in advance.
    pub bytes: Option<u64>,
}

/// Download `url` to `dest`, atomically, verifying it against `expect`.
pub fn fetch(
    fs: &Fs,
    url: &str,
    dest: &Loc,
    cap: u64,
    mode: u32,
    expect: &Expect<'_>,
    timeout: Duration,
) -> Result<Digest256> {
    check_url(url)?;
    let accept = |d: &Digest256, n: u64| -> Result<()> {
        if let Some(want) = expect.bytes
            && want != n
        {
            return Err(anyhow!("{url}: got {n} bytes, expected {want}"));
        }
        if let Some(want) = expect.sha256 {
            let got = sha256_hex(d);
            if !got.eq_ignore_ascii_case(want) {
                return Err(anyhow!("{url}: checksum mismatch: got {got}, expected {want}"));
            }
        }
        Ok(())
    };
    #[cfg(test)]
    if let Some(body) = fake::lookup(url)? {
        return fs.write_stream(dest, &mut body.as_slice(), cap, mode, &accept);
    }
    let mut resp = agent(timeout).get(url).call().with_context(|| format!("fetching {url}"))?;
    let mut reader = resp.body_mut().as_reader();
    fs.write_stream(dest, &mut reader, cap, mode, &accept)
}

/// Bodies served from memory in tests, by URL: no test touches the network.
#[cfg(test)]
pub mod fake {
    use std::collections::HashMap;
    use std::sync::{Mutex, PoisonError};

    static BODIES: Mutex<Option<HashMap<String, Vec<u8>>>> = Mutex::new(None);

    /// Answer `url` with `body` for the rest of the test run; tests use URLs
    /// of their own, so they do not clash.
    pub fn serve(url: &str, body: &[u8]) {
        BODIES
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .get_or_insert_default()
            .insert(url.to_owned(), body.to_vec());
    }

    /// The body served for `url`. A `.test` host that serves nothing answers
    /// 404, so a test of a missing file never reaches the network.
    pub(super) fn lookup(url: &str) -> anyhow::Result<Option<Vec<u8>>> {
        let body = BODIES.lock().unwrap_or_else(PoisonError::into_inner).as_ref().and_then(|b| b.get(url).cloned());
        let host = url.strip_prefix("https://").and_then(|r| r.split('/').next()).unwrap_or_default();
        if body.is_none() && host.rsplit_once('.').is_some_and(|(_, tld)| tld == "test") {
            anyhow::bail!("fetching {url}: 404 Not Found");
        }
        Ok(body)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plain_http_is_refused() {
        assert!(get("http://example.com", 10, Duration::from_secs(1)).is_err());
        assert!(get("file:///etc/passwd", 10, Duration::from_secs(1)).is_err());
    }
}
