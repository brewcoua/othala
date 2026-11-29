//! Unpacking `.tar.gz`, `.tar.xz` and `.zip` archives.
//!
//! The archive is read entry by entry and each entry is written through
//! [`Fs`] beneath the destination, so nothing is trusted to the crates'
//! own extraction. An entry is refused when its path is absolute or has a
//! `..`, when it would be written through a symlink the archive made, when it
//! is a symlink that is absolute or climbs out of the destination, and when
//! it is a hard link, device or other special file.
//!
//! Symlink targets may climb with leading `..` only. With no entry ever
//! written through a link, every directory is a real one, so counting the
//! leading `..` against the link's depth is exact and no chain of links can
//! lead out.

use std::cell::Cell;
use std::io::{self, BufReader, Cursor, Read, Write};
use std::path::Path;

use anyhow::{Context, Result, anyhow, bail};
use serde::{Deserialize, Serialize};

use super::fs::Fs;
use super::path::Loc;

/// Everything one archive may unpack to.
const TOTAL_CAP: u64 = 4 << 30;
/// An `.xz` stream is decompressed in memory before it is read as a tar.
const XZ_CAP: usize = 1 << 29;
const LINK_CAP: u64 = 4096;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Format {
    TarGz,
    TarXz,
    Zip,
}

impl Format {
    /// The format a file name says, or `None` for a plain file.
    pub fn of(name: &str) -> Option<Self> {
        let name = name.to_ascii_lowercase();
        if name.ends_with(".tar.gz") {
            Some(Self::TarGz)
        } else if name.ends_with(".tar.xz") {
            Some(Self::TarXz)
        } else if Path::new(&name).extension().is_some_and(|e| e == "zip") {
            Some(Self::Zip)
        } else {
            None
        }
    }
}

/// Whether a file name is a bare gzip of one file (`.gz` but not `.tar.gz`).
pub fn is_gz(name: &str) -> bool {
    let name = name.to_ascii_lowercase();
    Path::new(&name).extension().is_some_and(|e| e == "gz") && !name.ends_with(".tar.gz")
}

/// Decompress the gzip at `src` to the single file `dest`, atomically.
pub fn gunzip(fs: &Fs, src: &Loc, dest: &Loc, mode: u32) -> Result<()> {
    let file = fs.open(src)?.ok_or_else(|| anyhow!("{} is missing", fs.abs(src).display()))?;
    let mut body = flate2::read::GzDecoder::new(BufReader::new(file));
    fs.write_stream(dest, &mut body, TOTAL_CAP, mode, &|_, _| Ok(()))?;
    Ok(())
}

/// Unpack `archive` into `dest`, which is created.
pub fn unpack(fs: &Fs, archive: &Loc, format: Format, dest: &Loc) -> Result<()> {
    let file = fs.open(archive)?.ok_or_else(|| anyhow!("{} is missing", fs.abs(archive).display()))?;
    fs.create_dir_all(dest, 0o755)?;
    let mut sink = Sink { fs, root: dest, links: Vec::new(), left: TOTAL_CAP };
    match format {
        Format::TarGz => untar(flate2::read::GzDecoder::new(BufReader::new(file)), &mut sink),
        Format::TarXz => {
            let mut raw = Capped { buf: Vec::new() };
            lzma_rs::xz_decompress(&mut BufReader::new(file), &mut raw).map_err(|e| anyhow!("not a valid xz: {e}"))?;
            untar(Cursor::new(raw.buf), &mut sink)
        }
        Format::Zip => unzip(file, &mut sink),
    }
}

struct Capped {
    buf: Vec<u8>,
}

