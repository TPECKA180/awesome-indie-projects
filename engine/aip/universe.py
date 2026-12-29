"""Deterministic, local Project Universe data builder.

This module deliberately has no network, GUI, or third-party dependencies. It
turns the canonical AIP project catalog into compact coordinates, colors, and a
bounded thematic graph for the static browser renderer.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
import json
import heapq
import math
import re
from typing import Any, Iterable, Mapping, Sequence

FORMAT_VERSION = 1
MAX_CONNECTIONS = 5
STAR_LUMINOSITY_REFERENCE = 50_000
MIN_STAR_SEPARATION = 12.0
_TOKEN_RE = re.compile(r"[\w+#.]{2,}", re.UNICODE)
_GENERIC_TOPICS = {
    "open-source", "opensource", "software", "github", "awesome", "project",
    "projects", "tool", "tools", "app", "application", "development",
}
_STOP_WORDS = {
    "about", "after", "also", "and", "are", "for", "from", "have", "into",
    "that", "the", "their", "them", "this", "with", "you", "your", "using",
    "use", "used", "based", "open", "source", "free", "allows", "provides",
    "программа", "проект", "для", "это", "или", "как", "при", "который", "которая",
}
_TOPIC_ALIASES = {
    "ai": "artificial-intelligence",
    "ml": "machine-learning",
    "llm": "large-language-model",
    "llms": "large-language-model",
    "large-language-models": "large-language-model",
    "js": "javascript",
    "ts": "typescript",
    "golang": "go",
    "cplusplus": "c++",
}

# Common GitHub Linguist colors. Unknown language colors are generated from the
# language name with a stable hash; they are marked as fallback colors in data.
LANGUAGE_COLORS = {
    "Python": "#3572A5", "JavaScript": "#F1E05A", "TypeScript": "#3178C6",
    "Rust": "#DEA584", "C++": "#F34B7D", "C": "#555555", "C#": "#178600",
    "Java": "#B07219", "Go": "#00ADD8", "HTML": "#E34C26", "CSS": "#563D7C",
    "Swift": "#F05138", "Kotlin": "#A97BFF", "Ruby": "#701516", "PHP": "#4F5D95",
    "Lua": "#000080", "Dart": "#00B4AB", "Shell": "#89E051", "PowerShell": "#012456",
    "Jupyter Notebook": "#DA5B0B", "Vue": "#41B883", "Svelte": "#FF3E00",
    "Scala": "#C22D40", "Haskell": "#5E5086", "Elixir": "#6E4A7E",
    "Clojure": "#DB5855", "Erlang": "#B83998", "OCaml": "#EF7A08",
    "F#": "#B845FC", "R": "#198CE7", "Julia": "#A270BA", "MATLAB": "#E16737",
    "Perl": "#0298C3", "Objective-C": "#438EFF", "Objective-C++": "#6866FB",
    "Visual Basic .NET": "#945DB7", "Assembly": "#6E4C13", "Zig": "#EC915C",
    "Nix": "#7E7EFF", "Makefile": "#427819", "Dockerfile": "#384D54",
    "Vue.js": "#41B883", "GDScript": "#355570", "Verilog": "#B2B7F8",
    "VHDL": "#ADB2CB", "Solidity": "#AA6746", "Tcl": "#E4CC98",
    "Emacs Lisp": "#C065DB", "Vim Script": "#199F4B", "CMake": "#DA3434",
}


def normalize_topic(value: object) -> str:
    """Normalize a GitHub topic while retaining its useful semantic identity."""
    raw = str(value or "").strip().casefold()
    raw = re.sub(r"[\s_]+", "-", raw)
    raw = re.sub(r"[^\w+#.-]+", "-", raw, flags=re.UNICODE)
    raw = re.sub(r"-+", "-", raw).strip("-.")
    return _TOPIC_ALIASES.get(raw, raw)


def _tokens(value: object) -> set[str]:
    return {
        token for token in (match.group(0).casefold() for match in _TOKEN_RE.finditer(str(value or "")))
        if token not in _STOP_WORDS and len(token) <= 48
    }


def _stable_unit_vector(key: str) -> tuple[float, float, float]:
    digest = sha256(key.encode("utf-8")).digest()
    values = [int.from_bytes(digest[offset:offset + 4], "big") / 0xFFFFFFFF * 2 - 1 for offset in (0, 4, 8)]
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return tuple(value / norm for value in values)  # type: ignore[return-value]


def _category_color(category: str) -> str:
    digest = sha256(("aip-category:" + category.casefold()).encode("utf-8")).digest()
    hue = int.from_bytes(digest[:2], "big") / 65535.0
    saturation = 0.68 + digest[2] / 2550.0
    lightness = 0.52 + digest[3] / 5100.0
    chroma = (1 - abs(2 * lightness - 1)) * saturation
    section = hue * 6
    x = chroma * (1 - abs(section % 2 - 1))
    if section < 1: rgb = (chroma, x, 0.0)
    elif section < 2: rgb = (x, chroma, 0.0)
    elif section < 3: rgb = (0.0, chroma, x)
    elif section < 4: rgb = (0.0, x, chroma)
    elif section < 5: rgb = (x, 0.0, chroma)
    else: rgb = (chroma, 0.0, x)
    m = lightness - chroma / 2
    return "#" + "".join(f"{round((channel + m) * 255):02x}" for channel in rgb)


def _language_color(language: str) -> str:
    known = LANGUAGE_COLORS.get(language)
    if known:
        return known
    digest = sha256(("aip-language:" + language.casefold()).encode("utf-8")).digest()
    hue = int.from_bytes(digest[:2], "big") / 65535.0
    saturation, lightness = 0.66, 0.60
    chroma = (1 - abs(2 * lightness - 1)) * saturation
    section = hue * 6
    x = chroma * (1 - abs(section % 2 - 1))
    if section < 1: rgb = (chroma, x, 0.0)
    elif section < 2: rgb = (x, chroma, 0.0)
    elif section < 3: rgb = (0.0, chroma, x)
    elif section < 4: rgb = (0.0, x, chroma)
    elif section < 5: rgb = (x, 0.0, chroma)
    else: rgb = (chroma, 0.0, x)
    m = lightness - chroma / 2
    return "#" + "".join(f"{round((channel + m) * 255):02x}" for channel in rgb)


def _srgb_to_linear(channel: float) -> float:
    channel /= 255.0
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def _rgb_to_oklab(color: str) -> tuple[float, float, float]:
    rgb = [_srgb_to_linear(int(color[index:index + 2], 16)) for index in (1, 3, 5)]
    r, g, b = rgb
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = math.copysign(abs(l) ** (1 / 3), l), math.copysign(abs(m) ** (1 / 3), m), math.copysign(abs(s) ** (1 / 3), s)
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def _oklab_to_hex(color: Sequence[float]) -> str:
    lightness, a, b = color
    l = lightness + 0.3963377774 * a + 0.2158037573 * b
    m = lightness - 0.1055613458 * a - 0.0638541728 * b
    s = lightness - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l ** 3, m ** 3, s ** 3
    rgb = (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )
    output = []
    for channel in rgb:
        channel = max(0.0, min(1.0, channel))
        srgb = 12.92 * channel if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055
        output.append(round(max(0.0, min(1.0, srgb)) * 255))
    return "#" + "".join(f"{channel:02x}" for channel in output)


def blended_star_color(category: str, language_bytes: object) -> tuple[str, bool]:
    """Mix 40% category and 60% byte-weighted language colors in OKLab.

    Missing or malformed byte counts are never inferred from a language-name
    list; in that case the category color is returned and coverage is false.
    """
    category_color = _category_color(category)
    if not isinstance(language_bytes, Mapping):
        return category_color, False
    values: list[tuple[str, float]] = []
    for name, count in language_bytes.items():
        try:
            byte_count = float(count)
        except (TypeError, ValueError):
            continue
        if isinstance(name, str) and name and math.isfinite(byte_count) and byte_count > 0:
            values.append((name, byte_count))
    total = sum(value for _, value in values)
    if total <= 0:
        return category_color, False
    category_lab = _rgb_to_oklab(category_color)
    mixed = [component * 0.40 for component in category_lab]
    for language, byte_count in values:
        language_lab = _rgb_to_oklab(_language_color(language))
        weight = 0.60 * byte_count / total
        for index, component in enumerate(language_lab):
            mixed[index] += component * weight
    return _oklab_to_hex(mixed), True


def star_luminosity(stars: object) -> tuple[float, bool]:
    """Return the bounded logarithmic luminosity and whether real data exists."""
    count = _star_count(stars)
    if count is None:
        return 0.15, False
    fraction = min(1.0, math.log1p(count) / math.log1p(STAR_LUMINOSITY_REFERENCE))
    return round(0.15 + 0.85 * fraction, 4), True


def _star_count(value: object) -> int | None:
    """Parse an exact, non-negative repository star count without truncating."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        normalized = value.strip()
        if not normalized.isdecimal():
            return None
        return int(normalized)
    if not isinstance(value, float):
        return None
    try:
        numeric = value
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(numeric) or numeric < 0 or not numeric.is_integer():
        return None
    return int(numeric)


