//! The filesystem, through capability handles.
//!
//! Every root is opened once as a cap-std [`Dir`]; every call resolves a
//! [`Loc`] beneath its root's handle with `openat2(RESOLVE_BENEATH)` (or
//! cap-std's checked fallback), so neither `..` nor a symlink can reach
//! outside it. A symlinked `~/.config` that points out of `$HOME` is an error
//! here, not a surprise later.
//!
//! Writes are atomic: a temporary file beside the target, written, fsynced,
//! renamed over the target, then the directory fsynced — the sequence
//! `atomic-write-file` implements, done here against the confined handle
//! because that crate only takes ambient paths.
#![allow(clippy::disallowed_methods, clippy::disallowed_types)]

use std::collections::BTreeMap;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, PoisonError};

use anyhow::{Context, Result, anyhow};
use cap_std::ambient_authority;
use cap_std::fs::{
    Dir, DirBuilder, DirBuilderExt, MetadataExt, OpenOptions, OpenOptionsExt, Permissions, PermissionsExt,
};
use sha2::{Digest, Sha256};

use super::path::{Loc, Root};

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    File,
    Dir,
    Symlink,
    Other,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Meta {
    pub kind: Kind,
    /// Permission bits only (`& 0o7777`).
    pub mode: u32,
    pub len: u64,
    pub uid: u32,
    pub mtime: Mtime,
}

/// A modification time, to the nanosecond, as `stat` reports it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub struct Mtime {
    pub secs: i64,
    pub nanos: i64,
}

impl Meta {
    fn from_cap(m: &cap_std::fs::Metadata) -> Self {
        let ft = m.file_type();
        let kind = if ft.is_symlink() {
            Kind::Symlink
        } else if ft.is_dir() {
            Kind::Dir
        } else if ft.is_file() {
            Kind::File
        } else {
            Kind::Other
        };
        Self {
            kind,
            mode: m.mode() & 0o7777,
            len: m.len(),
            uid: m.uid(),
            mtime: Mtime { secs: m.mtime(), nanos: m.mtime_nsec() },
        }
    }

    fn from_std(m: &std::fs::Metadata) -> Self {
        use std::os::unix::fs::MetadataExt as _;
        let ft = m.file_type();
        let kind = if ft.is_symlink() {
            Kind::Symlink
        } else if ft.is_dir() {
            Kind::Dir
        } else if ft.is_file() {
            Kind::File
        } else {
            Kind::Other
        };
        Self {
            kind,
            mode: m.mode() & 0o7777,
            len: m.len(),
            uid: m.uid(),
            mtime: Mtime { secs: m.mtime(), nanos: m.mtime_nsec() },
        }
    }
}

/// Outside the roots, read-only: a file named on the command line (`theme
/// wallpaper ~/Pictures/x.jpg`), resolved through every symlink. `None` when
/// it does not exist.
pub fn ambient_file(path: &Path) -> Result<Option<(PathBuf, Meta)>> {
    let canon = match std::fs::canonicalize(path) {
        Ok(p) => p,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e).with_context(|| format!("resolving {}", path.display())),
    };
    let m = std::fs::metadata(&canon).with_context(|| format!("inspecting {}", canon.display()))?;
    Ok(Some((canon, Meta::from_std(&m))))
}

/// Outside the roots, read-only: the Unix sockets directly in `dir` whose
/// names start with `prefix`, sorted. Applications listen on these (tmux,
/// Neovim); a missing or unreadable directory has none.
pub fn ambient_sockets(dir: &Path, prefix: &str) -> Vec<PathBuf> {
    use std::os::unix::fs::FileTypeExt as _;
    let Ok(rd) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<PathBuf> = rd
        .filter_map(Result::ok)
        .filter(|e| e.file_name().to_str().is_some_and(|n| n.starts_with(prefix)))
        .filter(|e| std::fs::metadata(e.path()).is_ok_and(|m| m.file_type().is_socket()))
        .map(|e| e.path())
        .collect();
    out.sort();
    out
}

/// Outside the roots: the subdirectories of `dir`, sorted.
pub fn ambient_subdirs(dir: &Path) -> Vec<PathBuf> {
    let Ok(rd) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<PathBuf> = rd
        .filter_map(Result::ok)
        .map(|e| e.path())
        .filter(|p| std::fs::metadata(p).is_ok_and(|m| m.is_dir()))
        .collect();
    out.sort();
    out
}

