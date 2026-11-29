//! Downloads: a wallpaper from its manifest entry.

use std::time::Duration;

use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};

use crate::assets;
use crate::sys::fs::sha256_hex;
use crate::sys::net::{self, Expect};
use crate::sys::{Loc, Sys};
use crate::theme::package_image;
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};
use crate::txn::ops::fs::{missing_dirs, remove_made};

const TIMEOUT: Duration = Duration::from_secs(120);

/// Fetch `url` into the wallpaper package at `dest`, which must hash to `sha256`: the image
/// as `contents/images/<W>x<H>.<ext>`, named once it is downloaded, and `metadata.json`.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Fetch {
    pub id: String,
    pub url: String,
    pub dest: Loc,
    pub ext: String,
    /// The text of `metadata.json`.
    pub metadata: String,
    pub sha256: String,
    pub bytes: u64,
}

/// What a file on disk is, against its manifest entry.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Local {
    Missing,
    Ok,
    Corrupt,
}

pub fn local(sys: &Sys, dest: &Loc, sha256: &str) -> Result<Local> {
    Ok(match sys.fs.sha256(dest)? {
        None => Local::Missing,
        Some(d) if sha256_hex(&d).eq_ignore_ascii_case(sha256) => Local::Ok,
        Some(_) => Local::Corrupt,
    })
}

impl Fetch {
    fn state(&self, sys: &Sys) -> Result<Local> {
        match package_image(sys, &self.dest)? {
            None => Ok(Local::Missing),
            Some(image) => local(sys, &image, &self.sha256),
        }
    }

    fn images(&self) -> Result<Loc> {
        Ok(self.dest.join("contents/images")?)
    }

    fn part(&self) -> Result<Loc> {
        Ok(self.images()?.join(&format!("download.{}", self.ext))?)
    }
}

impl Action for Fetch {
    fn describe(&self, _: &Sys) -> String {
        format!("fetch {} from {}", self.id, self.url)
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.dest)?;
        Ok(match self.state(sys)? {
            Local::Ok => Precheck::AlreadyDone,
            Local::Missing => Precheck::Ready,
            Local::Corrupt => Precheck::blocked(format!(
                "{}: the local file does not match its checksum; delete it and fetch again, or fix the manifest",
                self.id
            )),
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Path { prev: Prev::Absent, made: missing_dirs(sys, &self.part()?)? })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        let images = self.images()?;
        sys.fs.create_dir_all(&images, 0o755)?;
        let part = self.part()?;
        let expect = Expect { sha256: Some(&self.sha256), bytes: Some(self.bytes) };
        net::fetch(&sys.fs, &self.url, &part, self.bytes, 0o644, &expect, TIMEOUT)
            .with_context(|| format!("{}: download failed ({})", self.id, self.url))?;
        let bytes = sys.fs.read(&part)?.with_context(|| format!("{}: the download is gone", self.id))?;
        let name = assets::image_name(&bytes, &self.ext).with_context(|| format!("{}: not an image", self.id))?;
        sys.fs.rename(&part, &images.join(&name)?)?;
        sys.fs.write_atomic(&self.dest.join("metadata.json")?, self.metadata.as_bytes(), 0o644)?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if self.state(sys)? != Local::Ok {
            bail!("{}: the fetched file does not match its checksum", self.id);
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let files = [package_image(sys, &self.dest)?, Some(self.part()?), Some(self.dest.join("metadata.json")?)];
        for file in files.into_iter().flatten() {
            if sys.fs.lstat(&file)?.is_some() {
                sys.fs.remove_file(&file)?;
            }
        }
        if let Undo::Path { made, .. } = undo {
            remove_made(sys, made)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::Root;
    use crate::sys::fs::sha256;
    use crate::testing::Sandbox;

    const IMAGES: &str = ".local/share/wallpapers/wallhaven-x/contents/images";

    fn op(content: &[u8]) -> Fetch {
        Fetch {
            id: "wallhaven-x".into(),
            url: "https://w.wallhaven.cc/full/x/wallhaven-x.png".into(),
            dest: Loc::new(Root::Home, ".local/share/wallpapers/wallhaven-x").unwrap(),
            ext: "png".into(),
            metadata: "{}\n".into(),
            sha256: sha256_hex(&sha256(content)),
            bytes: content.len() as u64,
        }
    }

    #[test]
    fn states() {
        let s = Sandbox::new();
        let f = op(b"png");
        assert_eq!(f.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.put(&s.home().join(IMAGES).join("1x1.png"), "png");
        assert_eq!(f.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.put(&s.home().join(IMAGES).join("1x1.png"), "gif");
        assert!(
            matches!(f.precheck(&s.sys).unwrap(), Precheck::Blocked { reason, .. } if reason.contains("does not match"))
        );
    }

    #[test]
    fn apply_builds_the_package_and_revert_removes_it() {
        let s = Sandbox::new();
        let bytes = assets::tests::png(7, 2);
        let mut f = op(&bytes);
        f.url = "https://package.test/wallhaven-x.png".into();
        crate::sys::net::fake::serve(&f.url, &bytes);
        let undo = f.prepare(&s.sys, &Stash { dir: Loc::new(Root::State, "txn/t").unwrap(), index: 0 }).unwrap();
        f.apply(&s.sys, &undo).unwrap();
        f.verify(&s.sys).unwrap();
        let pkg = s.home().join(".local/share/wallpapers/wallhaven-x");
        assert!(pkg.join("contents/images/7x2.png").is_file());
        assert_eq!(s.read(&pkg.join("metadata.json")).unwrap(), "{}\n");
        f.revert(&s.sys, &undo).unwrap();
        assert!(!s.home().join(".local/share/wallpapers").exists());
    }
}
