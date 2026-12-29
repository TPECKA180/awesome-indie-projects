import importlib.util
import html
import json
import re
import base64
import gzip
import hashlib
from pathlib import Path
import pytest
from application.publication import build_catalog_publication, validate_universe_publication


SITE_BUILDER = Path(__file__).parents[1] / "site" / "build_site.py"
PACKAGING_SPEC = Path(__file__).parents[1] / "packaging" / "AIP_Control_Center.spec"
spec = importlib.util.spec_from_file_location("aip_site_builder", SITE_BUILDER)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


@pytest.fixture(autouse=True)
def isolate_application_runtime(tmp_path, monkeypatch):
    """Keep site-build tests from writing metrics/layout into the user's live data folder."""
    monkeypatch.setenv("AIP_DATA_DIRECTORY", str(tmp_path / "isolated-aip-runtime"))


def test_desktop_bundle_contains_every_runtime_site_helper():
    packaging_spec = PACKAGING_SPEC.read_text(encoding="utf-8")
    for helper in ("build_site.py", "catalog_data.py", "catalog_engine.js", "site-ui.js"):
        assert f'ROOT / "site" / "{helper}"' in packaging_spec
    assert 'ROOT / "pyproject.toml"' in packaging_spec
    for asset in ("index.html", "universe.js", "universe.css"):
        assert f'ROOT / "site" / "universe" / "{asset}"' in packaging_spec
    assert '"engine.aip.universe"' in packaging_spec
    assert 'ROOT / "style.css"' in packaging_spec


def test_universe_is_deferred_to_its_own_page_and_catalog_shards_are_verified(tmp_path):
    repository = SITE_BUILDER.parent.parent
    catalog = {"generated_at": "2026-12-12T00:00:00Z", "projects": [{
        "repository_id": 4321, "name": "Universe fixture", "url": "https://github.com/alice/universe-fixture",
        "description": "A small local Project Universe fixture.", "category": "Developer Tools",
        "topics": ["visualization", "3d"], "languages": ["Python", "Rust"],
        "stargazers_count": 12, "language_bytes": {"Python": 700, "Rust": 300},
        "added_at": "2026-12-11T00:00:00Z", "author_login": "alice",
    }]}
    result = builder.main(output_root=tmp_path, source_root=repository, catalog_data=catalog)
    homepage = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'href="universe.html"' in homepage
    assert "universe/universe.js" not in homepage and "data/universe/" not in homepage
    assert "preload" not in homepage.casefold() and "prefetch" not in homepage.casefold()
    page = (tmp_path / "universe.html").read_text(encoding="utf-8")
    assert re.search(r'<script defer src="universe/universe\.js\?v=[^"]+"></script>', page)
    asset_version = hashlib.sha256(b"\0".join(
        path.read_bytes() for path in (
            repository / "style.css",
            repository / "site/site-ui.js",
            repository / "site/universe/universe.css",
            repository / "site/universe/universe.js",
        ) if path.is_file()
    )).hexdigest()[:16]
    for asset in ("style.css", "universe/universe.css", "universe/universe.js", "site-ui.js"):
        assert f'{asset}?v={asset_version}' in page
    assert "{{UNIVERSE_ASSET_VERSION}}" not in page
    assert (tmp_path / "universe/universe.js").is_file()
    assert result["universe"]["projectCount"] == 1
    manifest = json.loads((tmp_path / "data/universe/manifest.json").read_text(encoding="utf-8"))
    index = json.loads((tmp_path / "data/catalog/index.json").read_text(encoding="utf-8"))
    star_payload = (tmp_path / "data/universe" / manifest["files"]["stars"]["path"]).read_bytes()
    if manifest["files"]["stars"].get("encoding") == "base64+gzip":
        star_payload = gzip.decompress(base64.b64decode(star_payload, validate=True))
    star = json.loads(star_payload)["stars"][0]
    shard_ref = next(shard for category in index["categories"] for shard in category["shards"])
    shard_bytes = (tmp_path / shard_ref["path"]).read_bytes()
    assert hashlib.sha256(shard_bytes).hexdigest() == shard_ref["sha256"]
    assert star["catalogShard"] == shard_ref["path"] and star["shardOffset"] == 0
    assert star["starCount"] == 12 and star["languages"] == ["Python", "Rust"]
    assert star["name"] == "Universe fixture" and star["topStar"] is True
    assert star["languageBytesAvailable"] is True and star["starCountAvailable"] is True
    assert manifest["catalogDetailBytes"] >= shard_ref["bytes"]
    assert manifest["historySnapshotCount"] == 1
    assert manifest["files"]["stars"]["encoding"] == "base64+gzip"
    assert manifest["initialDataBytes"] < 5 * 1024 * 1024
    assert "history" in manifest["files"]
    assert manifest["initialDataBytes"] < (
        manifest["files"]["stars"]["bytes"] + manifest["files"]["connections"]["bytes"]
        + manifest["files"]["catalogIndex"]["bytes"] + manifest["files"]["history"]["bytes"]
    )
    assert manifest["siteBytes"] == sum(path.stat().st_size for path in tmp_path.rglob("*") if path.is_file())


