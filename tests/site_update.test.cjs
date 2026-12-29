const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(path.join(__dirname, "../site/site-update.js"), "utf8");
const old = "a".repeat(64), next = "b".repeat(64);
const flush = () => new Promise((resolve) => setImmediate(resolve));

function browser({ version = old, latest = next, storage = new Map(), href = "https://example.test/a/catalog.html?q=video#results" } = {}) {
  let now = 1000000, target = null, online = true, fail = false, responseVersion = latest;
  const timers = [], requests = [], fields = { search: { id: "search", tagName: "INPUT", value: "video" } };
  class Bus {
    constructor() { this.handlers = new Map(); }
    addEventListener(name, fn) { const list = this.handlers.get(name) || []; list.push(fn); this.handlers.set(name, list); }
    dispatchEvent(event) { for (const fn of this.handlers.get(event.type) || []) fn(event); return !event.defaultPrevented; }
  }
  class Event { constructor(type, options = {}) { this.type = type; Object.assign(this, options); } preventDefault() { this.defaultPrevented = true; } }
  const window = new Bus(), document = new Bus();
  const location = { href, get origin() { return new URL(this.href).origin; }, get pathname() { return new URL(this.href).pathname; },
    replace(url) { target = url; } };
  const history = { state: null, replaceState(_, __, url) { location.href = url; } };
  const element = () => ({ style: {}, setAttribute() {}, addEventListener() {}, append() {}, remove() {} });
  Object.assign(document, { currentScript: { src: "https://example.test/a/site-update.js?aip_v=123" },
    visibilityState: "visible", activeElement: null, documentElement: { lang: "ru" }, body: { append() {} },
    querySelector: () => ({ content: version }), querySelectorAll: () => Object.values(fields),
    getElementById: (id) => fields[id], createElement: element });
  const context = { window, document, location, history, URL, CustomEvent: Event,
    navigator: { get onLine() { return online; } },
    sessionStorage: { getItem: (key) => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: (key) => storage.delete(key) },
    Date: class extends Date { static now() { return now; } },
    setInterval: (fn, delay) => timers.push({ fn, delay }),
    fetch: async (url, options) => { requests.push({ url, options }); if (fail) throw Error("offline");
      return { ok: true, json: async () => ({ schema_version: 1, version: responseVersion }) }; } };
  vm.runInNewContext(source, context);
  return { window, document, location, fields, storage, requests, timers,
    get target() { return target; }, advance: (ms) => { now += ms; },
    timer: (ms) => timers.find((item) => item.delay === ms).fn(),
    offline: () => { online = false; }, online: () => { online = true; },
    fail: (value) => { fail = value; }, latest: (value) => { responseVersion = value; } };
}

test("new deployment waits for editing, saves state and restores the original address", async () => {
  const b = browser();
  b.document.activeElement = b.fields.search;
  b.window.addEventListener("aip:save-site-state", (event) => { event.detail.tags = ["video"]; event.detail.catalog = true; });
  await flush();
  assert.equal(b.requests[0].options.cache, "no-store");
  assert.match(b.requests[0].url, /probe=/);
  b.advance(25000); b.timer(2000); assert.equal(b.target, null);
  b.document.activeElement = null; b.timer(2000); assert.ok(b.target);
  const fresh = browser({ version: next, latest: next, storage: b.storage, href: b.target });
  await flush();
  assert.equal(fresh.location.href, "https://example.test/a/catalog.html?q=video#results");
  assert.equal(fresh.fields.search.value, "video");
  assert.equal(fresh.window.AIPSiteUpdate.restored.tags[0], "video");
  assert.equal(fresh.target, null);
});

test("deployment lag is retried once with backoff and never loops", async () => {
  const first = browser(); await flush(); first.advance(21000); first.timer(2000);
  const second = browser({ storage: first.storage, href: first.target }); await flush();
  second.advance(30000); second.timer(2000); assert.equal(second.target, null);
  second.advance(180000); second.timer(2000); assert.ok(second.target);
  const third = browser({ storage: first.storage, href: second.target }); await flush();
  third.advance(900000); third.timer(2000); assert.equal(third.target, null);
});

test("offline and hidden tabs keep their data and check again on reconnection", async () => {
  const b = browser({ latest: old }); await flush();
  b.offline(); const count = b.requests.length; await b.timer(60000); assert.equal(b.requests.length, count);
  b.online(); b.fail(true); b.window.dispatchEvent({ type: "online" }); await flush(); assert.equal(b.target, null);
  b.fail(false); b.latest(next); b.document.visibilityState = "hidden";
  b.timer(60000); const hiddenCount = b.requests.length;
  b.document.visibilityState = "visible"; b.document.dispatchEvent({ type: "visibilitychange" }); await flush();
  assert.ok(b.requests.length > hiddenCount);
  b.window.addEventListener("aip:before-site-update", (event) => event.preventDefault());
  b.advance(30000); b.timer(2000); assert.equal(b.target, null);
});
