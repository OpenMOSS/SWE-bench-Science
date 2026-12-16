"""Fetch the exact raw inputs requested by prepare. No remote code or build scripts."""

from __future__ import annotations

import hashlib
import http.client
import io
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from importoci import verify

HOSTS = {
    "raw.githubusercontent.com",
    "computing.llnl.gov",
    "www2.mmm.ucar.edu",
    "manual.gromacs.org",
    "dicom.nema.org",
    "arxiv.org",
    "esurf.copernicus.org",
    "www.aoc.nrao.edu",
    "cfconventions.org",
    "docs.nlr.gov",
}
OPENMM_PAPER = (
    "https://journals.plos.org/ploscompbiol/article/file"
    "?id=10.1371/journal.pcbi.1005659&type=printable"
)
MAX_INPUT = 64 * 1024**2
WCS_NRAO = "https://www.aoc.nrao.edu/~egreisen/AnAII.pdf"
WCS_ATNF = "https://www.atnf.csiro.au/computing/software/wcs/ccs.pdf"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def local_file(root, name):
    verify(not root.is_symlink(), "Symlink in input directory")
    rel = Path(name)
    verify(rel.parts and not rel.anchor and ".." not in rel.parts, "Invalid relative path")
    f = root
    for part in rel.parts:
        f = f / part
        verify(not f.is_symlink(), "Symlink in " + name)
    verify(f.is_file(), "Missing local file " + name)
    return f


def validate_input(data, info, name):
    if "input_sha256" in info:
        verify(
            len(data) == info["input_size"] and sha(data) == info["input_sha256"],
            "Wrong input size or SHA-256 for " + name,
        )
    if "git_blob" in info:
        header = b"blob " + str(len(data)).encode() + b"\0"
        verify(
            hashlib.sha1(header + data).hexdigest() == info["git_blob"], "Wrong revision of " + name
        )


def upstream(entry, rel):
    if "url" in entry:
        url = entry["url"]
    else:
        verify(
            re.fullmatch(r"[\w.-]+/[\w.-]+", entry["repo"])
            and re.fullmatch(r"[0-9a-f]{40}", entry["revision"]),
            "Unpinned Git input",
        )
        verify(all(x not in ("", ".", "..") for x in rel.split("/")), "Invalid upstream path")
        url = f"https://raw.githubusercontent.com/{entry['repo']}/{entry['revision']}/{quote(rel)}"
    u = urlsplit(url)
    verify(
        url == OPENMM_PAPER
        or (
            u.scheme == "https"
            and u.netloc in HOSTS
            and not u.fragment
            and not u.query
            and all(part not in (".", "..") for part in u.path.split("/"))
        ),
        "Unexpected upstream origin",
    )
    return url


class ExactOrigin(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Upstream link changed. Supply verified files with --sources instead.")


def fetch(url, info, name):
    # The two authors host identical copies of Paper II. Keep the original
    # recipe and its checksums. Never retry a bad digest or follow redirects.
    if url == WCS_NRAO:
        try:
            return _fetch_exact(WCS_ATNF, info, name, attempts=1)
        except DownloadUnavailable:
            pass
    return _fetch_exact(url, info, name)


class DownloadUnavailable(ValueError):
    pass


def _fetch_exact(url, info, name, attempts=3):
    opener = build_opener(ExactOrigin)
    expected = info["input_size"]
    verify(0 <= expected <= MAX_INPUT, "Bad source length")
    request = Request(
        url, headers={"User-Agent": "SWE-bench-Science/prepare", "Accept-Encoding": "identity"}
    )
    for attempt in range(attempts):
        try:
            with opener.open(request, timeout=45) as reply:
                verify(
                    reply.status == 200 and reply.geturl() == url, "Unexpected response for " + name
                )
                data = reply.read(expected + 1)
            validate_input(data, info, name)
            return data
        except (OSError, URLError, http.client.HTTPException) as exc:
            retry = not isinstance(exc, HTTPError) or exc.code in (408, 429, 500, 502, 503, 504)
            if attempt == attempts - 1 or not retry:
                reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
                raise DownloadUnavailable(
                    f"Cannot download {name} from {url} ({reason}). Supply originals with --sources."
                ) from exc
            time.sleep(2**attempt)


def acquire(spec, ids, dest):
    """Store original bytes only, keyed by the pinned repository and relative path."""
    requests = {}
    for t in ids:
        for info in spec["tasks"][t].values():
            key = info["archive"] + "/" + info["relative"]
            if key in requests:
                verify(requests[key]["input_sha256"] == info["input_sha256"], "Conflicting input")
            requests[key] = info
    print(f"INFO  Checking {len(requests)} upstream files for {', '.join(ids)}", file=sys.stderr)

    def one(name):
        info = requests[name]
        path = dest / name
        verify(
            path.resolve() == path
            and path.is_relative_to(dest)
            and ".." not in path.parts
            and not path.is_symlink(),
            "Invalid cache entry",
        )
        if path.exists():
            original = local_file(dest, name)
            verify(original.stat().st_size == info["input_size"], "Incorrect cached input " + name)
            validate_input(original.read_bytes(), info, name)
            return
        url = upstream(spec["archives"][info["archive"]], info["relative"])
        data = fetch(url, info, name)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as directory:
            temp = Path(directory) / "input"
            temp.write_bytes(data)
            # Never overwrite a local file, including one created by a concurrent invocation.
            try:
                os.link(temp, path)
            except FileExistsError:
                verify(
                    local_file(dest, name).read_bytes() == data, "Conflicting local file " + name
                )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, sorted(requests)))


