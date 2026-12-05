import importlib.util
import json
from pathlib import Path
from application.publication import build_catalog_publication


SITE_BUILDER = Path(__file__).parents[1] / "site" / "build_site.py"
spec = importlib.util.spec_from_file_location("aip_site_builder", SITE_BUILDER)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def test_site_builder_creates_stable_project_and_taxonomy_pages(tmp_path, monkeypatch):
    root = tmp_path
    catalog = root / "data/catalog/projects.json"
    taxonomy = root / "data/taxonomy/categories.json"
    catalog.parent.mkdir(parents=True)
    taxonomy.parent.mkdir(parents=True)
    catalog.write_text(json.dumps({
        "schema_version": 1,
        "projects": [{
            "repository_id": 1234, "name": "<script>unsafe</script>", "url": "https://github.com/x/y",
            "description": "A safe description.", "category": "Developer Tools", "topics": ["python"],
            "added_at": "2026-12-04T00:00:00Z",
            "author_user_id": 88, "author_login": "alice", "author_profile_url": "https://github.com/alice",
        }],
    }), encoding="utf-8")
    taxonomy.write_text(json.dumps({"categories": ["Developer Tools", "Games"]}), encoding="utf-8")
    monkeypatch.setattr(builder, "ROOT", root)
    monkeypatch.setattr(builder, "CATALOG", catalog)
    monkeypatch.setattr(builder, "CATEGORIES", taxonomy)

    builder.main()

    project_page = (root / "projects/1234/index.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in project_page
    assert "<script>unsafe</script>" not in project_page
    assert (root / "categories/developer-tools/index.html").exists()
    assert (root / "topics/python/index.html").exists()
    developer_page = (root / "developers/88/index.html").read_text(encoding="utf-8")
    assert "alice" in developer_page and "A safe description." in developer_page
    assert "violation" not in developer_page.casefold()
    public_dev = json.loads((root / "developers.json").read_text(encoding="utf-8"))[0]
    assert public_dev["user_id"] == 88 and public_dev["project_count"] == 1
    assert "rejected_count" not in public_dev and "next_eligible_at" not in public_dev
    assert "https://tpecka180.github.io/awesome-indie-projects/projects/1234/" in (root / "sitemap.xml").read_text(encoding="utf-8")
    assert json.loads((root / "projects.json").read_text(encoding="utf-8"))["count"] == 1


def test_catalog_publication_renders_in_isolated_staging_without_touching_checkout(tmp_path):
    catalog = {
        "schema_version": 1,
        "generated_at": "2026-12-05T00:00:00Z",
        "projects": [{
            "repository_id": 98765, "name": "AIP fixture", "url": "https://github.com/alice/aip-fixture",
            "description": "A small example of a publishable indie project.", "category": "Developer Tools",
            "topics": ["python"], "status": "active", "added_at": "2026-12-05T00:00:00Z",
            "author_user_id": 7, "author_login": "alice", "author_profile_url": "https://github.com/alice",
        }],
    }
    before = (SITE_BUILDER.parent.parent / "index.html").read_bytes()

    files = build_catalog_publication(catalog)

    assert files["data/catalog/projects.json"].startswith('{\n  "schema_version": 1')
    assert "AIP fixture" in files["projects/98765/index.html"]
    assert "alice" in files["developers/7/index.html"]
    assert "98765" in files["sitemap.xml"]
    assert (SITE_BUILDER.parent.parent / "index.html").read_bytes() == before
    assert all("private" not in path.casefold() for path in files)