def _project_topics(project: Mapping[str, Any]) -> set[str]:
    source = project.get("github_topics") or project.get("topics") or project.get("aip_tags") or ()
    if not isinstance(source, (list, tuple, set)):
        return set()
    topics = {normalize_topic(value) for value in source}
    return {topic for topic in topics if topic and topic not in _GENERIC_TOPICS}


def _project_languages(project: Mapping[str, Any]) -> set[str]:
    value = project.get("languages") or ()
    if isinstance(value, Mapping):
        return {str(name).casefold() for name, count in value.items() if str(name).strip() and _positive_number(count)}
    if isinstance(value, (list, tuple, set)):
        return {str(name).strip().casefold() for name in value if str(name).strip()}
    return set()


def _positive_number(value: object) -> bool:
    try:
        return float(value) > 0
    except (TypeError, ValueError, OverflowError):
        return False


def _language_bytes(project: Mapping[str, Any]) -> object:
    for key in ("language_bytes", "languages_bytes", "language_distribution_bytes"):
        if key in project:
            return project.get(key)
    return None


def _stars(project: Mapping[str, Any]) -> object:
    for key in ("stargazers_count", "star_count", "stars"):
        if key in project:
            return project.get(key)
    return None


def _category_names(categories: Iterable[object] | Mapping[str, Any], projects: Sequence[Mapping[str, Any]]) -> list[str]:
    # A constellation represents a category that actually has projects.
    # Including the full taxonomy made empty categories appear as zero-project
    # constellations on the map even though they had no members.
    names = {str(project.get("category") or "Unclassified").strip() for project in projects}
    if not names:
        if isinstance(categories, Mapping):
            categories = categories.get("categories", ())
        for item in categories:
            name = item.get("name") or item.get("category") if isinstance(item, Mapping) else item
            if name:
                names.add(str(name).strip())
    return sorted(names, key=str.casefold)


