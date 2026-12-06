import importlib.util
import json
import re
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

    html_pages = list(root.rglob("*.html"))
    assert html_pages
    for html_page in html_pages:
        markup = html_page.read_text(encoding="utf-8")
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', markup, re.DOTALL)
        assert len(blocks) == 1, html_page
        graph = json.loads(blocks[0])
        nodes = graph["@graph"]
        person = next(node for node in nodes if node.get("@type") == "Person")
        catalog_node = next(node for node in nodes if isinstance(node.get("@type"), list))
        assert person["@id"] == "https://tpecka180.github.io/TPECKA180/#person"
        assert "WebSite" in catalog_node["@type"] and "DataCatalog" in catalog_node["@type"]
        assert catalog_node["url"] == "https://tpecka180.github.io/awesome-indie-projects/"
        assert catalog_node["potentialAction"]["target"]["urlTemplate"].endswith("catalog.html?q={search_term_string}")

    homepage = (root / "index.html").read_text(encoding="utf-8")
    assert 'Created by <a href="https://tpecka180.github.io/TPECKA180/">TPECKA180</a>' in homepage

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
    compatibility = json.loads((root / "projects.json").read_text(encoding="utf-8"))
    assert compatibility["count"] == 1 and compatibility["deprecated"] is True
    assert compatibility["catalog_url"].endswith("data/catalog/projects.json")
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
            "topics": ["python"], "languages": ["Python", "Rust"], "status": "active", "added_at": "2026-12-05T00:00:00Z",
            "author_user_id": 7, "author_login": "alice", "author_profile_url": "https://github.com/alice",
        }],
    }
    before = (SITE_BUILDER.parent.parent / "index.html").read_bytes()

    files = build_catalog_publication(catalog)

    assert files["data/catalog/projects.json"].startswith('{\n  "schema_version": 1')
    assert "AIP fixture" in files["projects/98765/index.html"]
    assert "alice" in files["developers/7/index.html"]
    assert "98765" in files["sitemap.xml"]
    assert "AIP:STATS:START" in files["README.md"]
    assert "Projects in the canonical catalog: **1**" in files["README.md"]
    assert "README-PROJECTS/part-001.md" in files
    assert "AIP fixture" in files["README-PROJECTS/part-001.md"]
    assert files["docs/DIRECT_CATALOG.md"]
    index = json.loads(files["data/catalog/index.json"])
    assert index["count"] == 1 and index["categories"]
    shard_paths = [
        shard["path"] for category in index["categories"] for shard in category["shards"]
    ]
    assert len(shard_paths) == 1
    assert json.loads(files[shard_paths[0]])["projects"][0]["repository_id"] == 98765
    direct_manifest = json.loads(files["data/catalog/direct/manifest.json"])
    language_shard_path = direct_manifest["segments"]["languages"]["py"]["path"]
    language_shard = json.loads(files[f"data/catalog/direct/{language_shard_path}"])
    assert language_shard["python"] == [[0, 0]]
    assert "Add tag" in files["catalog.html"]
    assert 'id="selected-tags"' in files["catalog.html"]
    engine = files["catalog_engine.js"]
    assert "const selectedTags = new Set()" in engine
    assert "totalMatches" in engine and "matches.length" not in engine.split('byId("next-page")', 1)[1].split("));", 1)[0]
    assert 'new URLSearchParams(window.location.search).get("q")' in engine
    assert 'url.searchParams.set("q", query)' in engine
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


def test_discovered_project_page_exposes_safe_status_and_provenance():
    catalog = {
        "schema_version": 1,
        "generated_at": "2026-12-05T00:00:00Z",
        "projects": [{
            "repository_id": 987654, "name": "Discovered Tool", "url": "https://github.com/acme/tool",
            "description": "Public GitHub software project in Developer Tools.",
            "category": "Developer Tools", "topics": ["cli"], "status": "active",
            "verification_status": "Discovered", "added_at": "2026-12-05T00:00:00Z",
            "provenance": {
                "source_repository": "avelino/awesome-go", "source_url": "https://github.com/avelino/awesome-go",
                "source_file": "README.md", "source_commit_sha": "a" * 40,
                "source_license": "MIT", "discovered_at": "2026-12-05T00:00:00Z",
            },
        }],
    }
    files = build_catalog_publication(catalog)
    page = files["projects/987654/index.html"]
    public = json.loads(files["data/catalog/projects.json"])["projects"][0]
    assert "Discovered · owner not verified" in page
    assert "avelino/awesome-go" in page
    assert "/blob/" + "a" * 40 + "/README.md" in page
    assert public["verification_status"] == "Discovered"
    assert public["provenance"]["source_commit_sha"] == "a" * 40


def test_sitemap_splits_after_fifty_thousand_urls(tmp_path):
    names = builder.write_sitemaps(
        (f"https://example.test/project/{n}/" for n in range(50_001)),
        tmp_path, "https://example.test/",
    )
    assert names == ["sitemap.xml", "sitemap-0001.xml", "sitemap-0002.xml"]
    index = (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    assert "sitemap-0001.xml" in index and "sitemap-0002.xml" in index
    first = (tmp_path / "sitemap-0001.xml").read_text(encoding="utf-8")
    second = (tmp_path / "sitemap-0002.xml").read_text(encoding="utf-8")
    assert first.count("<url>") == 50_000
    assert second.count("<url>") == 1


def test_readme_engine_seeds_markers_without_replacing_author_text():
    from application.readme_engine import generate_readme

    template = "# AIP\n\nAuthor introduction remains.\n\n## Live catalog statistics\n\nOld count: 189.\n\n## Contributing\n\nKeep this section.\n"
    generated = generate_readme({"projects": [{
        "repository_id": 9, "name": "AIP project", "url": "https://github.com/aip/project",
        "category": "Developer Tools", "description": "A short description.",
    }], "generated_at": "2026-12-05T00:00:00Z"}, template)
    assert "Author introduction remains." in generated["README.md"]
    assert "Keep this section." in generated["README.md"]
    assert "Old count: 189" not in generated["README.md"]
    assert "Projects in the canonical catalog: **1**" in generated["README.md"]