/// What a read outside the roots found. Doctor never uses sudo, so a path
/// only root can read is reported as such rather than guessed at.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Ambient<T> {
    Missing,
    Unreadable,
    Found(T),
}

impl<T> Ambient<T> {
    fn from_io(r: io::Result<T>) -> Self {
        match r {
            Ok(v) => Self::Found(v),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Self::Missing,
            Err(_) => Self::Unreadable,
        }
    }

    pub fn found(self) -> Option<T> {
        match self {
            Self::Found(v) => Some(v),
            _ => None,
        }
    }
}

/// Outside the roots, read-only: a small system file (`/etc/os-release`,
/// `/etc/shells`), following symlinks, refusing more than `cap` bytes.
pub fn ambient_read(path: &Path, cap: u64) -> Ambient<Vec<u8>> {
    Ambient::from_io((|| {
        let f = std::fs::File::open(path)?;
        let mut buf = Vec::new();
        f.take(cap + 1).read_to_end(&mut buf)?;
        if buf.len() as u64 > cap {
            return Err(io::Error::other("too large"));
        }
        Ok(buf)
    })())
}

/// Outside the roots: metadata, following symlinks.
pub fn ambient_stat(path: &Path) -> Ambient<Meta> {
    Ambient::from_io(std::fs::metadata(path).map(|m| Meta::from_std(&m)))
}

/// Outside the roots: a directory's entries (name and metadata, not
/// following symlinks), sorted.
pub fn ambient_list(path: &Path) -> Ambient<Vec<(String, Meta)>> {
    Ambient::from_io((|| {
        let mut out = Vec::new();
        for e in std::fs::read_dir(path)? {
            let e = e?;
            let m = std::fs::symlink_metadata(e.path())?;
            out.push((e.file_name().to_string_lossy().into_owned(), Meta::from_std(&m)));
        }
        out.sort_by(|a, b| a.0.cmp(&b.0));
        Ok(out)
    })())
}

pub type Digest256 = [u8; 32];

