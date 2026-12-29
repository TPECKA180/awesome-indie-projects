"""Version and link the generated static site without changing its canonical URLs."""
from __future__ import annotations

import hashlib
import html
import json
import posixpath
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

_BLOCK = re.compile(r"<!-- aip-update:start -->.*?<!-- aip-update:end -->", re.S)
_OWN_QUERY = re.compile(r"(?:\?aip_v=|&amp;aip_v=|&aip_v=)[a-f0-9]+")
_ASSET = re.compile(r"""(?P<attr>\b(?:src|href))=(?P<quote>["'])(?P<url>[^"']+)(?P=quote)""", re.I)
_ASSETS = {"style.css", "catalog_engine.js", "site-ui.js", "site-update.js",
           "universe/universe.js", "universe/universe.css"}


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _clean(page: str) -> str:
    return _OWN_QUERY.sub("", _BLOCK.sub("", page))


def install_site_updates(root: Path) -> str:
    """Run after all pages, data and assets are written. Safe to run twice."""
    root = Path(root)
    def read_page(path: Path) -> tuple[Path, str]:
        return path, _clean(path.read_text(encoding="utf-8"))

    with ThreadPoolExecutor(max_workers=24) as pool:
        pages = [(path, page) for path, page in pool.map(read_page, sorted(root.rglob("*.html")))
                 if re.search(r"</head\s*>", page, re.I)]
    inputs = {path.relative_to(root).as_posix(): page.encode("utf-8") for path, page in pages}
    for name in sorted(_ASSETS | {"projects.json", "developers.json"}):
        path = root / name
        if path.is_file():
            inputs[name] = path.read_bytes()
    data_paths = [path for folder in ("data/catalog", "data/universe")
                  for path in sorted((root / folder).rglob("*"))
                  if path.is_file() and path.suffix in {".json", ".b64"}]
    with ThreadPoolExecutor(max_workers=24) as pool:
        for path, content in zip(data_paths, pool.map(Path.read_bytes, data_paths)):
            inputs[path.relative_to(root).as_posix()] = content
    digest = hashlib.sha256()
    for name, content in sorted(inputs.items()):
        digest.update(name.encode("utf-8") + b"\0" + hashlib.sha256(content).digest())
    version = digest.hexdigest()
    hashes = {name: _digest(root / name)[:16] for name in _ASSETS if (root / name).is_file()}
    resources = {}
    for key, name in (("catalog", "data/catalog/direct/manifest.json"),
                      ("universe", "data/universe/manifest.json")):
        if (root / name).is_file():
            resources[key] = _digest(root / name)
    def write_page(item: tuple[Path, str]) -> None:
        path, page = item
        parent = path.parent.relative_to(root).as_posix()
        prefix = "../" * (len(path.relative_to(root).parts) - 1)

        def version_asset(match: re.Match[str]) -> str:
            url = html.unescape(match["url"])
            parts = urlsplit(url)
            if parts.scheme or parts.netloc or parts.path.startswith("/"):
                return match[0]
            name = posixpath.normpath(posixpath.join(parent, parts.path))
            if name not in hashes:
                return match[0]
            query = parts.query + ("&" if parts.query else "") + "aip_v=" + hashes[name]
            value = html.escape(urlunsplit(parts._replace(query=query)), quote=True)
            return match["attr"] + "=" + match["quote"] + value + match["quote"]

        page = _ASSET.sub(version_asset, page)
        if "site-update.js" not in hashes:
            raise ValueError("Missing site-update.js")
        block = (
            '<!-- aip-update:start -->'
            '<meta name="aip-site-version" content="' + version + '"'
            ' data-catalog-sha256="' + resources.get("catalog", "") + '"'
            ' data-universe-sha256="' + resources.get("universe", "") + '">'
            '<script defer src="' + prefix + 'site-update.js?aip_v=' + hashes["site-update.js"] + '"></script>'
            '<!-- aip-update:end -->'
        )
        page = re.sub(r"<head\b[^>]*>", lambda m: m[0] + block, page, count=1, flags=re.I)
        path.write_text(page, encoding="utf-8", newline="\n")
    with ThreadPoolExecutor(max_workers=24) as pool:
        list(pool.map(write_page, pages))
    (root / "site-version.json").write_text(
        json.dumps({"schema_version": 1, "version": version}, separators=(",", ":")) + "\n",
        encoding="utf-8", newline="\n",
    )
    return version