def test_universe_publication_validator_detects_shard_tampering(tmp_path):
    repository = SITE_BUILDER.parent.parent
    catalog = {"generated_at": "2026-12-12T00:00:00Z", "projects": [{
        "repository_id": 4321, "name": "Universe fixture", "url": "https://github.com/alice/universe-fixture",
        "description": "A small local Project Universe fixture.", "category": "Developer Tools",
        "topics": ["visualization", "3d"], "languages": ["Python"],
    }]}
    files = build_catalog_publication(catalog, source_root=repository)
    result = validate_universe_publication(files)
    assert result["projectCount"] == 1 and result["minimumDegree"] == 0
    index = json.loads(files["data/catalog/index.json"])
    shard = next(
        item["shards"][0]["path"] for item in index["categories"] if item["shards"]
    )
    files[shard] += " "
    import pytest
    with pytest.raises(ValueError, match="checksum"):
        validate_universe_publication(files)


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
            "languages": ["Python"],
            "added_at": "2026-12-04T00:00:00Z",
            "author_user_id": 88, "author_login": "alice", "author_profile_url": "https://github.com/alice",
        }],
    }), encoding="utf-8")
    taxonomy.write_text(json.dumps({"categories": ["Developer Tools", "Games"]}), encoding="utf-8")
    (root / "site").mkdir()
    (root / "site/site-ui.js").write_text("// local UI controls", encoding="utf-8")
    (root / "style.css").write_text(":root { color-scheme: light; }", encoding="utf-8")
    monkeypatch.setattr(builder, "ROOT", root)
    monkeypatch.setattr(builder, "CATALOG", catalog)
    monkeypatch.setattr(builder, "CATEGORIES", taxonomy)

    builder.main()

    assert (root / "style.css").read_text(encoding="utf-8") == ":root { color-scheme: light; }"
    assert (root / "site-ui.js").read_text(encoding="utf-8") == "// local UI controls"

    html_pages = list(root.rglob("*.html"))
    assert html_pages
    for html_page in html_pages:
        markup = html_page.read_text(encoding="utf-8")
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', markup, re.DOTALL)
        assert len(blocks) == 1, html_page
        graph = json.loads(blocks[0])
        nodes = graph["@graph"]
        person = next(node for node in nodes if node.get("@type") == "Person")
        catalog_node = next(node for node in nodes if node.get("@id") == "https://tpecka180.github.io/awesome-indie-projects/#catalog")
        assert graph["@context"] == "https://schema.org"
        assert person["@id"] == "https://tpecka180.github.io/TPECKA180/#person"
        assert person["name"] == "TPECKA180"
        assert person["alternateName"] == ["ТРЕСКА180", "TPECKA180 (ТРЕСКА180)"]
        assert person["url"] == "https://tpecka180.github.io/TPECKA180/"
        assert person["mainEntityOfPage"] == "https://tpecka180.github.io/TPECKA180/"
        assert person["image"] == "https://tpecka180.github.io/TPECKA180/assets/avatar.png"
        assert person["sameAs"] == ["https://tpecka180.github.io/TPECKA180/", "https://github.com/TPECKA180"]
        assert catalog_node["@type"] == ["WebSite", "DataCatalog", "WebApplication"]
        assert catalog_node["name"] == "Awesome Indie Projects" and catalog_node["alternateName"] == "AIP"
        assert catalog_node["url"] == "https://tpecka180.github.io/awesome-indie-projects/"
        assert catalog_node["applicationCategory"] == "DeveloperApplication"
        assert catalog_node["operatingSystem"] == "Web, Cross-platform"
        assert catalog_node["softwareVersion"] == builder.AIP_VERSION
        assert catalog_node["description"].endswith("Powered by AIP Algorithmic Brain.")
        assert catalog_node["license"] == "https://opensource.org/licenses/MIT"
        assert catalog_node["author"] == {"@id": person["@id"]}
        assert catalog_node["creator"] == {"@id": person["@id"]}
        assert catalog_node["publisher"] == {"@id": person["@id"]}
        assert catalog_node["sameAs"] == ["https://github.com/TPECKA180/awesome-indie-projects"]
        assert catalog_node["potentialAction"]["target"]["urlTemplate"].endswith("catalog.html?q={search_term_string}")
        assert catalog_node["potentialAction"]["query-input"] == "required name=search_term_string"

    homepage = (root / "index.html").read_text(encoding="utf-8")
    visible_homepage = re.sub(r"<script\b[^>]*>.*?</script>", "", homepage, flags=re.DOTALL | re.IGNORECASE)
    visible_homepage = html.unescape(re.sub(r"<[^>]+>", " ", visible_homepage))
    assert "Compress video without noticeable quality loss" in visible_homepage
    assert not re.search(r"[А-Яа-яЁё]", visible_homepage), "English homepage must not expose Russian UI copy"
    ui_source = (SITE_BUILDER.parent / "site-ui.js").read_text(encoding="utf-8")
    english_suggestions = re.search(r"en:\s*\[(.*?)\],\s*ru:\s*\[", ui_source, re.DOTALL)
    assert english_suggestions
    assert not re.search(r"[А-Яа-яЁё]", english_suggestions.group(1)), "English autocomplete must not contain Russian suggestions"
    assert 'Created by <a href="https://tpecka180.github.io/TPECKA180/">TPECKA180</a>' in homepage
    home_graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', homepage, re.DOTALL).group(1))
    assert next(node for node in home_graph["@graph"] if node["@id"].endswith("#webpage"))["mainEntity"] == {"@id": "https://tpecka180.github.io/awesome-indie-projects/#catalog"}
    catalog_html = (root / "catalog.html").read_text(encoding="utf-8")
    catalog_graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', catalog_html, re.DOTALL).group(1))
    catalog_page_node = next(node for node in catalog_graph["@graph"] if node["@id"].endswith("catalog.html#webpage"))
    assert catalog_page_node["@type"] == "CollectionPage"
    assert catalog_page_node["mainEntity"] == {"@id": "https://tpecka180.github.io/awesome-indie-projects/#catalog"}

    project_page = (root / "projects/1234/index.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in project_page
    assert "<script>unsafe</script>" not in project_page
    project_graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', project_page, re.DOTALL).group(1))
    source_code = next(node for node in project_graph["@graph"] if node.get("@type") == "SoftwareSourceCode")
    assert source_code["name"] == "<script>unsafe</script>"
    assert source_code["description"] == "A safe description."
    assert source_code["codeRepository"] == "https://github.com/x/y"
    assert source_code["programmingLanguage"] == ["Python"]
    assert source_code["keywords"] == ["python"]
    assert source_code["isPartOf"] == {"@id": "https://tpecka180.github.io/awesome-indie-projects/#catalog"}
    assert (root / "categories/developer-tools/index.html").exists()
    assert (root / "topics/python/index.html").exists()
    developers_html = (root / "developers.html").read_text(encoding="utf-8")
    developers_graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', developers_html, re.DOTALL).group(1))
    developers_page = next(node for node in developers_graph["@graph"] if node["@id"].endswith("developers.html#webpage"))
    assert developers_page["@type"] == "CollectionPage"
    assert developers_page["mainEntity"]["numberOfItems"] == 1
    assert developers_page["mainEntity"]["itemListElement"][0]["item"]["name"] == "alice"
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
    assert "theme-toggle" in files["index.html"]
    assert "site-ui.js" in files["index.html"]
    assert files["site-ui.js"] == (SITE_BUILDER.parent / "site-ui.js").read_text(encoding="utf-8")
    assert files["style.css"] == (SITE_BUILDER.parent.parent / "style.css").read_text(encoding="utf-8")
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
    assert 'new URLSearchParams(globalThis.location?.search || "").get("q")' in engine
    assert 'url.searchParams.set("q", query)' in engine
    assert (SITE_BUILDER.parent.parent / "index.html").read_bytes() == before
    assert all("private" not in path.casefold() for path in files)


def test_aip_owned_project_links_canonical_person():
    schema = builder._page_schema(
        "https://tpecka180.github.io/awesome-indie-projects/projects/42/",
        base="https://tpecka180.github.io/awesome-indie-projects/",
        projects=[{
            "repository_id": 42, "name": "AIP project", "description": "A project.",
            "url": "https://github.com/TPECKA180/aip-project", "author_login": "TPECKA180",
            "author_profile_url": "https://github.com/TPECKA180",
        }],
    )
    source_code = next(node for node in schema["@graph"] if node.get("@type") == "SoftwareSourceCode")
    assert source_code["author"] == {"@id": "https://tpecka180.github.io/TPECKA180/#person"}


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