impl Write for Capped {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        if self.buf.len() + data.len() > XZ_CAP {
            return Err(io::Error::other(format!("larger than the {XZ_CAP} bytes allowed")));
        }
        self.buf.extend_from_slice(data);
        Ok(data.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

struct Sink<'a> {
    fs: &'a Fs,
    root: &'a Loc,
    /// Entries (relative paths) that are symlinks the archive made.
    links: Vec<String>,
    left: u64,
}

impl Sink<'_> {
    /// The entry's path inside the destination, normalised; `None` for the
    /// destination itself.
    fn path(&self, raw: &str) -> Result<Option<String>> {
        if raw.starts_with('/') || raw.contains('\0') {
            bail!("{raw}: an absolute or malformed path");
        }
        let mut parts = Vec::new();
        for p in raw.split('/') {
            match p {
                "" | "." => {}
                ".." => bail!("{raw}: climbs out with .."),
                _ => parts.push(p),
            }
        }
        if parts.is_empty() {
            return Ok(None);
        }
        let rel = parts.join("/");
        // Writing through a link would make the depth arithmetic below wrong.
        if self.links.iter().any(|l| rel.starts_with(l.as_str()) && rel[l.len()..].starts_with('/')) {
            bail!("{raw}: inside a symlink the archive made");
        }
        Ok(Some(rel))
    }

    fn dir(&self, raw: &str, mode: u32) -> Result<()> {
        if let Some(rel) = self.path(raw)? {
            self.fs.create_dir_all(&self.root.join(&rel)?, (mode & 0o777) | 0o700)?;
        }
        Ok(())
    }

    fn file(&mut self, raw: &str, mode: u32, body: &mut dyn Read) -> Result<()> {
        let rel = self.path(raw)?.ok_or_else(|| anyhow!("{raw}: a file named like the destination"))?;
        let loc = self.root.join(&rel)?;
        if let Some(parent) = loc.parent() {
            self.fs.create_dir_all(&parent, 0o755)?;
        }
        let size = Cell::new(0);
        self.fs.write_stream(&loc, body, self.left, (mode & 0o777) | 0o600, &|_, n| {
            size.set(n);
            Ok(())
        })?;
        self.left -= size.get();
        Ok(())
    }

    fn symlink(&mut self, raw: &str, target: &str) -> Result<()> {
        let rel = self.path(raw)?.ok_or_else(|| anyhow!("{raw}: a link named like the destination"))?;
        let depth = rel.matches('/').count();
        let mut climbs = 0;
        let mut descended = false;
        for p in target.split('/') {
            match p {
                "" | "." => {}
                ".." if descended => bail!("{raw} -> {target}: climbs after descending"),
                ".." => climbs += 1,
                _ => descended = true,
            }
        }
        if target.is_empty() || target.starts_with('/') || target.contains('\0') || climbs > depth {
            bail!("{raw} -> {target}: leaves the destination");
        }
        let loc = self.root.join(&rel)?;
        if let Some(parent) = loc.parent() {
            self.fs.create_dir_all(&parent, 0o755)?;
        }
        self.fs.symlink(Path::new(target), &loc)?;
        self.links.push(rel);
        Ok(())
    }
}

fn untar(reader: impl Read, sink: &mut Sink<'_>) -> Result<()> {
    use tar::EntryType as T;
    let mut archive = tar::Archive::new(reader);
    for entry in archive.entries()? {
        let mut entry = entry?;
        let name = entry.path()?.to_string_lossy().into_owned();
        let mode = entry.header().mode().unwrap_or(0o644);
        match entry.header().entry_type() {
            T::Directory => sink.dir(&name, mode),
            T::Regular | T::Continuous => sink.file(&name, mode, &mut entry),
            T::Symlink => {
                let target = entry.link_name()?.map(|t| t.to_string_lossy().into_owned()).unwrap_or_default();
                sink.symlink(&name, &target)
            }
            T::XGlobalHeader => Ok(()),
            other => Err(anyhow!("{name}: a {other:?} entry, which is not unpacked")),
        }
        .with_context(|| format!("unpacking {name}"))?;
    }
    Ok(())
}

fn unzip(file: cap_std::fs::File, sink: &mut Sink<'_>) -> Result<()> {
    let mut archive = zip::ZipArchive::new(file)?;
    for i in 0..archive.len() {
        let mut entry = archive.by_index(i)?;
        let name = entry.name()?.into_owned();
        let mode = entry.unix_mode().unwrap_or(0o644);
        if entry.is_dir() {
            sink.dir(&name, mode)
        } else if entry.is_symlink() {
            let mut target = String::new();
            (&mut entry).take(LINK_CAP).read_to_string(&mut target)?;
            sink.symlink(&name, &target)
        } else {
            sink.file(&name, mode, &mut entry)
        }
        .with_context(|| format!("unpacking {name}"))?;
    }
    Ok(())
}