def _category_center(category: str) -> tuple[float, float, float]:
    return tuple(value * 250.0 for value in _stable_unit_vector("category-center:" + category.casefold()))  # type: ignore[return-value]


def _content_signature(category: str, topics: set[str], text_terms: set[str]) -> str:
    canonical = json.dumps([category.casefold(), sorted(topics), sorted(text_terms)], ensure_ascii=False, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _saved_position(value: object) -> tuple[float, float, float] | None:
    if not isinstance(value, Mapping):
        return None
    position = value.get("xyz") or value.get("position")
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        return None
    try:
        xyz = tuple(float(part) for part in position)
    except (TypeError, ValueError, OverflowError):
        return None
    return xyz if all(math.isfinite(part) for part in xyz) else None


class _StarSpacing:
    """Reserve existing positions and place new stars without spatial collisions."""

    def __init__(self) -> None:
        self.cells: dict[tuple[int, int, int], list[tuple[float, float, float]]] = defaultdict(list)

    @staticmethod
    def _cell(xyz: Sequence[float]) -> tuple[int, int, int]:
        return tuple(math.floor(value / MIN_STAR_SEPARATION) for value in xyz)

    def reserve(self, xyz: tuple[float, float, float]) -> None:
        self.cells[self._cell(xyz)].append(xyz)

    def available(self, xyz: tuple[float, float, float]) -> bool:
        x, y, z = self._cell(xyz)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for other in self.cells.get((x + dx, y + dy, z + dz), ()):
                        if sum((a - b) ** 2 for a, b in zip(xyz, other)) < MIN_STAR_SEPARATION ** 2:
                            return False
        return True

    def place(self, preferred: Sequence[float], project_id: int) -> tuple[float, float, float]:
        origin = tuple(round(value, 3) for value in preferred)
        if self.available(origin):
            self.reserve(origin)
            return origin
        # A deterministic expanding search leaves existing stars fixed.
        attempt = 1
        while True:
            direction = _stable_unit_vector(f"star-spacing:{project_id}:{attempt}")
            radius = (MIN_STAR_SEPARATION + 0.01) * math.sqrt(attempt)
            candidate = tuple(round(origin[axis] + direction[axis] * radius, 3) for axis in range(3))
            if self.available(candidate):
                self.reserve(candidate)
                return candidate
            attempt += 1


def _weighted_jaccard(left: set[str], right: set[str], weights: Mapping[str, float]) -> float:
    if not left and not right:
        return 0.0
    union = left | right
    denominator = sum(weights.get(item, 1.0) for item in union)
    if denominator <= 0:
        return 0.0
    return sum(weights.get(item, 1.0) for item in left & right) / denominator


def _cosine(left: Mapping[str, float], right: Mapping[str, float], left_norm: float, right_norm: float) -> float:
    if left_norm <= 0 or right_norm <= 0:
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    dot = sum(value * right.get(term, 0.0) for term, value in left.items())
    return max(0.0, min(1.0, dot / (left_norm * right_norm)))


def _sample_posting(posting: Sequence[int], project_id: int, token: str, limit: int) -> list[int]:
    """Select a reproducible small window from a possibly very common feature."""
    if len(posting) <= limit + 1:
        return list(posting)
    seed = int.from_bytes(sha256(f"{token}:{project_id}".encode("utf-8")).digest()[:8], "big")
    start = seed % len(posting)
    result: list[int] = []
    for offset in range(limit + 1):
        candidate = posting[(start + offset) % len(posting)]
        result.append(candidate)
    return result


def _build_connections(
    ids: Sequence[int], topics: Sequence[set[str]], text_vectors: Sequence[Mapping[str, float]],
    text_norms: Sequence[float], languages: Sequence[set[str]], categories: Sequence[str],
    topic_weights: Mapping[str, float], text_weights: Mapping[str, float],
) -> tuple[list[list[float | int]], list[int]]:
    count = len(ids)
    degrees = [0] * count
    if count < 2:
        return [], degrees
    postings: dict[str, list[int]] = defaultdict(list)
    category_members: dict[str, list[int]] = defaultdict(list)
    for index in range(count):
        category_members[categories[index]].append(index)
        for item in topics[index]:
            postings["t:" + item].append(index)
        for item in text_vectors[index]:
            postings["d:" + item].append(index)
        for item in languages[index]:
            postings["l:" + item].append(index)
    category_offsets = {
        project_index: offset
        for members in category_members.values()
        for offset, project_index in enumerate(members)
    }

    top_candidates: list[list[tuple[float, int]]] = [[] for _ in range(count)]
    proposed: dict[tuple[int, int], float] = {}
    candidate_limit = 32
    for index in range(count):
        candidate_indices: set[int] = set()
        feature_keys: list[str] = []
        feature_keys.extend("t:" + term for term in sorted(topics[index], key=lambda value: (-topic_weights.get(value, 0), value)))
        feature_keys.extend("d:" + term for term in sorted(text_vectors[index], key=lambda value: (-text_weights.get(value, 0), value)))
        feature_keys.extend("l:" + term for term in sorted(languages[index]))
        for feature in feature_keys:
            for candidate in _sample_posting(postings[feature], ids[index], feature, 10):
                if candidate != index:
                    candidate_indices.add(candidate)
            if len(candidate_indices) >= candidate_limit:
                break
        members = category_members[categories[index]]
        if len(members) > 1:
            offset = category_offsets[index]
            for delta in (1, -1, 2, -2, 3, -3, 4, -4):
                candidate = members[(offset + delta) % len(members)]
                if candidate != index:
                    candidate_indices.add(candidate)
        # A tiny deterministic global ring is the last candidate source for
        # single-project categories with no shared topics or description terms.
        for delta in (1, -1, 2, -2):
            candidate = (index + delta) % count
            if candidate != index:
                candidate_indices.add(candidate)
        if len(candidate_indices) > candidate_limit:
            ordered = sorted(candidate_indices, key=lambda candidate: (
                0 if topics[index] & topics[candidate] else 1,
                0 if set(text_vectors[index]) & set(text_vectors[candidate]) else 1,
                sha256(f"{ids[index]}:{ids[candidate]}".encode()).digest(),
            ))[:candidate_limit]
            candidate_indices = set(ordered)

        ranked: list[tuple[float, int]] = []
        for other in candidate_indices:
            components: list[tuple[float, float]] = []
            if topics[index] or topics[other]:
                components.append((0.60, _weighted_jaccard(topics[index], topics[other], topic_weights)))
            if text_vectors[index] and text_vectors[other]:
                components.append((0.25, _cosine(text_vectors[index], text_vectors[other], text_norms[index], text_norms[other])))
            components.append((0.10, 1.0 if categories[index] == categories[other] else 0.0))
            if languages[index] and languages[other]:
                components.append((0.05, _weighted_jaccard(languages[index], languages[other], {})))
            weight = sum(item[0] for item in components)
            score = sum(component_weight * value for component_weight, value in components) / weight if weight else 0.0
            ranked.append((score, other))
        ranked.sort(key=lambda pair: (-pair[0], ids[pair[1]]))
        top_candidates[index] = ranked[:8]
        for score, other in ranked[:5]:
            edge = (min(index, other), max(index, other))
            proposed[edge] = max(score, proposed.get(edge, 0.0))

    edges: dict[tuple[int, int], float] = {}
    for (left, right), score in sorted(proposed.items(), key=lambda item: (-item[1], ids[item[0][0]], ids[item[0][1]])):
        if degrees[left] < MAX_CONNECTIONS and degrees[right] < MAX_CONNECTIONS:
            edges[(left, right)] = score
            degrees[left] += 1
            degrees[right] += 1

    # Every project must remain connected to at least one peer. First use its
    # best local candidates; if all are saturated, rewire the weakest existing
    # edge so the degree ceiling is preserved without inventing a strong score.
    for index in range(count):
        if degrees[index]:
            continue
        chosen = next((other for _, other in top_candidates[index]
                       if degrees[other] < MAX_CONNECTIONS and (min(index, other), max(index, other)) not in edges), None)
        if chosen is not None:
            edge = (min(index, chosen), max(index, chosen))
            score = next((value for value, other in top_candidates[index] if other == chosen), 0.0)
            edges[edge] = score
            degrees[index] += 1
            degrees[chosen] += 1
            continue
        chosen_edge = min(edges, key=lambda edge: (edges[edge], ids[edge[0]], ids[edge[1]]), default=None)
        if chosen_edge is None:
            # For a two-project catalog this cannot be reached; retain a clear
            # failure should malformed candidate generation ever violate that.
            raise ValueError("Could not construct a non-isolated universe graph")
        del edges[chosen_edge]
        left, right = chosen_edge
        degrees[left] -= 1
        degrees[right] -= 1
        for endpoint in (left, right):
            edge = (min(index, endpoint), max(index, endpoint))
            edges[edge] = 0.0
            degrees[index] += 1
            degrees[endpoint] += 1

    if any(degree > MAX_CONNECTIONS for degree in degrees):
        raise ValueError("Universe graph exceeds the five-connection limit")
    if any(degree == 0 for degree in degrees):
        raise ValueError("Universe graph contains an isolated project")
    output = [[left, right, round(max(0.0, min(1.0, score)), 4)]
              for (left, right), score in sorted(edges.items(), key=lambda item: (ids[item[0][0]], ids[item[0][1]]))]
    return output, degrees


def _extend_connections(
    ids: Sequence[int], topics: Sequence[set[str]], text_vectors: Sequence[Mapping[str, float]],
    text_norms: Sequence[float], languages: Sequence[set[str]], categories: Sequence[str],
    topic_weights: Mapping[str, float], text_weights: Mapping[str, float],
    previous_layout: Mapping[str | int, Any],
) -> tuple[list[list[float | int]], list[int]] | None:
    """Reuse a validated cached graph and connect only newly added projects.

    Return None for legacy, incomplete, or incompatible caches so the caller
    can perform a full graph build safely.
    """
    if not previous_layout:
        return None
    index_by_id = {project_id: index for index, project_id in enumerate(ids)}
    cached: dict[int, Mapping[str, Any]] = {}
    for key, value in previous_layout.items():
        try:
            project_id = int(key)
        except (TypeError, ValueError, OverflowError):
            return None
        if project_id not in index_by_id or not isinstance(value, Mapping) or not isinstance(value.get("neighbors"), list):
            return None
        cached[project_id] = value
    edges: dict[tuple[int, int], float] = {}
    degrees = [0] * len(ids)
    for project_id, value in cached.items():
        left = index_by_id[project_id]
        for neighbor in value["neighbors"]:
            try:
                other_id, score = neighbor
                right, score = index_by_id[int(other_id)], float(score)
            except (TypeError, ValueError, KeyError, OverflowError):
                return None
            edge = (left, right)
            if left >= right or ids[right] not in cached or edge in edges or not math.isfinite(score) or not 0 <= score <= 1:
                return None
            edges[edge] = score
            degrees[left] += 1
            degrees[right] += 1
    if any(degree > MAX_CONNECTIONS for degree in degrees):
        return None
    old_indices = {index_by_id[project_id] for project_id in cached}
    if len(cached) > 1 and any(degrees[index] == 0 for index in old_indices):
        return None

    def similarity(left: int, right: int) -> float:
        parts = [(0.10, float(categories[left] == categories[right]))]
        if topics[left] or topics[right]:
            parts.append((0.60, _weighted_jaccard(topics[left], topics[right], topic_weights)))
        if text_vectors[left] and text_vectors[right]:
            parts.append((0.25, _cosine(text_vectors[left], text_vectors[right], text_norms[left], text_norms[right])))
        if languages[left] and languages[right]:
            parts.append((0.05, _weighted_jaccard(languages[left], languages[right], {})))
        return sum(weight * score for weight, score in parts) / sum(weight for weight, _ in parts)

    postings: dict[str, list[int]] = defaultdict(list)
    if len(old_indices) < len(ids):
        for index in range(len(ids)):
            for term in topics[index]:
                postings["t:" + term].append(index)
            postings["c:" + categories[index]].append(index)
    for index in range(len(ids)):
        if index in old_indices or len(ids) < 2:
            continue
        candidates: set[int] = set()
        for feature in sorted("t:" + term for term in topics[index]) + ["c:" + categories[index]]:
            candidates.update(_sample_posting(postings[feature], ids[index], feature, 12))
        # A global fallback also covers uncommon categories and saturated samples.
        candidates.update(_sample_posting(range(len(ids)), ids[index], "global", 16))
        available = [other for other in candidates if other != index and degrees[other] < MAX_CONNECTIONS]
        if not available:
            available = [other for other in range(len(ids)) if other != index and degrees[other] < MAX_CONNECTIONS][:16]
        ranked = heapq.nsmallest(
            3, ((similarity(index, other), other) for other in available),
            key=lambda item: (-item[0], ids[item[1]]),
        )
        for score, other in ranked[:3]:
            if degrees[index] >= MAX_CONNECTIONS:
                break
            edge = (min(index, other), max(index, other))
            if edge not in edges:
                edges[edge] = round(score, 4)
                degrees[index] += 1
                degrees[other] += 1
        if not degrees[index]:
            # A saturated graph needs only a local edge replacement. Keep both
            # former endpoints connected and leave the rest of the graph intact.
            eligible = (edge for edge in edges if degrees[edge[0]] > 1 and degrees[edge[1]] > 1)
            weakest = min(eligible, key=lambda edge: (edges[edge], ids[edge[0]], ids[edge[1]]), default=None)
            if weakest is None:
                return None
            del edges[weakest]
            left, right = weakest
            degrees[left] -= 1
            degrees[right] -= 1
            other = max(weakest, key=lambda candidate: (similarity(index, candidate), -ids[candidate]))
            edges[(min(index, other), max(index, other))] = round(similarity(index, other), 4)
            degrees[index] += 1
            degrees[other] += 1
    if len(ids) > 1 and any(degree == 0 for degree in degrees):
        return None
    return [[left, right, score] for (left, right), score in sorted(edges.items())], degrees


def build_universe(
    catalog: Mapping[str, Any], categories: Iterable[object] | Mapping[str, Any],
    *, previous_layout: Mapping[str | int, Any] | None = None,
) -> dict[str, Any]:
    """Build the compact, reproducible map and its validation metrics."""
    raw_projects = catalog.get("projects")
    if not isinstance(raw_projects, list):
        raise ValueError("Catalog must contain a projects list")
    projects: list[dict[str, Any]] = []
    seen: set[int] = set()
    for raw in raw_projects:
        if not isinstance(raw, Mapping):
            raise ValueError("Every catalog project must be an object")
        try:
            project_id = int(raw["repository_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Every project needs a numeric GitHub repository ID") from exc
        if project_id <= 0 or project_id in seen:
            raise ValueError("Repository IDs must be positive and unique")
        seen.add(project_id)
        project = dict(raw)
        project["repository_id"] = project_id
        project["category"] = str(project.get("category") or "Unclassified").strip()
        projects.append(project)
    projects.sort(key=lambda item: item["repository_id"])

    category_names = _category_names(categories, projects)
    category_colors = {name: _category_color(name) for name in category_names}
    category_centers = {name: _category_center(name) for name in category_names}
    ids = [int(project["repository_id"]) for project in projects]
    cached_layout = previous_layout or {}
    input_hashes = []
    feature_rows = []
    topic_sets, text_sets, language_sets = [], [], []
    for project in projects:
        digest = sha256(json.dumps(project, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        input_hashes.append(digest)
        saved = cached_layout.get(str(project["repository_id"]), cached_layout.get(project["repository_id"]))
        features = saved.get("features") if isinstance(saved, Mapping) and saved.get("inputHash") == digest else None
        if (isinstance(features, Mapping) and all(isinstance(features.get(key), list)
                and all(isinstance(item, str) for item in features[key]) for key in ("topics", "text", "languages"))):
            topic_set, text_set, language_set = (set(features[key]) for key in ("topics", "text", "languages"))
        else:
            topic_set = _project_topics(project)
            text_set = _tokens(project.get("description") or project.get("github_description"))
            language_set = _project_languages(project)
        topic_sets.append(topic_set)
        text_sets.append(text_set)
        language_sets.append(language_set)
        feature_rows.append({"topics": sorted(topic_set), "text": sorted(text_set), "languages": sorted(language_set)})
    category_values = [str(project["category"]) for project in projects]
    previous_layout = previous_layout or {}
    cached_ids = set()
    for key, value in previous_layout.items():
        try:
            project_id = int(key)
        except (TypeError, ValueError, OverflowError):
            continue
        if project_id in seen and _saved_position(value) is not None and isinstance(value.get("neighbors"), list):
            cached_ids.add(project_id)
    incremental = bool(cached_ids) and len(cached_ids) == len(previous_layout)
    if incremental:
        # Stable unit weights avoid recalculating catalog-wide document
        # frequencies on each submission. Existing graph scores are retained.
        topic_weights: dict[str, float] = {}
        text_weights: dict[str, float] = {}
    else:
        topic_df = Counter(topic for values in topic_sets for topic in values)
        text_df = Counter(term for values in text_sets for term in values)
        total = max(1, len(projects))
        broad_limit = max(64, int(total * 0.20))
        topic_weights = {term: math.log((total + 1) / (frequency + 1)) + 1.0
                         for term, frequency in topic_df.items() if frequency <= broad_limit}
        text_weights = {term: math.log((total + 1) / (frequency + 1)) + 1.0
                        for term, frequency in text_df.items() if frequency <= broad_limit}

    text_vectors: list[dict[str, float]] = []
    text_norms: list[float] = []
    topic_vectors: list[tuple[float, float, float]] = []
    for index, project in enumerate(projects):
        selected_text = sorted(
            (term for term in text_sets[index] if incremental or term in text_weights),
            key=lambda term: (-text_weights.get(term, 1.0), term),
        )[:12]
        vector = {term: text_weights.get(term, 1.0) for term in selected_text}
        text_vectors.append(vector)
        text_norms.append(math.sqrt(sum(value * value for value in vector.values())))
        if incremental and ids[index] in cached_ids:
            topic_vectors.append((0.0, 0.0, 0.0))
            continue
        sums = [0.0, 0.0, 0.0]
        for term in topic_sets[index]:
            weight = topic_weights.get(term, 1.0 if incremental else 0.0)
            if weight:
                direction = _stable_unit_vector("topic:" + term)
                for axis in range(3):
                    sums[axis] += direction[axis] * weight
        for term in selected_text[:6]:
            weight = text_weights.get(term, 1.0) * 0.22
            direction = _stable_unit_vector("description:" + term)
            for axis in range(3):
                sums[axis] += direction[axis] * weight
        norm = math.sqrt(sum(value * value for value in sums))
        if norm <= 1e-12:
            sums = list(_stable_unit_vector(f"project:{ids[index]}"))
        else:
            sums = [value / norm for value in sums]
        topic_vectors.append((sums[0], sums[1], sums[2]))

    graph_inputs = (ids, topic_sets, text_vectors, text_norms, language_sets, category_values, topic_weights, text_weights)
    graph = _extend_connections(*graph_inputs, previous_layout)
    connections, degrees = graph if graph is not None else _build_connections(*graph_inputs)
    spacing = _StarSpacing()
    reserved: dict[int, tuple[float, float, float]] = {}
    # Reserve every retained star before placing any new one, including IDs
    # that sort after a new project. Metadata changes leave positions stable.
    for project_id in ids:
        saved = previous_layout.get(str(project_id), previous_layout.get(project_id))
        xyz = _saved_position(saved)
        if xyz is not None:
            xyz = tuple(round(value, 3) for value in xyz)
            reserved[project_id] = xyz
            spacing.reserve(xyz)
    stars: list[dict[str, Any]] = []
    layout: dict[str, dict[str, Any]] = {}
    language_coverage = 0
    star_coverage = 0
    for index, project in enumerate(projects):
        project_id = ids[index]
        category = category_values[index]
        signature = _content_signature(category, topic_sets[index], text_sets[index])
        if project_id in reserved:
            xyz = reserved[project_id]
        else:
            center = category_centers[category]
            theme = topic_vectors[index]
            jitter = _stable_unit_vector(f"star-jitter:{project_id}")
            preferred = tuple(center[axis] + theme[axis] * 92.0 + jitter[axis] * 8.0 for axis in range(3))
            xyz = spacing.place(preferred, project_id)
        saved = previous_layout.get(str(project_id), previous_layout.get(project_id))
        layout[str(project_id)] = {"signature": signature, "xyz": list(xyz), "neighbors": [],
                                   "inputHash": input_hashes[index], "features": feature_rows[index]}
        cached_star = saved.get("star") if isinstance(saved, Mapping) and saved.get("inputHash") == input_hashes[index] else None
        if (isinstance(cached_star, Mapping)
                and all(key in cached_star for key in ("color", "languageBytesAvailable", "starCount", "luminosity", "starCountAvailable"))
                and cached_star.get("id") == project_id and cached_star.get("xyz") == list(xyz)):
            color = cached_star["color"]
            has_language_bytes = bool(cached_star["languageBytesAvailable"])
            repository_star_count = cached_star["starCount"]
            luminosity = cached_star["luminosity"]
            has_stars = bool(cached_star["starCountAvailable"])
        else:
            color, has_language_bytes = blended_star_color(category, _language_bytes(project))
            repository_star_count = _star_count(_stars(project))
            luminosity, has_stars = star_luminosity(repository_star_count)
        language_coverage += int(has_language_bytes)
        star_coverage += int(has_stars)
        project_name = str(project.get("name") or project.get("full_name") or project.get("url") or project_id).strip()
        stars.append({
            "id": project_id, "name": project_name[:160], "xyz": list(xyz), "color": color,
            "luminosity": luminosity, "category": category,
            "starCount": repository_star_count,
            "languageBytesAvailable": has_language_bytes,
            "starCountAvailable": has_stars,
        })
        layout[str(project_id)]["star"] = dict(stars[-1])

    # Cache each edge once using repository IDs so insertions can change array
    # indices without changing existing connections.
    for left, right, score in connections:
        layout[str(ids[int(left)])]["neighbors"].append([ids[int(right)], score])

    top_star_ids = {
        int(star["id"])
        for star in sorted(
            (item for item in stars if item["starCountAvailable"]),
            key=lambda item: (-int(item["starCount"]), int(item["id"])),
        )[:20]
    }
    for star in stars:
        star["topStar"] = int(star["id"]) in top_star_ids

    category_counts = Counter(category_values)
    category_summary = []
    for name in category_names:
        category_summary.append({
            "name": name, "id": name.casefold(), "color": category_colors[name],
            "center": [round(value, 3) for value in category_centers[name]], "count": category_counts[name],
        })
    degrees_nonempty = [degree for degree in degrees if degree]
    summary = {
        "projectCount": len(projects), "constellationCount": len(category_names),
        "connectionCount": len(connections), "minimumDegree": min(degrees_nonempty, default=0),
        "maximumDegree": max(degrees, default=0),
        "averageDegree": round(sum(degrees) / len(degrees), 3) if degrees else 0.0,
        "isolatedCount": sum(degree == 0 for degree in degrees),
        "languageBytesCoverage": language_coverage, "starCountCoverage": star_coverage,
        "topStarCount": len(top_star_ids),
        "missingLanguageBytes": len(projects) - language_coverage,
        "missingStarCounts": len(projects) - star_coverage,
    }
    return {
        "formatVersion": FORMAT_VERSION,
        "catalogVersion": str(catalog.get("generated_at") or ""),
        "stars": stars, "connections": connections,
        "constellations": category_summary, "summary": summary,
        "layout": layout,
    }