pub fn sha256_hex(d: &Digest256) -> String {
    use std::fmt::Write as _;
    d.iter().fold(String::with_capacity(64), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

pub fn sha256(bytes: &[u8]) -> Digest256 {
    Sha256::digest(bytes).into()
}

/// How each root is opened when first used.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Open {
    /// Must already exist.
    Existing,
    /// Created on first use, with this mode.
    Create(u32),
    /// May be missing: looking finds nothing there, and nothing creates it.
    Optional,
}

fn policy(root: Root) -> Open {
    match root {
        Root::Home | Root::Repo | Root::Etc => Open::Existing,
        Root::Shell => Open::Optional,
        Root::State => Open::Create(0o700),
        Root::Cache | Root::Config | Root::Data => Open::Create(0o755),
    }
}

static TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

pub struct Fs {
    roots: BTreeMap<Root, PathBuf>,
    dirs: Mutex<BTreeMap<Root, Arc<Dir>>>,
}

/// Flush a directory's entries to disk. Directory handles are `O_PATH`, so
/// this opens it again for reading first.
fn fsync_dir(d: &Dir) -> io::Result<()> {
    use rustix::fs::{Mode, OFlags};
    let fd = rustix::fs::openat(d, ".", OFlags::RDONLY | OFlags::DIRECTORY | OFlags::CLOEXEC, Mode::empty())?;
    rustix::fs::fsync(&fd)?;
    Ok(())
}

impl Fs {
    pub fn new(roots: BTreeMap<Root, PathBuf>) -> Self {
        Self { roots, dirs: Mutex::new(BTreeMap::new()) }
    }

    pub fn from_paths(p: &crate::paths::Paths) -> Self {
        Self::new(BTreeMap::from([
            (Root::Home, p.home.clone()),
            (Root::Repo, p.root.clone()),
            (Root::Shell, p.shell_root.clone()),
            (Root::State, p.state.clone()),
            (Root::Cache, p.cache.clone()),
            (Root::Config, p.config.clone()),
            (Root::Data, p.data.clone()),
            (Root::Etc, PathBuf::from("/etc")),
        ]))
    }

    pub fn root_path(&self, root: Root) -> &Path {
        self.roots.get(&root).map_or(Path::new("/nonexistent"), PathBuf::as_path)
    }

    /// The absolute path, for messages and for handing to other programs.
    pub fn abs(&self, loc: &Loc) -> PathBuf {
        let base = self.root_path(loc.root());
        if loc.is_root() { base.to_path_buf() } else { base.join(loc.rel()) }
    }

    /// The most specific root an absolute path falls under.
    pub fn locate(&self, abs: &Path) -> Option<Loc> {
        self.roots
            .iter()
            .filter(|(_, p)| abs.starts_with(p))
            .max_by_key(|(_, p)| p.components().count())
            .and_then(|(r, p)| Loc::under(*r, p, abs).ok())
    }

    fn dir(&self, root: Root) -> Result<Arc<Dir>> {
        let mut dirs = self.dirs.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(d) = dirs.get(&root) {
            return Ok(Arc::clone(d));
        }
        let path = self.root_path(root).to_path_buf();
        if let Open::Create(mode) = policy(root)
            && !path.exists()
        {
            let mut b = std::fs::DirBuilder::new();
            std::os::unix::fs::DirBuilderExt::mode(&mut b, mode);
            b.recursive(true).create(&path).with_context(|| format!("creating {}", path.display()))?;
        }
        let d =
            Dir::open_ambient_dir(&path, ambient_authority()).with_context(|| format!("opening {}", path.display()))?;
        let d = Arc::new(d);
        dirs.insert(root, Arc::clone(&d));
        Ok(d)
    }

    /// The root's handle for reading: `None` when a root created on first
    /// write, or an optional one, does not exist yet, so looking never
    /// creates anything.
    fn reader(&self, root: Root) -> Result<Option<Arc<Dir>>> {
        let cached = self.dirs.lock().unwrap_or_else(PoisonError::into_inner).contains_key(&root);
        if !cached && matches!(policy(root), Open::Create(_) | Open::Optional) && !self.root_path(root).exists() {
            return Ok(None);
        }
        self.dir(root).map(Some)
    }

    fn ctx(&self, what: &str, loc: &Loc) -> String {
        format!("{what} {}", self.abs(loc).display())
    }

    /// Metadata without following a final symlink. `None` when absent.
    pub fn lstat(&self, loc: &Loc) -> Result<Option<Meta>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        let r = if loc.is_root() { d.dir_metadata() } else { d.symlink_metadata(loc.rel()) };
        absent_ok(r.map(|m| Meta::from_cap(&m))).with_context(|| self.ctx("inspecting", loc))
    }

    /// Metadata, following symlinks as long as they stay under the root.
    pub fn stat(&self, loc: &Loc) -> Result<Option<Meta>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        absent_ok(d.metadata(loc.rel()).map(|m| Meta::from_cap(&m))).with_context(|| self.ctx("inspecting", loc))
    }

    pub fn exists(&self, loc: &Loc) -> Result<bool> {
        Ok(self.lstat(loc)?.is_some())
    }

    /// A file's bytes. `None` when absent.
    pub fn read(&self, loc: &Loc) -> Result<Option<Vec<u8>>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        absent_ok(d.read(loc.rel())).with_context(|| self.ctx("reading", loc))
    }

    pub fn read_string(&self, loc: &Loc) -> Result<Option<String>> {
        match self.read(loc)? {
            None => Ok(None),
            Some(b) => String::from_utf8(b).map(Some).with_context(|| self.ctx("decoding UTF-8 in", loc)),
        }
    }

    /// A file's bytes, refusing more than `cap` of them.
    pub fn read_capped(&self, loc: &Loc, cap: u64) -> Result<Option<Vec<u8>>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        let Some(f) = absent_ok(d.open(loc.rel())).with_context(|| self.ctx("opening", loc))? else {
            return Ok(None);
        };
        let mut buf = Vec::new();
        f.take(cap + 1).read_to_end(&mut buf).with_context(|| self.ctx("reading", loc))?;
        if buf.len() as u64 > cap {
            return Err(anyhow!("{} is larger than {cap} bytes", self.abs(loc).display()));
        }
        Ok(Some(buf))
    }

    /// A symlink's contents, verbatim. `None` when absent or not a symlink.
    pub fn read_link(&self, loc: &Loc) -> Result<Option<PathBuf>> {
        match self.lstat(loc)? {
            Some(m) if m.kind == Kind::Symlink => {}
            _ => return Ok(None),
        }
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        d.read_link_contents(loc.rel()).map(Some).with_context(|| self.ctx("reading link", loc))
    }

    /// The names in a directory, sorted. Empty when it does not exist.
    pub fn list(&self, loc: &Loc) -> Result<Vec<String>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(Vec::new()) };
        let Some(rd) = absent_ok(d.read_dir(loc.rel())).with_context(|| self.ctx("listing", loc))? else {
            return Ok(Vec::new());
        };
        let mut names = Vec::new();
        for e in rd {
            let e = e.with_context(|| self.ctx("listing", loc))?;
            let name = e.file_name();
            let name = name
                .into_string()
                .map_err(|n| anyhow!("{}: file name is not UTF-8: {}", self.abs(loc).display(), n.display()))?;
            names.push(name);
        }
        names.sort();
        Ok(names)
    }

    /// Every path below `loc`, depth first, without following symlinks.
    pub fn walk(&self, loc: &Loc) -> Result<Vec<(Loc, Meta)>> {
        let mut out = Vec::new();
        let mut stack = vec![loc.clone()];
        while let Some(dir) = stack.pop() {
            let mut names = self.list(&dir)?;
            names.reverse();
            for name in names {
                let child = dir.join(&name)?;
                if let Some(m) = self.lstat(&child)? {
                    if m.kind == Kind::Dir {
                        stack.push(child.clone());
                    }
                    out.push((child, m));
                }
            }
        }
        out.sort_by(|a, b| a.0.cmp(&b.0));
        Ok(out)
    }

    pub fn sha256(&self, loc: &Loc) -> Result<Option<Digest256>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        let Some(f) = absent_ok(d.open(loc.rel())).with_context(|| self.ctx("opening", loc))? else {
            return Ok(None);
        };
        let mut h = Sha256::new();
        let mut f = f;
        let mut buf = vec![0u8; 64 * 1024];
        loop {
            let n = f.read(&mut buf).with_context(|| self.ctx("hashing", loc))?;
            if n == 0 {
                break;
            }
            h.update(&buf[..n]);
        }
        Ok(Some(h.finalize().into()))
    }

    /// A file opened for reading, for formats that need to seek (zip).
    pub fn open(&self, loc: &Loc) -> Result<Option<cap_std::fs::File>> {
        let Some(d) = self.reader(loc.root())? else { return Ok(None) };
        absent_ok(d.open(loc.rel())).with_context(|| self.ctx("opening", loc))
    }

    /// Replace `loc` with `bytes` atomically: a reader sees the old file or
    /// the new one, never a mix, and a crash leaves one or the other. A
    /// symlink at `loc` is replaced, never written through.
    pub fn write_atomic(&self, loc: &Loc, bytes: &[u8], mode: u32) -> Result<()> {
        let name = loc.file_name().ok_or_else(|| anyhow!("cannot write to a root directory"))?;
        let parent = loc.parent().unwrap_or_else(|| Loc::root_of(loc.root()));
        let d = self.dir(loc.root())?;
        let pdir = if parent.is_root() { d.try_clone() } else { d.open_dir(parent.rel()) }
            .with_context(|| self.ctx("opening directory", &parent))?;
        let tmp = format!(".{name}.othala-{}-{}", std::process::id(), TMP_COUNTER.fetch_add(1, Ordering::Relaxed));
        let result = (|| -> io::Result<()> {
            let mut opts = OpenOptions::new();
            opts.write(true).create_new(true).mode(mode);
            let mut f = pdir.open_with(&tmp, &opts)?;
            f.write_all(bytes)?;
            f.set_permissions(Permissions::from_mode(mode))?;
            f.sync_all()?;
            drop(f);
            pdir.rename(&tmp, &pdir, name)?;
            fsync_dir(&pdir)
        })();
        if result.is_err() {
            let _ = pdir.remove_file(&tmp);
        }
        result.with_context(|| self.ctx("writing", loc))
    }

    /// Stream `reader` into `loc` atomically, hashing as it goes, refusing
    /// more than `cap` bytes. `accept` sees the digest and length before the
    /// rename; if it fails, nothing is left behind and `loc` is untouched.
    pub fn write_stream(
        &self,
        loc: &Loc,
        reader: &mut dyn Read,
        cap: u64,
        mode: u32,
        accept: &dyn Fn(&Digest256, u64) -> Result<()>,
    ) -> Result<Digest256> {
        let name = loc.file_name().ok_or_else(|| anyhow!("cannot write to a root directory"))?;
        let parent = loc.parent().unwrap_or_else(|| Loc::root_of(loc.root()));
        let d = self.dir(loc.root())?;
        let pdir = if parent.is_root() { d.try_clone() } else { d.open_dir(parent.rel()) }
            .with_context(|| self.ctx("opening directory", &parent))?;
        let tmp = format!(".{name}.part-{}-{}", std::process::id(), TMP_COUNTER.fetch_add(1, Ordering::Relaxed));
        let result = (|| -> Result<Digest256> {
            let mut opts = OpenOptions::new();
            opts.write(true).create_new(true).mode(mode);
            let mut f = pdir.open_with(&tmp, &opts)?;
            let mut h = Sha256::new();
            let mut limited = reader.take(cap + 1);
            let mut buf = vec![0u8; 64 * 1024];
            let mut total: u64 = 0;
            loop {
                let n = limited.read(&mut buf)?;
                if n == 0 {
                    break;
                }
                total += n as u64;
                if total > cap {
                    return Err(anyhow!("larger than the {cap} bytes allowed"));
                }
                h.update(&buf[..n]);
                f.write_all(&buf[..n])?;
            }
            f.set_permissions(Permissions::from_mode(mode))?;
            f.sync_all()?;
            drop(f);
            let digest: Digest256 = h.finalize().into();
            accept(&digest, total)?;
            pdir.rename(&tmp, &pdir, name)?;
            fsync_dir(&pdir)?;
            Ok(digest)
        })();
        if result.is_err() {
            let _ = pdir.remove_file(&tmp);
        }
        result.with_context(|| self.ctx("writing", loc))
    }

    /// Create `loc` and any missing parents. Returns the directories it made,
    /// outermost first, so an undo can remove exactly those.
    pub fn create_dir_all(&self, loc: &Loc, mode: u32) -> Result<Vec<Loc>> {
        let d = self.dir(loc.root())?;
        let mut created = Vec::new();
        let mut cur = Loc::root_of(loc.root());
        for part in loc.components() {
            cur = cur.join(part)?;
            match self.lstat(&cur)? {
                Some(m) if m.kind == Kind::Dir => continue,
                Some(_) => {
                    return Err(anyhow!("{} exists and is not a directory", self.abs(&cur).display()));
                }
                None => {}
            }
            let mut b = DirBuilder::new();
            b.mode(mode);
            d.create_dir_with(cur.rel(), &b).with_context(|| self.ctx("creating", &cur))?;
            created.push(cur.clone());
        }
        Ok(created)
    }

    /// Remove a file or a symlink (never what it points to).
    pub fn remove_file(&self, loc: &Loc) -> Result<()> {
        let d = self.dir(loc.root())?;
        d.remove_file(loc.rel()).with_context(|| self.ctx("removing", loc))
    }

    /// Remove an empty directory.
    pub fn remove_dir(&self, loc: &Loc) -> Result<()> {
        let d = self.dir(loc.root())?;
        d.remove_dir(loc.rel()).with_context(|| self.ctx("removing directory", loc))
    }

    /// Remove a directory tree. Only under the state and cache roots, which
    /// othala owns outright.
    pub fn remove_tree(&self, loc: &Loc) -> Result<()> {
        if !matches!(loc.root(), Root::State | Root::Cache) || loc.is_root() {
            return Err(anyhow!("refusing to remove the tree {}", self.abs(loc).display()));
        }
        let d = self.dir(loc.root())?;
        absent_ok(d.remove_dir_all(loc.rel())).map(|_| ()).with_context(|| self.ctx("removing", loc))
    }

    /// Remove a directory tree that [`super::archive::unpack`] made. It sits
    /// under the home or data root, at least two levels down, so no root and
    /// no top-level directory can be named.
    pub fn remove_unpacked(&self, loc: &Loc) -> Result<()> {
        if !matches!(loc.root(), Root::Home | Root::Data) || loc.components().count() < 2 {
            return Err(anyhow!("refusing to remove the tree {}", self.abs(loc).display()));
        }
        let d = self.dir(loc.root())?;
        absent_ok(d.remove_dir_all(loc.rel())).map(|_| ()).with_context(|| self.ctx("removing", loc))
    }

    /// Rename within or across roots. Across filesystems it falls back to a
    /// copy and a remove, for regular files and symlinks only.
    pub fn rename(&self, from: &Loc, to: &Loc) -> Result<()> {
        let fd = self.dir(from.root())?;
        let td = self.dir(to.root())?;
        match fd.rename(from.rel(), &td, to.rel()) {
            Ok(()) => Ok(()),
            Err(e) if e.raw_os_error() == Some(rustix::io::Errno::XDEV.raw_os_error()) => {
                self.copy_across(from, to)?;
                self.remove_file(from)
            }
            Err(e) => {
                Err(e).with_context(|| format!("moving {} to {}", self.abs(from).display(), self.abs(to).display()))
            }
        }
    }

    fn copy_across(&self, from: &Loc, to: &Loc) -> Result<()> {
        let m = self.lstat(from)?.ok_or_else(|| anyhow!("{} does not exist", self.abs(from).display()))?;
        match m.kind {
            Kind::Symlink => {
                let target = self.read_link(from)?.unwrap_or_default();
                self.symlink(&target, to)
            }
            Kind::File => {
                let bytes = self.read(from)?.unwrap_or_default();
                self.write_atomic(to, &bytes, m.mode)
            }
            _ => Err(anyhow!("cannot move {} across filesystems", self.abs(from).display())),
        }
    }

    /// Create a symlink at `link` whose contents are `target`, verbatim. The
    /// target is not resolved: the linker writes relative targets, as stow did.
    pub fn symlink(&self, target: &Path, link: &Loc) -> Result<()> {
        let d = self.dir(link.root())?;
        d.symlink_contents(target, link.rel()).with_context(|| self.ctx("linking", link))
    }

    /// Point `link` at `target`, replacing whatever symlink is there in one
    /// rename so there is never a moment without a link.
    pub fn symlink_replace(&self, target: &Path, link: &Loc) -> Result<()> {
        let name = link.file_name().ok_or_else(|| anyhow!("cannot link a root directory"))?;
        let tmp = link.with_file_name(&format!(
            ".{name}.othala-{}-{}",
            std::process::id(),
            TMP_COUNTER.fetch_add(1, Ordering::Relaxed)
        ))?;
        self.symlink(target, &tmp)?;
        if let Err(e) = self.rename(&tmp, link) {
            let _ = self.remove_file(&tmp);
            return Err(e);
        }
        Ok(())
    }

    pub fn set_mode(&self, loc: &Loc, mode: u32) -> Result<()> {
        let d = self.dir(loc.root())?;
        d.set_permissions(loc.rel(), Permissions::from_mode(mode)).with_context(|| self.ctx("setting the mode of", loc))
    }

    /// A new file to write a log into, private to the user. It must not
    /// exist yet: logs are named by time, and a clash is a mistake.
    pub fn create_log(&self, loc: &Loc) -> Result<Box<dyn Write + Send>> {
        if let Some(p) = loc.parent() {
            self.create_dir_all(&p, 0o700)?;
        }
        let d = self.dir(loc.root())?;
        let mut opts = OpenOptions::new();
        opts.write(true).create_new(true).mode(0o600);
        let f = d.open_with(loc.rel(), &opts).with_context(|| self.ctx("creating", loc))?;
        Ok(Box::new(f.into_std()))
    }

    /// Whether `openat2` is usable here, so cap-std resolves in the kernel
    /// rather than in its fallback (see GHSA-hp8f-xmx4-4qrg). For doctor.
    pub fn has_openat2() -> bool {
        let Ok(cwd) = std::fs::File::open("/") else {
            return false;
        };
        let how = rustix::fs::ResolveFlags::BENEATH;
        !matches!(
            rustix::fs::openat2(
                &cwd,
                ".",
                rustix::fs::OFlags::RDONLY | rustix::fs::OFlags::CLOEXEC,
                rustix::fs::Mode::empty(),
                how
            ),
            Err(rustix::io::Errno::NOSYS | rustix::io::Errno::PERM)
        )
    }
}

