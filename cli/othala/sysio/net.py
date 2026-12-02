"""Downloads: https only, redirects included, a timeout on every request, a cap on every body."""

import urllib.error
import urllib.request
from typing import BinaryIO

from .. import __version__
from ..txn.fs import Loc, TxnFs

_AGENT = f"othala/{__version__}"
_MAX_REDIRECTS = 5


class NetError(OSError):
    pass


class _Https(urllib.request.HTTPRedirectHandler):
    max_redirections = _MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if not newurl.startswith("https://"):
            raise NetError(f"refusing a non-https redirect to {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check(url: str) -> None:
    if not url.startswith("https://"):
        raise NetError(f"refusing a non-https URL: {url}")


def _open(url: str, timeout: float) -> BinaryIO:
    _check(url)
    opener = urllib.request.build_opener(_Https, urllib.request.HTTPSHandler)
    request = urllib.request.Request(url, headers={"User-Agent": _AGENT})
    try:
        return opener.open(request, timeout=timeout)  # type: ignore[return-value]
    except urllib.error.HTTPError as error:
        raise NetError(f"fetching {url}: {error.code} {error.reason}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise NetError(f"fetching {url}: {getattr(error, 'reason', error)}") from error


def get(url: str, cap: int, timeout: float = 60) -> bytes:
    """A small body, in memory: API responses, checksum lists, signatures."""
    with _open(url, timeout) as response:
        body = response.read(cap + 1)
    if len(body) > cap:
        raise NetError(f"{url} is larger than the {cap} bytes allowed")
    return body


def fetch(
    fs: TxnFs,
    url: str,
    dest: Loc,
    cap: int,
    mode: int,
    *,
    sha256: str | None,
    size: int | None = None,
    timeout: float = 60,
    algorithm: str = "sha256",
) -> str:
    """Download `url` to `dest` atomically, verified against `sha256` (or the
    `algorithm` digest it holds) and `size`."""

    def accept(digest: str, count: int) -> None:
        if size is not None and size != count:
            raise NetError(f"{url}: got {count} bytes, expected {size}")
        if sha256 is not None and digest.lower() != sha256.lower():
            raise NetError(f"{url}: checksum mismatch: got {digest}, expected {sha256}")

    with _open(url, timeout) as response:
        return fs.write_stream(dest, response, cap, mode, accept, algorithm)
