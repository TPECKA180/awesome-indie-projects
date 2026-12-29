from __future__ import annotations

import math

from engine.aip.universe import (
    MIN_STAR_SEPARATION,
    _category_color,
    _oklab_to_hex,
    _rgb_to_oklab,
    blended_star_color,
    build_universe,
    normalize_topic,
    star_luminosity,
)


def project(repository_id: int, *, category: str = "Tools", topics=None, **extra):
    return {
        "repository_id": repository_id,
        "name": f"Project {repository_id}",
        "url": f"https://github.com/example/project-{repository_id}",
        "description": f"Open source utilities for data processing task {repository_id % 17}",
        "category": category,
        "github_topics": list(topics or [f"topic-{repository_id % 13}"]),
        "languages": ["Python"],
        **extra,
    }


def build(count: int):
    categories = ["Artificial Intelligence", "Developer Tools", "Data and Databases", "Games"]
    projects = [project(i + 1, category=categories[i % len(categories)]) for i in range(count)]
    return build_universe({"generated_at": "2026-12-12T00:00:00Z", "projects": projects}, categories)


def test_topic_normalization_maps_aliases_and_is_stable():
    assert normalize_topic("Machine Learning") == "machine-learning"
    assert normalize_topic("ML") == "machine-learning"
    assert normalize_topic("JS") == "javascript"


def test_star_color_uses_category_fallback_when_byte_data_is_missing():
    color, available = blended_star_color("Tools", None)
    assert color == _category_color("Tools")
    assert available is False


def test_star_color_is_40_percent_category_and_60_percent_byte_weighted_languages():
    color, available = blended_star_color("Tools", {"Python": 3, "Rust": 1})
    expected_lab = [value * .4 for value in _rgb_to_oklab(_category_color("Tools"))]
    for language, weight in (("Python", .45), ("Rust", .15)):
        # Exercise the published 40/60 proportion with the catalog's known palette.
        from engine.aip.universe import _language_color
        for axis, value in enumerate(_rgb_to_oklab(_language_color(language))):
            expected_lab[axis] += value * weight
    assert available is True
    assert color == _oklab_to_hex(expected_lab)


def test_luminosity_is_bounded_and_reports_missing_source_values():
    assert star_luminosity(None) == (.15, False)
    dim, available = star_luminosity(0)
    bright, bright_available = star_luminosity(50_000)
    assert dim == .15 and available
    assert bright == 1.0 and bright_available
    assert .15 < star_luminosity(100)[0] < bright


def test_repository_star_counts_are_exact_and_rank_top_twenty_deterministically():
    categories = ["Tools"]
    projects = [project(i, stargazers_count=(25 - i) * 10) for i in range(1, 26)]
    result = build_universe({"projects": projects}, categories)
    ranked = [star for star in result["stars"] if star["topStar"]]
    assert result["summary"]["topStarCount"] == 20
    assert [star["id"] for star in ranked] == list(range(1, 21))
    assert ranked[0]["starCount"] == 240
    assert ranked[0]["name"] == "Project 1"
    assert all(star["starCountAvailable"] for star in ranked)


def test_missing_or_non_integer_repository_star_counts_are_not_published_as_real():
    projects = [
        project(1, stargazers_count=None),
        project(2, stargazers_count=-1),
        project(3, stargazers_count=1.5),
        project(4, stargazers_count=True),
    ]
    result = build_universe({"projects": projects}, ["Tools"])
    assert all(star["starCount"] is None for star in result["stars"])
    assert all(star["starCountAvailable"] is False for star in result["stars"])
    assert all(star["topStar"] is False for star in result["stars"])


def test_each_project_has_one_finite_star_and_graph_degree_is_bounded():
    result = build(257)
    stars, edges, summary = result["stars"], result["connections"], result["summary"]
    assert len(stars) == 257
    assert len({star["id"] for star in stars}) == 257
    assert all(len(star["xyz"]) == 3 and all(math.isfinite(value) for value in star["xyz"]) for star in stars)
    assert summary["minimumDegree"] >= 1
    assert summary["maximumDegree"] <= 5
    assert summary["isolatedCount"] == 0
    keys = set()
    degrees = [0] * len(stars)
    for left, right, score in edges:
        assert 0 <= left < right < len(stars)
        assert 0.0 <= score <= 1.0
        assert (left, right) not in keys
        keys.add((left, right))
        degrees[left] += 1
        degrees[right] += 1
    assert all(1 <= degree <= 5 for degree in degrees)


