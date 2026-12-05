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
    index = json.loads((root / "data/catalog/index.json").read_text(encoding="utf-8"))
    assert index["count"] == 1 and index["shard_size"] == 500
    shard_ref = next(shard for category in index["categories"] for shard in category["shards"])
    shard = json.loads((root / shard_ref["path"]).read_text(encoding="utf-8"))
    assert shard["count"] == 1 and shard["projects"][0]["repository_id"] == 1234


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
    index = json.loads(files["data/catalog/index.json"])
    assert index["count"] == 1 and index["categories"]
    shard_paths = [
        shard["path"] for category in index["categories"] for shard in category["shards"]
    ]
    assert len(shard_paths) == 1
    assert json.loads(files[shard_paths[0]])["projects"][0]["repository_id"] == 98765
    assert (SITE_BUILDER.parent.parent / "index.html").read_bytes() == before
    assert all("private" not in path.casefold() for path in files)


def test_large_category_catalog_splits_at_500_project_boundary():
    catalog = {
        "schema_version": 1,
        "generated_at": "2026-12-05T00:00:00Z",
        "projects": [{
            "repository_id": n, "name": f"Project {n}",
            "url": f"https://github.com/alice/project-{n}",
            "description": "A synthetic project for shard boundary verification.",
            "category": "Developer Tools", "topics": ["python"],
            "status": "active", "added_at": "2026-12-05T00:00:00Z",
            "author_user_id": 7, "author_login": "alice",
            "author_profile_url": "https://github.com/alice",
        } for n in range(1, 502)],
    }

    files = build_catalog_publication(catalog)
    index = json.loads(files["data/catalog/index.json"])
    category = next(row for row in index["categories"] if row["category"] == "Developer Tools")
    shards = [json.loads(files[row["path"]]) for row in category["shards"]]

    assert [row["count"] for row in shards] == [500, 1]
    repository_ids = [p["repository_id"] for shard in shards for p in shard["projects"]]
    assert sorted(repository_ids) == list(range(1, 502))
