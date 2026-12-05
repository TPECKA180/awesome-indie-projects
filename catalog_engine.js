(() => {
  "use strict";
  const PAGE_SIZE = 20;
  const blockCache = new Map();
  const indexCache = new Map();
  let manifest;
  let rawBase;
  let controller;
  let page = 0;
  let matches = [];
  let debounce;

  const byId = (id) => document.getElementById(id);
  const normalize = (value) => String(value || "").normalize("NFKC").toLocaleLowerCase().trim();
  const terms = (value) => normalize(value).match(/[\p{L}\p{N}_+#.]{2,}/gu) || [];
  const segment = (value) => {
    const prefix = normalize(value).slice(0, 2) || "_";
    return /^[a-z0-9]{1,2}$/.test(prefix) ? prefix : "_";
  };
  function boundedSet(cache, key, value, limit) {
    cache.delete(key);
    cache.set(key, value);
    while (cache.size > limit) cache.delete(cache.keys().next().value);
    return value;
  }
  async function getJson(url, signal, cache, key, limit) {
    if (cache.has(key)) {
      const value = cache.get(key);
      boundedSet(cache, key, value, limit);
      return value;
    }
    const response = await fetch(url, { signal, cache: "force-cache", headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`Catalog request failed (${response.status})`);
    const value = await response.json();
    return boundedSet(cache, key, value, limit);
  }
  function descriptor(kind, value) {
    return manifest.segments[kind]?.[segment(value)];
  }
  async function indexSegment(kind, value, signal) {
    const item = descriptor(kind, value);
    if (!item) return {};
    const key = `${rawBase}/${item.path}`;
    return getJson(key, signal, indexCache, key, 8);
  }
  function addLocations(target, rows) {
    for (const [block, offset] of rows || []) target.add(`${block}:${offset}`);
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
    const tags = byId("topic").value.split(",").map(normalize).filter(Boolean);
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
      matches = found === null
        ? Array.from({ length: manifest.count }, (_, index) => `${Math.floor(index / manifest.block_size)}:${index % manifest.block_size}`)
        : [...found];
      matches.sort((a, b) => {
        const [ab, ao] = a.split(":").map(Number); const [bb, bo] = b.split(":").map(Number);
        return ab - bb || ao - bo;
      });
      await renderPage(signal);
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = `Search unavailable: ${error.message}`;
    }
  }
  async function renderPage(signal) {
    const start = page * PAGE_SIZE;
    const locations = matches.slice(start, start + PAGE_SIZE).map((value) => value.split(":").map(Number));
    const blocksNeeded = [...new Set(locations.map(([block]) => block))];
    const loaded = new Map();
    await Promise.all(blocksNeeded.map(async (blockNumber) => {
      const blockId = `b${String(blockNumber).padStart(6, "0")}`;
      const url = `${rawBase}/blocks/${blockId}.json`;
      loaded.set(blockNumber, await getJson(url, signal, blockCache, url, 6));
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
    const totalPages = Math.max(1, Math.ceil(matches.length / PAGE_SIZE));
    byId("page-status").textContent = `${matches.length} results · ${page + 1} / ${totalPages}`;
    byId("previous-page").disabled = page <= 0;
    byId("next-page").disabled = page + 1 >= totalPages;
    byId("search-status").textContent = `${manifest.count} projects indexed; loaded ${locations.length} result(s) across ${blocksNeeded.length} data block(s).`;
  }
  async function suggest(inputId, kind, listId) {
    if (!manifest) return;
    const query = normalize(byId(inputId).value.split(",").pop());
    if (query.length < 1) return;
    try {
      const values = await indexSegment(kind, query, new AbortController().signal);
      const list = byId(listId); list.replaceChildren();
      Object.keys(values).filter((value) => value.includes(query)).sort().slice(0, 30).forEach((value) => {
        const option = document.createElement("option"); option.value = value; list.append(option);
      });
    } catch (_) { /* suggestions are optional; the submitted filter remains usable */ }
  }
  async function start() {
    try {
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
      manifest = await response.json();
      if (manifest.schema_version !== 1 || !Number.isInteger(manifest.block_count) || !manifest.segments) throw new Error("unsupported catalog index");
      await runSearch();
    } catch (error) {
      byId("search-status").textContent = `Catalog could not load: ${error.message}. Try again later.`;
    }
  }
  byId("catalogFilters").addEventListener("submit", (event) => { event.preventDefault(); runSearch(); });
  byId("previous-page").addEventListener("click", () => { if (page > 0) { page--; renderPage(controller.signal).catch(() => {}); } });
  byId("next-page").addEventListener("click", () => { if ((page + 1) * PAGE_SIZE < matches.length) { page++; renderPage(controller.signal).catch(() => {}); } });
  byId("topic").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(() => suggest("topic", "tags", "tag-options"), 180); });
  byId("language").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(() => suggest("language", "languages", "language-options"), 180); });
  byId("license").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(() => suggest("license", "licenses", "license-options"), 180); });
  start();
})();
