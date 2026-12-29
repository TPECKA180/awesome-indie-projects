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
  let scores = new Map();
  let dictionary = [];
  const selectedTags = new Set();
  let debounce;
  let startRetry = 0, starting = false;
  const siteMeta = document.querySelector?.('meta[name="aip-site-version"]');
  let fileDescriptors = new Map();
  function versionedUrl(value) {
    const url = new URL(value, document.baseURI);
    if (siteMeta) url.searchParams.set("aip_v", siteMeta.content);
    return url.href;
  }
  async function checkDigest(buffer, expected) {
    if (!expected || !globalThis.crypto?.subtle) return;
    const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", buffer));
    const actual = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    if (actual !== expected) throw new Error("Catalog files belong to different site versions. Please retry after deployment.");
  }

  const byId = (id) => document.getElementById(id);
  const uiText = (english, russian) => document.documentElement?.lang === "ru" ? russian : english;
  const normalize = (value) => String(value || "").normalize("NFKC").toLocaleLowerCase().trim();
  const terms = (value) => {
    const text = normalize(value);
    const words = text.match(/[\p{L}\p{N}_+#.]{2,}/gu) || [];
    for (const run of text.match(/[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]+/gu) || []) {
      if (Array.from(run).length <= 16) {
        const chars = Array.from(run);
        for (let i = 0; i + 1 < chars.length; i++) words.push(chars.slice(i, i + 2).join(""));
        for (let i = 0; i + 2 < chars.length; i++) words.push(chars.slice(i, i + 3).join(""));
      }
    }
    return [...new Set(words)];
  };
  const FIELD_NAMES = ["name", "description", "category", "topics", "languages", "license"];
  const FIELD_WEIGHTS = [3, 1, 2, 2, 2, 0.5];
  const NEGATION = new Set(["without", "except", "excluding", "exclude", "not", "без", "кроме", "исключая", "исключить", "не", "sin", "excepto", "ohne", "außer", "sans", "sauf", "sem", "exceto", "不含", "不要", "なし", "以外", "없이", "제외", "senza", "escluso"]);
  const CONDITION_TERMS = new Set(["free", "paid", "subscription", "internet", "offline", "ads", "account", "бесплатно", "платно", "подписки", "подписка", "интернета", "интернет", "офлайн", "рекламы", "реклама", "регистрации", "gratis", "gratuito", "suscripción", "internet", "desconectado", "anuncios", "cuenta", "kostenlos", "kostenfrei", "bezahlt", "abo", "offline", "werbung", "anmeldung", "gratuit", "payant", "abonnement", "hors", "ligne", "publicité", "compte", "grátis", "pago", "assinatura", "anúncios", "conta", "免费", "收费", "订阅", "互联网", "离线", "广告", "账号", "無料", "有料", "サブスクリプション", "インターネット", "オフライン", "広告", "登録", "무료", "유료", "구독", "인터넷", "오프라인", "광고", "계정", "pagato", "abbonamento", "annunci", "account"]);
  const STOP = new Set(["the", "a", "an", "for", "with", "that", "which", "i", "need", "want", "looking", "find", "me", "please", "program", "software", "tool", "app", "мне", "нужна", "нужен", "нужно", "программа", "программу", "для", "которая", "который", "чтобы", "хочу", "найти", "сделать", "пожалуйста", "una", "un", "para", "con", "que", "necesito", "ein", "eine", "für", "mit", "und", "ich", "brauche", "logiciel", "pour", "avec", "je", "cherche", "une", "um", "uma", "quero", "preciso", "一个", "需要", "软件", "程序", "想要", "の", "ため", "ソフト", "프로그램", "위한", "필요", "per", "cerco", "voglio"]);
  const levenshteinAtMostOne = (a, b) => {
    if (Math.abs(a.length - b.length) > 1 || a.length < 5 || b.length < 5) return false;
    let i = 0, j = 0, edits = 0;
    while (i < a.length && j < b.length) {
      if (a[i] === b[j]) { i++; j++; continue; }
      if (++edits > 1) return false;
      if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; }
    }
    return edits + (i < a.length || j < b.length ? 1 : 0) <= 1;
  };
  const lightStem = (token) => token.length > 4 && token.endsWith("s") ? token.slice(0, -1) : token;
  function parseQuery(value) {
    const raw = terms(String(value || "").slice(0, 512));
    const positive = [], negative = [], unknown = [];
    let excluding = false;
    for (const token of raw) {
      if (NEGATION.has(token)) { excluding = true; continue; }
      if (CONDITION_TERMS.has(token)) { unknown.push(token); continue; }
      if (STOP.has(token)) continue;
      (excluding ? negative : positive).push(token);
    }
    return { positive: [...new Set(positive)], negative: [...new Set(negative)], unknown: [...new Set(unknown)] };
  }
  function expandedTerms(query) {
    const expanded = query.positive.map((term) => ({term, weight:1}));
    const normalizedQuery = normalize(byId("search").value);
    const inputTokens = new Set(terms(normalizedQuery).flatMap((token) => [token, lightStem(token)]));
    const concepts = [];
    for (const concept of dictionary) {
      const languageTerms = concept.terms || {};
      const matchedLanguages = Object.entries(languageTerms).filter(([, phrases]) =>
        phrases.some((phrase) => normalizedQuery.includes(normalize(phrase)) ||
          terms(phrase).filter((token) => !STOP.has(token)).every((token) => inputTokens.has(lightStem(token))))
      ).map(([language]) => language);
      if (!matchedLanguages.length) continue;
      const phrases = [...new Set([...matchedLanguages, "en"].flatMap((language) => languageTerms[language] || []))];
      const alternatives = [];
      phrases.forEach((phrase, index) => {
        const phraseTerms = terms(phrase).filter((token) => !STOP.has(token) && !query.negative.includes(token));
        if (!phraseTerms.length) return;
        const phraseId = concept.id + ":" + index;
        const uniqueTerms = [...new Set(phraseTerms)];
        alternatives.push({id:phraseId, size:uniqueTerms.length});
        for (const token of uniqueTerms) {
          for (const variant of new Set([token, lightStem(token)])) expanded.push({
            term:variant,
            phraseToken:token,
            weight:0.55 * Number(concept.confidence || 0.7),
            conceptId:concept.id,
            phraseId,
            phraseSize:uniqueTerms.length,
          });
        }
      });
      if (alternatives.length) {
        concepts.push({id:concept.id, alternatives});
      }
    }
    return {terms:expanded.slice(0, 100), concepts};
  }
  const segment = (value) => {
    const prefix = Array.from(normalize(value)).slice(0, 2).join("") || "_";
    if (/^[a-z0-9]{1,2}$/.test(prefix)) return prefix;
    return "u" + Array.from(prefix).map((character) => character.codePointAt(0).toString(16)).join("-");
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
    const relative = url.startsWith(rawBase + "/") ? url.slice(rawBase.length + 1) : "";
    const expected = relative === "manifest.json" ? siteMeta?.dataset.catalogSha256 : fileDescriptors.get(relative)?.sha256;
    let response, buffer;
    if (globalThis.AIPSiteUpdate?.fetchBytes) {
      ({ response, buffer } = await globalThis.AIPSiteUpdate.fetchBytes(versionedUrl(url), expected, maxBytes, signal));
    } else {
      response = await fetch(versionedUrl(url), { signal, cache: "no-cache", headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("Catalog request failed: " + response.status);
      buffer = await response.arrayBuffer();
      if (buffer.byteLength > maxBytes) throw new Error("Catalog JSON exceeds the 4 MB safety limit");
      await checkDigest(buffer, expected);
    }
    const headerBytes = Number(response.headers.get("Content-Length")) || 0;
    const value = JSON.parse(new TextDecoder().decode(buffer));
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
  function filterConceptMatches(concepts) {
    if (!concepts?.length) return;
    for (const [location, item] of scores) {
      const satisfiesEveryConcept = concepts.every((concept) =>
        concept.alternatives.some((phrase) => (item.phraseMatches?.get(phrase.id)?.size || 0) >= phrase.size)
      );
      if (!satisfiesEveryConcept) scores.delete(location);
    }
  }
  async function searchPostings(queryTerms, mode, signal, concepts = []) {
    scores = new Map();
    const positiveQueries = queryTerms.filter((item) => !item.negative);
    const negativeQueries = queryTerms.filter((item) => item.negative);
    if (!positiveQueries.length && !negativeQueries.length) return null;
    if (!positiveQueries.length) {
      for (let location = 0; location < manifest.count; location++) scores.set(location, {score:0, matched:new Set(), reasonFields:new Set()});
    }
    if (!manifest.ranking_segments) {
      const sets = [];
      for (const query of positiveQueries) {
        const shard = await indexSegment("search", query.term, signal);
        const found = new Set();
        for (const [word, rows] of Object.entries(shard)) if (word.startsWith(query.term)) addLocations(found, rows);
        sets.push(found);
      }
      const legacy = positiveQueries.length
        ? new Set(sets.flatMap((set) => [...set]))
        : new Set(Array.from({length: manifest.count}, (_, index) => index));
      for (const location of legacy) scores.set(location, {score:1, matched:new Set(), reasonFields:new Set(), phraseMatches:new Map()});
      for (let index = 0; index < positiveQueries.length; index++) {
        const query = positiveQueries[index];
        if (!query.phraseId) continue;
        for (const location of sets[index]) {
          const item = scores.get(location);
          if (item) {
            const phraseTerms = item.phraseMatches.get(query.phraseId) || new Set();
            phraseTerms.add(query.phraseToken || query.term);
            item.phraseMatches.set(query.phraseId, phraseTerms);
          }
        }
      }
      for (const query of negativeQueries) {
        const shard = await indexSegment("search", query.term, signal);
        const excluded = new Set();
        for (const [word, rows] of Object.entries(shard)) if (word === query.term || word.startsWith(query.term)) addLocations(excluded, rows);
        for (const location of excluded) legacy.delete(location);
      }
      filterConceptMatches(concepts);
      return new Set(scores.keys());
    }
    const total = Math.max(1, Number(manifest.count) || 1);
    const ranking = manifest.ranking || {};
    for (const query of positiveQueries) {
      const descriptor = manifest.ranking_segments?.[segment(query.term)];
      if (!descriptor) continue;
      const key = rawBase + "/" + descriptor.path;
      const shard = await getJson(key, signal, indexCache, key, 8, MAX_INDEX_CACHE_BYTES);
      for (const [word, rows] of Object.entries(shard)) {
        const exact = word === query.term;
        const prefix = word.startsWith(query.term);
        const fuzzy = !exact && !prefix && levenshteinAtMostOne(word, query.term);
        if (!exact && !prefix && !fuzzy) continue;
        const matchWeight = (exact ? 1 : prefix ? 0.72 : 0.48) * Number(query.weight || 1);
        const idf = Math.log(1 + (total - rows.length + 0.5) / (rows.length + 0.5));
        for (const row of rows) {
          const [block, offset, ...values] = row;
          const location = block * manifest.block_size + offset;
          const frequencies = values.slice(0, FIELD_NAMES.length);
          const lengths = values.slice(FIELD_NAMES.length, FIELD_NAMES.length * 2);
          let weightedFrequency = 0;
          FIELD_NAMES.forEach((field, index) => {
            const avg = Number(ranking.average_lengths?.[field]) || 1;
            const b = Number(ranking.b ?? 0.75);
            const normalizedTf = Number(frequencies[index] || 0) / (1 - b + b * Number(lengths[index] || 0) / avg);
            weightedFrequency += Number(ranking.fields?.[field] ?? FIELD_WEIGHTS[index]) * normalizedTf;
          });
          const k1 = Number(ranking.k1 || 1.2);
          const score = idf * weightedFrequency * (k1 + 1) / (weightedFrequency + k1) * matchWeight;
          const item = scores.get(location) || {score: 0, matched: new Set(), reasonFields: new Set(), phraseMatches:new Map()};
          item.score += score;
          item.matched.add(query.term);
          if (query.phraseId) {
            const phraseTerms = item.phraseMatches.get(query.phraseId) || new Set();
            phraseTerms.add(query.phraseToken || query.term);
            item.phraseMatches.set(query.phraseId, phraseTerms);
          }
          frequencies.forEach((frequency, index) => { if (frequency) item.reasonFields.add(FIELD_NAMES[index]); });
          scores.set(location, item);
        }
      }
    }
    for (const term of queryTerms.filter((item) => item.negative).map((item) => item.term)) {
      const shard = await indexSegment("search", term, signal);
      const excluded = new Set();
      for (const [word, rows] of Object.entries(shard)) if (word === term || word.startsWith(term)) addLocations(excluded, rows);
      for (const location of excluded) scores.delete(location);
    }
    filterConceptMatches(concepts);
    return new Set(scores.keys());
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
    const parsedQuery = parseQuery(byId("search").value);
    const analysis = expandedTerms(parsedQuery);
    const queryTerms = analysis.terms.map((item) => ({...item, negative:false}));
    for (const term of parsedQuery.negative) queryTerms.push({term, weight:1, negative:true});
    const tags = [...new Set([...selectedTags, ...byId("topic").value.split(/[,\s]+/).map(normalize).filter(Boolean)])];
    const mode = byId("match-mode").checked ? "or" : "and";
    const status = byId("search-status");
    status.textContent = uiText("Searching the catalog…", "Ищу в каталоге…");
    try {
      let found = await searchPostings(queryTerms, "or", signal, analysis.concepts);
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
      matches = found === null ? null : [...found].sort((a, b) => (scores.get(b)?.score || 0) - (scores.get(a)?.score || 0) || a - b);
      totalMatches = found === null ? manifest.count : matches.length;
      await renderPage(signal);
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = uiText(`Search unavailable: ${error.message}`, `Поиск недоступен: ${error.message}`);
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
      info.textContent = [...project.github_topics, ...project.aip_tags, ...project.languages, project.license?.spdx_id || "Unknown",
        uiText("Verification: ", "Проверка: ") + (project.verification_status || "Unknown")].join(" · ");
      const explanation = document.createElement("p");
      explanation.className = "small";
      const why = scores.get(blockNumber * manifest.block_size + offset);
      if (why?.reasonFields?.size) {
        const fields = [...why.reasonFields].map((field) => ({name:"названию", description:"описанию", category:"категории", topics:"темам", languages:"языкам", license:"лицензии"}[field] || field));
        explanation.textContent = uiText("Matched in " + [...why.reasonFields].join(", ") + "; ranked by fielded text relevance.", "Совпадение по " + fields.join(", ") + "; сортировка по текстовой релевантности.");
      } else {
        explanation.textContent = uiText("Matched by the selected catalog filters.", "Совпадение по выбранным фильтрам каталога.");
      }
      row.append(link, category, description, info, explanation);
      list.append(row);
    }
    if (!locations.length) {
      const row = document.createElement("li"); row.className = "empty"; row.textContent = uiText("No projects matched these filters.", "По этим фильтрам проекты не найдены."); list.append(row);
    }
    const totalPages = Math.max(1, Math.ceil(totalMatches / PAGE_SIZE));
    byId("page-status").textContent = uiText(`${totalMatches} results · ${page + 1} / ${totalPages}`, `${totalMatches} результатов · ${page + 1} / ${totalPages}`);
    byId("previous-page").disabled = page <= 0;
    byId("next-page").disabled = page + 1 >= totalPages;
    const unknownConstraint = parseQuery(byId("search").value).unknown.length > 0;
    byId("search-status").textContent = uiText(
      manifest.count + " projects indexed; " + totalMatches + " ranked result(s)." +
        (unknownConstraint ? " Some requested conditions are not verified by catalog data." : ""),
      "В индексе " + manifest.count + " проектов; найдено: " + totalMatches + "." +
        (unknownConstraint ? " Некоторые условия не подтверждены данными каталога." : "")
    );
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
    if (starting) return;
    starting = true;
    clearTimeout(startRetry); startRetry = 0;
    try {
      rawBase = new URL("data/catalog/direct", document.baseURI).toString().replace(/\/$/, "");
      const manifestUrl = rawBase + "/manifest.json";
      manifest = await getJson(manifestUrl, new AbortController().signal, indexCache, manifestUrl, 8, MAX_INDEX_CACHE_BYTES);
      if (manifest.schema_version !== 1 || !Number.isInteger(manifest.block_count) || !manifest.segments) throw new Error("unsupported catalog index");
      fileDescriptors = new Map((manifest.files || []).map((item) => [item.path, item]));
      if (manifest.dictionary?.path) {
        const key = rawBase + "/" + manifest.dictionary.path;
        try { dictionary = (await getJson(key, new AbortController().signal, indexCache, key, 8, MAX_INDEX_CACHE_BYTES)).concepts || []; }
        catch (_) { dictionary = []; }
      }
      const initialQuery = new URLSearchParams(globalThis.location?.search || "").get("q");
      if (initialQuery && !globalThis.AIPSiteUpdate?.restored?.catalog) byId("search").value = initialQuery;
      for (const tag of globalThis.AIPSiteUpdate?.restored?.tags || []) selectedTags.add(tag);
      renderSelectedTags();
      await runSearch();
    } catch (error) {
      byId("search-status").textContent = `Catalog could not load: ${error.message}. Try again later.`;
      startRetry = setTimeout(() => { if (document.visibilityState === "visible" && navigator.onLine !== false) start(); else startRetry = setTimeout(start, 60000); }, 60000);
    } finally { starting = false; }
  }
  byId("catalogFilters").addEventListener("submit", (event) => {
    event.preventDefault();
    if (globalThis.history && globalThis.location) {
      const url = new URL(globalThis.location.href);
      const query = byId("search").value.trim();
      if (query) url.searchParams.set("q", query); else url.searchParams.delete("q");
      globalThis.history.pushState(null, "", url.toString());
    }
    runSearch();
  });
  globalThis.addEventListener?.("popstate", () => {
    byId("search").value = new URLSearchParams(globalThis.location?.search || "").get("q") || "";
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
  document.addEventListener?.("aip:languagechange", () => { if (manifest) runSearch(); });
  globalThis.addEventListener?.("online", () => { if (startRetry) start(); });
  globalThis.addEventListener?.("aip:save-site-state", (event) => {
    event.detail.tags = [...selectedTags];
    event.detail.catalog = true;
  });
  start();
})();
