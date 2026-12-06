"""Prepare a complete, isolated static-site change for a GitHub catalog commit."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .github_app import GitHubAppClient
from .readme_engine import generate_readme

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
SITE_BUILDER = ROOT / "site" / "build_site.py"
DEFAULT_SITE_BASE = "https://tpecka180.github.io/awesome-indie-projects/"


def build_catalog_publication(
    catalog: dict[str, Any], *, source_root: str | Path = ROOT,
    base_url: str = DEFAULT_SITE_BASE, readme_template: str | None = None,
) -> dict[str, str]:
    """Render all public pages in a temporary directory without editing the checkout."""
    if not isinstance(catalog, dict) or not isinstance(catalog.get("projects"), list):
        raise ValueError("Catalog must contain a projects list")
    seen: set[int] = set()
    for project in catalog["projects"]:
        try:
            repository_id = int(project["repository_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Every catalog project needs a numeric repository ID") from exc
        if repository_id <= 0 or repository_id in seen:
            raise ValueError("Catalog repository IDs must be positive and unique")
        seen.add(repository_id)

    spec = importlib.util.spec_from_file_location("aip_site_builder", SITE_BUILDER)
    if spec is None or spec.loader is None:
        raise RuntimeError("The bundled AIP site generator could not be loaded")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)

    files = {
        "data/catalog/projects.json": json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
    }
    direct_catalog_doc = Path(source_root) / "docs/DIRECT_CATALOG.md"
    if direct_catalog_doc.is_file():
        files["docs/DIRECT_CATALOG.md"] = direct_catalog_doc.read_text(encoding="utf-8")
    readme_path = Path(source_root) / "README.md"
    if readme_template is not None:
        files.update(generate_readme(catalog, readme_template))
    elif readme_path.is_file():
        files.update(generate_readme(catalog, readme_path.read_text(encoding="utf-8")))
    with TemporaryDirectory(prefix="aip-publish-") as temporary:
        root = Path(temporary)
        builder.main(
            output_root=root, source_root=Path(source_root),
            catalog_data=catalog, base_url=base_url,
        )
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            try:
                files[relative] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Generated publication file is not UTF-8: {relative}") from exc
    return GitHubAppClient._validate_catalog_files(files)