def transform(data, changes):
    """Apply pinned byte ranges. Each chunk is literal text or a slice of the checked input."""
    result = bytearray()
    pos = 0
    for start, end, chunks in changes:
        verify(pos <= start <= end <= len(data), "Invalid source edit")
        result.extend(data[pos:start])
        for item in chunks:
            if isinstance(item, str):
                result.extend(item.encode())
            else:
                offset, length = item
                verify(0 <= offset <= offset + length <= len(data), "Invalid source slice")
                result.extend(data[offset : offset + length])
        pos = end
    result.extend(data[pos:])
    return bytes(result)


def report(data, info):
    # source_file checks the raw PDF digest before extraction.
    if info["extraction"] in ("pypdf-6.10.2", "pypdf-pages"):
        try:
            import pypdf
        except ImportError as exc:
            raise ValueError(
                "Local PDF preparation needs pypdf==6.10.2 in the preparation environment"
            ) from exc
        verify(pypdf.__version__ == "6.10.2", "Use the pinned pypdf==6.10.2 for local preparation")
        pages = pypdf.PdfReader(io.BytesIO(data)).pages
        if info["extraction"] == "pypdf-pages":
            verify(len(pages) == info["pages"], "Unexpected PDF length")
            chunks = [page.extract_text().replace("\x00", "") for page in pages]
            body = "\n\n".join(
                f"===== PDF PAGE {i} =====\n\n{chunk}" for i, chunk in enumerate(chunks, 1)
            )
            return (body + "\n").encode()
        verify(len(pages) == 162, "Unexpected WRF note length")
        head = (
            "A Description of the Advanced Research WRF Model Version 4\n"
            "Offline text extraction of the complete official technical note.\n"
            "Source: https://www2.mmm.ucar.edu/wrf/users/docs/technote/v4_technote.pdf\n"
            "DOI: 10.5065/1dfh-6p97\nPages: 162\n\n\n"
        )
        body = "\n\n".join(
            f"===== PDF PAGE {i} =====\n\n{page.extract_text()}" for i, page in enumerate(pages, 1)
        )
        return (head + body + "\n").encode()
    verify(info["extraction"] == "pdftotext-layout", "Unknown extraction method")
    try:
        text = subprocess.run(
            ["pdftotext", "-layout", "-eol", "unix", "-", "-"],
            input=data,
            stdout=subprocess.PIPE,
            check=True,
            timeout=120,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(
            "Task 035 needs pdftotext (poppler-utils, verified on 24.02 and 25.02)"
        ) from exc
    # Reconcile layout changes in Ubuntu 24.04 using only offsets and whitespace.
    if sha(text) != info["sha256"]:
        edits = info["format_adjustments"].get(sha(text))
        verify(
            edits is not None,
            "Use Poppler 24.02 or 25.02, or supply the original report text with --sources",
        )
        text = transform(text, edits)
    return text


def source_file(root, info):
    """Verify raw input, perform only declared operations, then check the resulting task file."""
    name = info["archive"] + "/" + info["relative"]
    f = local_file(root, name)
    verify(f.stat().st_size <= MAX_INPUT, "Oversized source " + name)
    data = f.read_bytes()
    validate_input(data, info, name)
    if info.get("normalize_whitespace"):
        data = b"\n".join(s.rstrip() for s in data.splitlines()).rstrip() + b"\n"
    if "adjustments" in info:
        data = transform(data, info["adjustments"])
    if "extraction" in info:
        sidecar = f.with_suffix(".txt")
        if sidecar.exists() or sidecar.is_symlink():
            txt = local_file(root, str(Path(name).with_suffix(".txt")))
            verify(txt.stat().st_size == info["size"], "Unexpected text length")
            data = txt.read_bytes()
        else:
            data = report(data, info)
    verify(len(data) == info["size"] and sha(data) == info["sha256"], "Wrong payload in " + name)
    return data