def test_positions_do_not_change_when_only_popularity_or_language_bytes_change():
    initial = project(42, topics=["automation", "workflow"])
    original = build_universe({"projects": [initial]}, ["Tools"])
    enriched = {**initial, "stargazers_count": 9999, "language_bytes": {"Python": 9000, "Rust": 1000}}
    updated = build_universe({"projects": [enriched]}, ["Tools"])
    assert original["stars"][0]["xyz"] == updated["stars"][0]["xyz"]
    assert original["stars"][0]["luminosity"] != updated["stars"][0]["luminosity"]
    assert original["stars"][0]["color"] != updated["stars"][0]["color"]


def test_saved_layout_preserves_existing_position_when_topic_signature_is_unchanged():
    initial = build_universe({"projects": [project(8)]}, ["Tools"])
    saved = initial["layout"]
    updated = build_universe({"projects": [project(8, stargazers_count=50)]}, ["Tools"], previous_layout=saved)
    assert initial["stars"][0]["xyz"] == updated["stars"][0]["xyz"]


def test_incremental_layout_keeps_old_stars_and_connections_after_metadata_changes():
    old = build_universe({"projects": [project(i) for i in range(10, 20)]}, ["Tools"])
    updated = build_universe({"projects": [project(1), *[project(i, category="Changed") for i in range(10, 20)]]},
                             ["Tools", "Changed"], previous_layout=old["layout"])
    old_positions = {star["id"]: star["xyz"] for star in old["stars"]}
    assert all(star["xyz"] == old_positions[star["id"]] for star in updated["stars"] if star["id"] in old_positions)
    def edges_by_id(result):
        return {(result["stars"][a]["id"], result["stars"][b]["id"]): score for a, b, score in result["connections"]}
    old_edges, new_edges = edges_by_id(old), edges_by_id(updated)
    assert all(new_edges[edge] == score for edge, score in old_edges.items())
    assert updated["summary"]["isolatedCount"] == 0
    assert updated["summary"]["maximumDegree"] <= 5


def test_new_star_avoids_existing_position_even_when_existing_id_sorts_later():
    preferred = build_universe({"projects": [project(1)]}, ["Tools"])["stars"][0]["xyz"]
    saved = {"99": {"xyz": preferred, "neighbors": []}}
    result = build_universe({"projects": [project(1), project(99)]}, ["Tools"], previous_layout=saved)
    assert result["stars"][1]["xyz"] == preferred
    assert math.dist(result["stars"][0]["xyz"], preferred) >= MIN_STAR_SEPARATION
    assert result == build_universe({"projects": [project(1), project(99)]}, ["Tools"], previous_layout=saved)


def test_small_graphs_and_duplicate_ids_are_handled_explicitly():
    single = build_universe({"projects": [project(1)]}, ["Tools"])
    assert single["connections"] == []
    assert single["summary"]["isolatedCount"] == 1
    try:
        build_universe({"projects": [project(1), project(1)]}, ["Tools"])
    except ValueError as error:
        assert "unique" in str(error)
    else:
        raise AssertionError("duplicate repository IDs must fail closed")


def test_empty_taxonomy_categories_are_not_emitted_as_constellations():
    result = build_universe({"projects": [project(1, category="Tools")]}, ["Tools", "Empty Category"])
    assert [item["name"] for item in result["constellations"]] == ["Tools"]


def test_synthetic_catalog_at_one_thousand_projects_is_complete():
    result = build(1000)
    assert result["summary"]["projectCount"] == 1000
    assert result["summary"]["isolatedCount"] == 0
    assert result["summary"]["maximumDegree"] <= 5
    assert all(star["languageBytesAvailable"] is False for star in result["stars"])
    assert all(star["starCountAvailable"] is False for star in result["stars"])