/// `Ok(None)` for `NotFound`, the value otherwise.
fn absent_ok<T>(r: io::Result<T>) -> io::Result<Option<T>> {
    match r {
        Ok(v) => Ok(Some(v)),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fs_in(dir: &Path) -> Fs {
        let home = dir.join("home");
        std::fs::create_dir_all(&home).unwrap();
        Fs::new(BTreeMap::from([(Root::Home, home), (Root::State, dir.join("state"))]))
    }

    #[test]
    fn write_read_roundtrip_with_mode() {
        let t = tempfile::tempdir().unwrap();
        let fs = fs_in(t.path());
        let l = Loc::new(Root::State, "generated/foot.ini").unwrap();
        fs.create_dir_all(&l.parent().unwrap(), 0o755).unwrap();
        fs.write_atomic(&l, b"hello", 0o600).unwrap();
        assert_eq!(fs.read(&l).unwrap().unwrap(), b"hello");
        assert_eq!(fs.lstat(&l).unwrap().unwrap().mode, 0o600);
        // state root is private
        assert_eq!(fs.lstat(&Loc::root_of(Root::State)).unwrap().unwrap().mode, 0o700);
        // no temp files left behind
        assert_eq!(fs.list(&l.parent().unwrap()).unwrap(), vec!["foot.ini"]);
    }

    #[test]
    fn write_replaces_a_symlink_rather_than_following_it() {
        let t = tempfile::tempdir().unwrap();
        let fs = fs_in(t.path());
        let target = Loc::new(Root::Home, "target").unwrap();
        fs.write_atomic(&target, b"keep", 0o644).unwrap();
        let link = Loc::new(Root::Home, "link").unwrap();
        fs.symlink(Path::new("target"), &link).unwrap();
        fs.write_atomic(&link, b"new", 0o644).unwrap();
        assert_eq!(fs.read(&target).unwrap().unwrap(), b"keep");
        assert_eq!(fs.lstat(&link).unwrap().unwrap().kind, Kind::File);
    }

    #[test]
    fn symlinks_cannot_escape_the_root() {
        let t = tempfile::tempdir().unwrap();
        let fs = fs_in(t.path());
        std::fs::write(t.path().join("secret"), b"x").unwrap();
        let link = Loc::new(Root::Home, "escape").unwrap();
        fs.symlink(Path::new("../secret"), &link).unwrap();
        assert!(fs.read(&link).is_err());
        let abs = Loc::new(Root::Home, "abs").unwrap();
        fs.symlink(&t.path().join("secret"), &abs).unwrap();
        assert!(fs.read(&abs).is_err());
        // a symlinked directory pointing out cannot be written through
        std::fs::create_dir(t.path().join("outside")).unwrap();
        let dlink = Loc::new(Root::Home, "cfg").unwrap();
        fs.symlink(&t.path().join("outside"), &dlink).unwrap();
        assert!(fs.write_atomic(&Loc::new(Root::Home, "cfg/x").unwrap(), b"x", 0o644).is_err());
        assert!(!t.path().join("outside/x").exists());
        // but the link itself can be inspected
        assert_eq!(fs.read_link(&dlink).unwrap().unwrap(), t.path().join("outside"));
    }

    #[test]
    fn create_dir_all_reports_what_it_made() {
        let t = tempfile::tempdir().unwrap();
        let fs = fs_in(t.path());
        fs.create_dir_all(&Loc::new(Root::Home, "a").unwrap(), 0o755).unwrap();
        let made = fs.create_dir_all(&Loc::new(Root::Home, "a/b/c").unwrap(), 0o755).unwrap();
        let made: Vec<_> = made.iter().map(Loc::rel_str).collect();
        assert_eq!(made, ["a/b", "a/b/c"]);
    }

    #[test]
    fn locate_prefers_the_most_specific_root() {
        let fs = Fs::new(BTreeMap::from([
            (Root::Home, PathBuf::from("/h")),
            (Root::Repo, PathBuf::from("/h/.local/share/othala/repo")),
        ]));
        let l = fs.locate(Path::new("/h/.local/share/othala/repo/stow/foot")).unwrap();
        assert_eq!(l.root(), Root::Repo);
        assert_eq!(l.rel_str(), "stow/foot");
        assert!(fs.locate(Path::new("/elsewhere")).is_none());
    }

    #[test]
    fn symlink_replace_swaps_atomically() {
        let t = tempfile::tempdir().unwrap();
        let fs = fs_in(t.path());
        let link = Loc::new(Root::Home, "l").unwrap();
        fs.symlink(Path::new("a"), &link).unwrap();
        fs.symlink_replace(Path::new("b"), &link).unwrap();
        assert_eq!(fs.read_link(&link).unwrap().unwrap(), PathBuf::from("b"));
        assert_eq!(fs.list(&Loc::root_of(Root::Home)).unwrap(), vec!["l"]);
    }
}
