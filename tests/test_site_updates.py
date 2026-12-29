import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "site"))
from cache_updates import install_site_updates


def fixture_site(root):
    files = {
        "index.html": '<html><head><link href="style.css" rel="stylesheet"></head><body></body></html>',
        "projects/123/index.html": '<html><head><script src="../../catalog_engine.js"></script></head></html>',
        "google-test.html": "verification",
        "style.css": "body{color:red}",
        "catalog_engine.js": "/* search */",
        "site-update.js": (ROOT / "site/site-update.js").read_text(encoding="utf-8"),
        "data/catalog/direct/manifest.json": '{"count":1}',
        "data/catalog/direct/blocks/b000000.json": '{"projects":[{"name":"old"}]}',
        "data/universe/manifest.json": '{"projectCount":1}',
        "data/universe/stars.json.gz.b64": "abc",
    }
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8", newline="\n")


def test_versioning_is_consistent_and_idempotent(tmp_path):
    fixture_site(tmp_path)
    version = install_site_updates(tmp_path)
    assert re.fullmatch(r"[a-f0-9]{64}", version)
    marker = json.loads((tmp_path / "site-version.json").read_text(encoding="utf-8"))
    assert marker == {"schema_version": 1, "version": version}
    page = (tmp_path / "projects/123/index.html").read_text(encoding="utf-8")
    assert 'src="../../site-update.js?aip_v=' in page
    assert 'src="../../catalog_engine.js?aip_v=' in page
    assert hashlib.sha256(b'{"count":1}').hexdigest() in page
    assert (tmp_path / "google-test.html").read_text(encoding="utf-8") == "verification"
    assert install_site_updates(tmp_path) == version
    assert (tmp_path / "projects/123/index.html").read_text(encoding="utf-8") == page


def test_each_input_changes_version(tmp_path):
    fixture_site(tmp_path)
    previous = install_site_updates(tmp_path)
    for name in ("data/catalog/direct/blocks/b000000.json", "data/universe/stars.json.gz.b64",
                 "style.css", "catalog_engine.js", "site-update.js", "index.html"):
        path = tmp_path / name
        with path.open("a", encoding="utf-8") as stream:
            stream.write("\nchanged")
        current = install_site_updates(tmp_path)
        assert current != previous, name
        previous = current


def test_browser_update_policy():
    subprocess.run(["node", "--test", str(ROOT / "tests/site_update.test.cjs")], check=True)


def test_published_manifest_matches_page_fingerprints():
    from application.publication import build_catalog_publication

    catalog = {"generated_at": "2026-12-01T00:00:00Z", "projects": [{
        "repository_id": 101, "name": "Video", "url": "https://github.com/alice/video",
        "description": "A video tool", "category": "Developer Tools", "topics": ["video"],
        "languages": ["Python"], "author_user_id": 7, "author_login": "alice",
    }]}
    files = build_catalog_publication(catalog)
    page = files["index.html"]
    for kind, name in (("catalog", "data/catalog/direct/manifest.json"),
                       ("universe", "data/universe/manifest.json")):
        digest = hashlib.sha256(files[name].encode("utf-8")).hexdigest()
        assert 'data-' + kind + '-sha256="' + digest + '"' in page
    assert "site-version.json" in files and "site-update.js" in files
