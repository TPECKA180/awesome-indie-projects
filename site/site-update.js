/* AIP static-site updates. Loaded before the page's deferred scripts. */
(() => {
  "use strict";
  const validVersion = (value) => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  const retryDelay = (attempts) => attempts >= 2 ? Infinity : attempts === 1 ? 180000 : 0;
  if (typeof module !== "undefined" && module.exports) module.exports = { validVersion, retryDelay };
  if (typeof window === "undefined" || typeof document === "undefined") return;
  const meta = document.querySelector('meta[name="aip-site-version"]');
  const script = document.currentScript;
  if (!meta || !script || !validVersion(meta.content)) return;
  const version = meta.content;
  const marker = new URL("site-version.json", script.src);
  const storageKey = "aip-site-update:" + marker.pathname;
  const attemptKey = storageKey + ":attempt";
  const stateKey = storageKey + ":state";
  const read = (key) => { try { return JSON.parse(sessionStorage.getItem(key) || "null"); } catch (_) { return null; } };
  const write = (key, value) => { try { sessionStorage.setItem(key, JSON.stringify(value)); return true; } catch (_) { return false; } };
  const remove = (key) => { try { sessionStorage.removeItem(key); } catch (_) {} };
  let restored = null;
  const initialUrl = new URL(location.href);
  if (initialUrl.searchParams.has("__aip_refresh")) {
    const saved = read(stateKey);
    initialUrl.searchParams.delete("__aip_refresh");
    if (saved && saved.url && new URL(saved.url, location.href).origin === location.origin &&
        new URL(saved.url, location.href).pathname === location.pathname) {
      restored = saved.extra || {};
      history.replaceState(history.state, "", saved.url);
      for (const [id, value] of Object.entries(saved.controls || {})) {
        const element = document.getElementById(id);
        if (!element || !value || typeof value !== "object") continue;
        if (typeof value.checked === "boolean") element.checked = value.checked;
        if (typeof value.value === "string") element.value = value.value;
      }
      if (saved.target === version) { remove(stateKey); remove(attemptKey); }
    } else {
      history.replaceState(history.state, "", initialUrl.href);
    }
  }
  async function fetchBytes(value, expected, maxBytes, signal) {
    let lastError;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const url = new URL(value, document.baseURI);
        if (attempt) url.searchParams.set("aip_retry", String(Date.now()));
        const response = await fetch(url.href, { signal, cache: attempt ? "no-store" : "force-cache", headers: { Accept: "application/json" } });
        if (!response.ok) throw new Error("Data request failed: " + response.status);
        if (maxBytes && Number(response.headers.get("Content-Length")) > maxBytes) throw new Error("Data exceeds the size limit.");
        const buffer = await response.arrayBuffer();
        if (maxBytes && buffer.byteLength > maxBytes) throw new Error("Data exceeds the size limit.");
        if (expected && globalThis.crypto?.subtle) {
          const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", buffer));
          const actual = Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
          if (actual !== expected) throw new Error("Data belongs to a different deployment.");
        }
        return { buffer, response };
      } catch (error) {
        lastError = error;
        if (signal?.aborted || navigator.onLine === false || attempt === 2) throw error;
        await new Promise((resolve) => setTimeout(resolve, attempt ? 4000 : 1000));
      }
    }
    throw lastError;
  }
  window.AIPSiteUpdate = { version, restored, fetchBytes };
  let lastInteraction = Date.now(), pending = null, checking = false, navigating = false, notice = null;
  const touch = () => { lastInteraction = Date.now(); };
  for (const event of ["pointerdown", "keydown", "input", "change", "wheel", "touchstart"]) {
    document.addEventListener(event, touch, { passive: true, capture: true });
  }
  document.addEventListener("pointermove", (event) => { if (event.buttons) touch(); }, { passive: true });
  const isEditing = () => {
    const active = document.activeElement;
    return !!active && (active.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName));
  };
  function showNotice() {
    if (notice || !document.body) return;
    notice = document.createElement("aside");
    notice.setAttribute("role", "status");
    notice.style.cssText = "position:fixed;bottom:16px;right:16px;z-index:2147483647;max-width:320px;padding:12px 16px;border:1px solid #687398;border-radius:12px;background:#172031;color:#fff;font:14px/1.4 system-ui;box-shadow:0 4px 20px #0005";
    const ru = document.documentElement.lang === "ru";
    const label = document.createElement("span");
    label.textContent = ru ? "Доступно обновление сайта. " : "A site update is available. ";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = ru ? "Обновить" : "Update";
    button.style.cssText = "margin-left:8px;cursor:pointer;padding:5px 10px;border-radius:6px";
    button.addEventListener("click", () => { if (pending) refresh(true); });
    notice.append(label, button);
    document.body.append(notice);
  }
  function refresh(manual) {
    if (!pending || navigating) return;
    if (!manual) {
      if (document.visibilityState !== "visible" || isEditing() || Date.now() - lastInteraction < 20000) return;
      if (!window.dispatchEvent(new CustomEvent("aip:before-site-update", { cancelable: true }))) return;
      const attempt = read(attemptKey);
      if (attempt && attempt.target === pending &&
          (attempt.count >= 2 || Date.now() - attempt.time < retryDelay(attempt.count))) return;
    }
    const controls = {};
    for (const element of document.querySelectorAll("#catalogFilters input[id], #catalogFilters select[id], #catalogFilters textarea[id], #home-search input[id], #home-search textarea[id]")) {
      if (element.type === "file") continue;
      controls[element.id] = { value: element.value, checked: element.checked };
    }
    const extra = {};
    window.dispatchEvent(new CustomEvent("aip:save-site-state", { detail: extra }));
    const saved = write(stateKey, { target: pending, url: location.href, controls, extra });
    if (!saved && !manual) { showNotice(); return; }
    const previous = read(attemptKey);
    write(attemptKey, { target: pending, count: previous && previous.target === pending ? previous.count + 1 : 1, time: Date.now() });
    const url = new URL(location.href);
    url.searchParams.set("__aip_refresh", pending + "-" + Date.now());
    navigating = true;
    location.replace(url.href);
  }
  async function check() {
    if (checking || navigating || document.visibilityState !== "visible" || navigator.onLine === false) return;
    checking = true;
    try {
      const url = new URL(marker.href);
      url.searchParams.set("probe", String(Date.now()));
      const response = await fetch(url.href, { cache: "no-store", headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const data = await response.json();
      if (data.schema_version !== 1 || !validVersion(data.version)) return;
      if (data.version === version) { pending = null; if (notice) { notice.remove(); notice = null; } return; }
      if (pending !== data.version) { pending = data.version; showNotice(); }
      refresh(false);
    } catch (_) {
      // Keep the loaded page and its data when the network is unavailable.
    } finally { checking = false; }
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); });
  window.addEventListener("online", check);
  window.addEventListener("focus", check);
  window.addEventListener("pageshow", check);
  setInterval(check, 60000);
  setInterval(() => { if (pending) refresh(false); }, 2000);
  check();
})();
