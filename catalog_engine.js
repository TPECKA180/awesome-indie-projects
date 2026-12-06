(() => {
  "use strict";
  const PAGE_SIZE = 20;
  const MAX_INDEX_CACHE_BYTES = 4 * 1024 * 1024;
  const MAX_BLOCK_CACHE_BYTES = 4 * 1024 * 1024;
  const blockCache = new Map();
  const indexCache = new Map();
  let manifest;
  let rawBase;
  let controller;
  let page = 0;
  let matches = [];
  let totalMatches = 0;
  const selectedTags = new Set();
  let debounce;

  const byId = (id) => document.getElementById(id);
  const initialQuery = new URLSearchParams(window.location.search).get("q") || "";
  const normalize = (value) => String(value || "").normalize("NFKC").toLocaleLowerCase().trim();
  const terms = (value) => normalize(value).match(/[\p{L}\p{N}_+#.]{2,}/gu) || [];
  const segment = (value) => {
    const prefix = normalize(value).slice(0, 2) || "_";
    return /^[a-z0-9]{1,2}$/.test(prefix) ? prefix : "_";
  };
  function boundedSet(cache, key, value, limit, maxBytes, bytes) {
    const previous = cache.get(key);
    if (previous) cache._bytes = Math.max(0, (cache._bytes || 0) - previous.bytes);
    cache.delete(key);
    if (bytes <= maxBytes) {
      cache.set(key, { value, bytes });
      cache._bytes = (cache._bytes || 0) + bytes;
    }
    while (cache.size > limit || (cache._bytes || 0) > maxBytes) {
      const oldest = cache.keys().next().value;
      const removed = cache.get(oldest);
      cache._bytes = Math.max(0, (cache._bytes || 0) - removed.bytes);
      cache.delete(oldest);
    }
    return value;
  }
  async function getJson(url, signal, cache, key, limit, maxBytes) {
    if (cache.has(key)) {
      const entry = cache.get(key);
      boundedSet(cache, key, entry.value, limit, maxBytes, entry.bytes);
      return entry.value;
    }
    const response = await fetch(url, { signal, cache: "force-cache", headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`Catalog request failed (${response.status})`);
    const headerBytes = Number(response.headers.get("Content-Length")) || 0;
    if (headerBytes > maxBytes) throw new Error("Catalog JSON exceeds the 4 MB safety limit");
    const value = await response.json();
    const bytes = headerBytes || JSON.stringify(value).length * 2;
    return boundedSet(cache, key, value, limit, maxBytes, bytes);
  }
  function descriptor(kind, value) {
    return manifest.segments[kind]?.[segment(value)];
  }
  async function indexSegment(kind, value, signal) {
    const item = descriptor(kind, value);
    if (!item) return {};
    const key = `${rawBase}/${item.path}`;
    return getJson(key, signal, indexCache, key, 8, MAX_INDEX_CACHE_BYTES);
  }
  function addLocations(target, rows) {
    for (const [block, offset] of rows || []) target.add(block * manifest.block_size + offset);
    return target;
  }
  async function searchPostings(queryTerms, mode, signal) {
    const termSets = [];
    for (const query of queryTerms) {
      const shard = await indexSegment("search", query, signal);
      const found = new Set();
      for (const [word, rows] of Object.entries(shard)) {
        if (word.startsWith(query)) addLocations(found, rows);
      }
      termSets.push(found);
    }
    if (!termSets.length) return null;
    if (mode === "or") return new Set(termSets.flatMap((set) => [...set]));
    termSets.sort((a, b) => a.size - b.size);
    return termSets.slice(1).reduce((left, right) => new Set([...left].filter((value) => right.has(value))), termSets[0]);
  }
  async function facetPostings(kind, value, signal) {
    if (!value) return null;
    const shard = await indexSegment(kind, value, signal);
    return addLocations(new Set(), shard[normalize(value)] || []);
  }
  function intersect(left, right) {
    if (right === null) return left;
    if (left === null) return right;
    const [small, large] = left.size <= right.size ? [left, right] : [right, left];
    return new Set([...small].filter((item) => large.has(item)));
  }
  async function runSearch() {
    if (!manifest) return;
    if (controller) controller.abort();
    controller = new AbortController();
    const signal = controller.signal;
    page = 0;
    const queryTerms = terms(byId("search").value);
    const tags = [...new Set([...selectedTags, ...byId("topic").value.split(/[,\s]+/).map(normalize).filter(Boolean)])];
    const mode = byId("match-mode").checked ? "or" : "and";
    const status = byId("search-status");
    status.textContent = "Searching the catalog…";
    try {
      let found = await searchPostings(queryTerms, "and", signal);
      if (tags.length) {
        const tagSets = [];
        for (const tag of tags) tagSets.push(await facetPostings("tags", tag, signal));
        const tagged = mode === "or"
          ? new Set(tagSets.flatMap((set) => [...(set || [])]))
          : tagSets.reduce((left, right) => intersect(left, right), tagSets[0]);
        found = intersect(found, tagged);
      }
      for (const [kind, id] of [["categories", "category"], ["languages", "language"], ["licenses", "license"]]) {
        found = intersect(found, await facetPostings(kind, byId(id).value, signal));
      }
      matches = found === null ? null : [...found].sort((a, b) => a - b);
      totalMatches = found === null ? manifest.count : matches.length;
      await renderPage(signal);
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = `Search unavailable: ${error.message}`;
    }
  }
  async function renderPage(signal) {
    const start = page * PAGE_SIZE;
    const selected = matches === null
      ? Array.from({ length: Math.min(PAGE_SIZE, Math.max(0, totalMatches - start)) }, (_, offset) => start + offset)
      : matches.slice(start, start + PAGE_SIZE);
    const locations = selected.map((index) => [Math.floor(index / manifest.block_size), index % manifest.block_size]);
    const blocksNeeded = [...new Set(locations.map(([block]) => block))];
    const loaded = new Map();
    await Promise.all(blocksNeeded.map(async (blockNumber) => {
      const blockId = `b${String(blockNumber).padStart(6, "0")}`;
      const url = `${rawBase}/blocks/${blockId}.json`;
      loaded.set(blockNumber, await getJson(url, signal, blockCache, url, 6, MAX_BLOCK_CACHE_BYTES));
    }));
    const list = byId("projects");
    list.replaceChildren();
    for (const [blockNumber, offset] of locations) {
      const project = loaded.get(blockNumber)?.projects?.[offset];
      if (!project) continue;
      const row = document.createElement("li");
      const link = document.createElement("a");
      link.href = `projects/${encodeURIComponent(project.repository_id)}/`;
      link.textContent = project.name;
      const category = document.createElement("span");
      category.textContent = ` — ${project.category}`;
      const description = document.createElement("p");
      description.textContent = project.description;
      const info = document.createElement("p");
      info.className = "small";
      info.textContent = [...project.github_topics, ...project.aip_tags, ...project.languages, project.license?.spdx_id || "Unknown"].join(" · ");
      row.append(link, category, description, info);
      list.append(row);
    }
    if (!locations.length) {
      const row = document.createElement("li"); row.className = "empty"; row.textContent = "No projects matched these filters."; list.append(row);
    }
    const totalPages = Math.max(1, Math.ceil(totalMatches / PAGE_SIZE));
    byId("page-status").textContent = `${totalMatches} results · ${page + 1} / ${totalPages}`;
    byId("previous-page").disabled = page <= 0;
    byId("next-page").disabled = page + 1 >= totalPages;
    byId("search-status").textContent = `${manifest.count} projects indexed; loaded ${locations.length} result(s) across ${blocksNeeded.length} data block(s).`;
  }
  async function suggest(inputId, kind, listId) {
    if (!manifest) return;
    const query = normalize(byId(inputId).value.split(/[,\s]+/).pop());
    if (query.length < 1) return;
    try {
      let values;
      if (query.length === 1) {
        const matchingSegments = Object.keys(manifest.segments[kind] || {}).filter((key) => key.startsWith(segment(query)));
        const shards = await Promise.all(matchingSegments.map((key) => {
          const item = manifest.segments[kind][key];
          const url = `${rawBase}/${item.path}`;
          return getJson(url, new AbortController().signal, indexCache, url, 8, MAX_INDEX_CACHE_BYTES);
        }));
        values = Object.assign({}, ...shards);
      } else {
        values = await indexSegment(kind, query, new AbortController().signal);
      }
      const list = byId(listId); list.replaceChildren();
      Object.keys(values).filter((value) => value.includes(query)).sort().slice(0, 30).forEach((value) => {
        const option = document.createElement("option"); option.value = value; list.append(option);
      });
    } catch (_) { /* suggestions are optional; the submitted filter remains usable */ }
  }
  function renderSelectedTags() {
    const container = byId("selected-tags");
    container.replaceChildren();
    for (const tag of selectedTags) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.setAttribute("aria-label", `Remove tag ${tag}`);
      chip.append(document.createTextNode(tag));
      const remove = document.createElement("span"); remove.textContent = "×"; chip.append(remove);
      chip.addEventListener("click", () => { selectedTags.delete(tag); renderSelectedTags(); runSearch(); });
      container.append(chip);
    }
  }
  function addTag() {
    const input = byId("topic");
    const tags = input.value.split(/[,\s]+/).map(normalize).filter(Boolean);
    if (!tags.length) return;
    for (const tag of tags) selectedTags.add(tag);
    input.value = "";
    renderSelectedTags();
    runSearch();
  }
  async function start() {
    try {
      byId("search").value = initialQuery;
      const pointerResponse = await fetch("catalog-pointer.json", { cache: "no-store" });
      let revision = "";
      if (pointerResponse.ok) {
        const pointer = await pointerResponse.json();
        revision = pointer.revision || "";
      }
      if (!/^[0-9a-f]{40,64}$/.test(revision)) {
        // Branch is used only to discover the current immutable revision. All
        // subsequent data requests use the commit SHA, preventing mixed snapshots.
        const head = await fetch("https://api.github.com/repos/TPECKA180/awesome-indie-projects/commits/main", {
          cache: "no-store", headers: { Accept: "application/vnd.github+json" },
        });
        if (!head.ok) throw new Error(`revision lookup failed (${head.status})`);
        revision = (await head.json()).sha || "";
      }
      if (!/^[0-9a-f]{40,64}$/.test(revision)) throw new Error("invalid catalog revision");
      rawBase = `https://raw.githubusercontent.com/TPECKA180/awesome-indie-projects/${revision}/data/catalog/direct`;
      const response = await fetch(`${rawBase}/manifest.json`, { cache: "force-cache" });
      if (!response.ok) throw new Error(`manifest request failed (${response.status})`);
      const manifestBytes = Number(response.headers.get("Content-Length")) || 0;
      if (manifestBytes > MAX_INDEX_CACHE_BYTES) throw new Error("Catalog manifest exceeds the 4 MB safety limit");
      manifest = await response.json();
      if (manifest.schema_version !== 1 || !Number.isInteger(manifest.block_count) || !manifest.segments) throw new Error("unsupported catalog index");
      await runSearch();
    } catch (error) {
      byId("search-status").textContent = `Catalog could not load: ${error.message}. Try again later.`;
    }
  }
  byId("catalogFilters").addEventListener("submit", (event) => {
    event.preventDefault();
    const url = new URL(window.location.href);
    const query = byId("search").value.trim();
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    window.history.replaceState(null, "", url);
    runSearch();
  });
  byId("previous-page").addEventListener("click", () => { if (page > 0) { page--; renderPage(controller.signal).catch(() => {}); } });
  byId("next-page").addEventListener("click", () => { if ((page + 1) * PAGE_SIZE < totalMatches) { page++; renderPage(controller.signal).catch(() => {}); } });
  byId("topic").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(() => suggest("topic", "tags", "tag-options"), 180); });
  byId("topic").addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); addTag(); } });
  byId("topic").addEventListener("change", addTag);
  byId("add-tag").addEventListener("click", addTag);
  byId("language").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(() => suggest("language", "languages", "language-options"), 180); });
  byId("license").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(() => suggest("license", "licenses", "license-options"), 180); });
  start();
})();
