(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const lang = () => document.documentElement.lang === "ru" ? "ru" : "en";
  const text = (en, ru) => lang() === "ru" ? ru : en;
  const rootUrl = new URL("./", location.href);
  const siteMeta = document.querySelector('meta[name="aip-site-version"]');
  const state = { projects: [], stars: [], edges: [], byId: new Map(), starById: new Map(), shardCache: new Map(), catalogIndex: null, allProjectsPromise: null, searchMatches: null, searchGeneration: 0,
    visible: new Uint8Array(), activeCategory: new Set(), selected: null, comparison: null,
    raf: 0, lastFrame: 0, fps: 0, frames: 0, lastFpsTime: 0, speed: 180,
    camera: { position: [0, 0, 780], yaw: 0, pitch: 0 }, keys: new Set(), touch: new Set(), universeRotation: 0,
    pointer: null, mode: "galaxy", quality: "medium", autoLowResolution: false, target: null, orbit: false, orbitAngle: 0,
    cinematic: false, journey: false, journeyVisited: new Set(), journeyNextAt: 0, cameraFlight: null,
    reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches,
    manifest: null, gl: null, renderer: null, colors: [], starSizes: [], projectMap: new Map(),
    labelNodes: [], projectLabelNodes: [], filterTimer: 0, loadStarted: 0 };
  const savedFields = ["universe-search", "language-filter", "developer-filter", "star-filter",
    "hidden-gems", "newborn-stars", "archived-stars", "quality-select", "speed-control"];
  window.addEventListener("aip:before-site-update", (event) => {
    if (state.pointer || state.keys.size || state.touch.size || state.cameraFlight || state.journey || state.cinematic || state.orbit) event.preventDefault();
  });
  window.addEventListener("aip:save-site-state", (event) => {
    const fields = {};
    for (const id of savedFields) { const field = $(id); if (field) fields[id] = { value: field.value, checked: field.checked }; }
    event.detail.universe = { fields, categories: [...state.activeCategory], camera: state.camera,
      rotation: state.universeRotation, selected: state.selected };
  });

  const safeRepoUrl = (value) => {
    try { const url = new URL(String(value || "")); return url.protocol === "https:" && url.hostname === "github.com" ? url.href : ""; }
    catch (_) { return ""; }
  };
  const safeProjectUrl = (id) => Number.isSafeInteger(Number(id)) && Number(id) > 0 ? "projects/" + Number(id) + "/" : "catalog.html";
  const setStatus = (message) => { const node = $("map-status"); if (node) node.textContent = message || ""; };
  const showError = (error) => {
    $("load-state").hidden = true; $("universe-error").hidden = false;
    $("error-message").textContent = error && error.message ? error.message : text("Please use the regular catalog.", "Откройте обычный каталог.");
  };
  async function fetchJson(relative, expected) {
    const url = new URL(relative, rootUrl);
    if (siteMeta) url.searchParams.set("aip_v", siteMeta.content);
    const expectedHash = expected?.sha256 || (relative === "data/universe/manifest.json" ? siteMeta?.dataset.universeSha256 : "");
    let buffer;
    if (window.AIPSiteUpdate?.fetchBytes) {
      ({ buffer } = await window.AIPSiteUpdate.fetchBytes(url.href, expectedHash, expected?.bytes || 4194304));
    } else {
      const response = await fetch(url.href, { cache: "no-cache", headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("Data request failed: " + response.status + " · " + relative);
      buffer = await response.arrayBuffer();
    }
    if (expected && Number.isFinite(expected.bytes) && buffer.byteLength !== expected.bytes) throw new Error("Data size check failed: " + relative);
    if (expectedHash && globalThis.crypto?.subtle && !window.AIPSiteUpdate?.fetchBytes) {
      const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", buffer));
      const actual = Array.from(digest, (v) => v.toString(16).padStart(2, "0")).join("");
      if (actual !== expectedHash) throw new Error("Data integrity check failed: " + relative);
    }
    if (expected && expected.encoding === "base64+gzip") {
      if (typeof DecompressionStream !== "function") throw new Error("This browser cannot decompress the map data. Please use a current browser or return to the catalog.");
      const encoded = new TextDecoder().decode(buffer).trim();
      const binary = atob(encoded), compressed = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i++) compressed[i] = binary.charCodeAt(i);
      const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"));
      const expanded = await new Response(stream).arrayBuffer();
      if (Number.isFinite(expected.uncompressedBytes) && expanded.byteLength !== expected.uncompressedBytes) throw new Error("Decompressed data size check failed: " + relative);
      return JSON.parse(new TextDecoder().decode(expanded));
    }
    return JSON.parse(new TextDecoder().decode(buffer));
  }
  function validateUniverse(stars, edges, manifest) {
    if (!Array.isArray(stars) || stars.length !== manifest.projectCount) throw new Error("Project count does not match the map manifest.");
    const ids = new Set(); let previous = 0;
    for (const star of stars) {
      const id = Number(star.id);
      if (!Number.isSafeInteger(id) || id <= previous || !Array.isArray(star.xyz) || star.xyz.length !== 3 || !star.xyz.every(Number.isFinite)) throw new Error("Invalid or unordered project coordinates.");
      if (!/^#[0-9a-f]{6}$/i.test(star.color) || !Number.isFinite(star.luminosity) || star.luminosity < 0 || star.luminosity > 1) throw new Error("Invalid star appearance data.");
      if (typeof star.name !== "string" || !star.name.trim() || star.name.length > 160) throw new Error("A project star is missing its display name.");
      if (star.starCount !== null && (!Number.isSafeInteger(star.starCount) || star.starCount < 0)) throw new Error("A project star has an invalid GitHub star count.");
      if (typeof star.topStar !== "boolean") throw new Error("A project star is missing its popularity marker.");
      ids.add(id); previous = id;
    }
    if (!Array.isArray(edges) || edges.length !== manifest.connectionCount) throw new Error("Connection count does not match the map manifest.");
    const degrees = new Uint8Array(stars.length); let lastKey = "";
    for (const edge of edges) {
      if (!Array.isArray(edge) || edge.length < 2) throw new Error("Invalid map connection.");
      const a = Number(edge[0]), b = Number(edge[1]);
      if (!Number.isInteger(a) || !Number.isInteger(b) || a < 0 || b >= stars.length || a >= b) throw new Error("Invalid map connection endpoints.");
      const key = a + ":" + b;
      if (key === lastKey || (degrees[a] += 1) > 5 || (degrees[b] += 1) > 5) throw new Error("Map connection limit or duplicate check failed.");
      lastKey = key;
    }
    if (stars.length > 1 && degrees.some((degree) => degree < 1)) throw new Error("The map contains an isolated project.");
  }
  async function loadData() {
    const manifest = await fetchJson("data/universe/manifest.json"); state.manifest = manifest;
    let loadedBytes = 0;
    const totalBytes = Number(manifest.initialDataBytes) || 0;
    const progress = $("load-progress");
    const progressFetch = (path, descriptor) => fetchJson(path, descriptor).then((value) => {
      loadedBytes += Number(descriptor.bytes) || 0;
      progress.value = totalBytes ? Math.min(94, Math.round(loadedBytes / totalBytes * 94)) : 0;
      $("load-message").textContent = text("Loading map data", "Загружаем данные карты");
      return value;
    });
    const [starData, edgeData, catalogIndex] = await Promise.all([
      progressFetch("data/universe/" + manifest.files.stars.path, manifest.files.stars),
      progressFetch("data/universe/" + manifest.files.connections.path, manifest.files.connections),
      progressFetch("data/catalog/index.json", manifest.files.catalogIndex)
    ]);
    const stars = starData.stars, edges = edgeData.edges;
    validateUniverse(stars, edges, manifest);
    if (!Array.isArray(catalogIndex.categories) || Number(catalogIndex.count) !== stars.length) throw new Error("Catalog index is malformed or has a different project count.");
    state.catalogIndex = catalogIndex;
    const refs = new Set(catalogIndex.categories.flatMap((category) => (category.shards || []).map((item) => item.path)));
    for (let i = 0; i < stars.length; i++) {
      const star = stars[i];
      if (typeof star.catalogShard !== "string" || !refs.has(star.catalogShard) || !Number.isInteger(star.shardOffset)) throw new Error("A project is missing its catalog detail location.");
      state.starById.set(Number(star.id), i);
    }
    state.stars = stars; state.edges = edges; state.visible = new Uint8Array(stars.length); state.visible.fill(1);
    progress.value = totalBytes ? Math.round(loadedBytes / totalBytes * 100) : 0;
    return catalogIndex;
  }
  function shardReference(path) {
    for (const category of state.catalogIndex.categories) {
      const match = (category.shards || []).find((item) => item.path === path);
      if (match) return match;
    }
    return null;
  }
  async function loadShard(path) {
    if (state.shardCache.has(path)) return state.shardCache.get(path);
    const descriptor = shardReference(path); if (!descriptor) throw new Error("Catalog shard is not listed in the index.");
    const pending = fetchJson(path, descriptor).then((value) => {
      if (!Array.isArray(value.projects) || value.projects.length !== descriptor.count) throw new Error("Catalog shard count check failed.");
      return value.projects;
    });
    state.shardCache.set(path, pending);
    try { return await pending; } catch (error) { state.shardCache.delete(path); throw error; }
  }
  async function loadProject(id) {
    const numeric = Number(id); if (state.byId.has(numeric)) return state.byId.get(numeric);
    const index = state.starById.get(numeric); if (index === undefined) throw new Error("Project is not present in the map.");
    const star = state.stars[index], records = await loadShard(star.catalogShard), project = records[star.shardOffset];
    if (!project || Number(project.repository_id) !== numeric) throw new Error("Project detail does not match its star.");
    state.byId.set(numeric, project); state.projects.push(project); return project;
  }
  async function loadAllProjects() {
    if (state.allProjectsPromise) return state.allProjectsPromise;
    state.allProjectsPromise = (async () => {
      const references = state.catalogIndex.categories.flatMap((category) => category.shards || []), records = [];
      let completed = 0;
      const totalBytes = references.reduce((sum, item) => sum + (Number(item.bytes) || 0), 0);
      let loadedBytes = 0;
      for (let start = 0; start < references.length; start += 4) {
        const group = references.slice(start, start + 4);
        const loaded = await Promise.all(group.map((item) => loadShard(item.path)));
        for (let index = 0; index < loaded.length; index++) { records.push(...loaded[index]); completed++; loadedBytes += Number(group[index].bytes) || 0; }
        setStatus(text("Loading search details ", "Загружаем данные для поиска ") + Math.round(loadedBytes / Math.max(1, totalBytes) * 100) + "%");
      }
      if (records.length !== Number(state.catalogIndex.count)) throw new Error("Catalog search data is incomplete.");
      records.sort((a,b)=>Number(a.repository_id)-Number(b.repository_id));
      state.projects=records; state.byId.clear(); for(const project of records) state.byId.set(Number(project.repository_id),project);
      return records;
    })();
    try { return await state.allProjectsPromise; } catch (error) { state.allProjectsPromise=null; throw error; }
  }

  function shader(gl, type, source) {
    const item = gl.createShader(type); gl.shaderSource(item, source); gl.compileShader(item);
    if (!gl.getShaderParameter(item, gl.COMPILE_STATUS)) { const reason = gl.getShaderInfoLog(item); gl.deleteShader(item); throw new Error("WebGL shader: " + reason); }
    return item;
  }
  function program(gl, vertex, fragment) {
    const item = gl.createProgram(); gl.attachShader(item, shader(gl, gl.VERTEX_SHADER, vertex));
    gl.attachShader(item, shader(gl, gl.FRAGMENT_SHADER, fragment)); gl.linkProgram(item);
    if (!gl.getProgramParameter(item, gl.LINK_STATUS)) throw new Error("WebGL program: " + gl.getProgramInfoLog(item));
    return item;
  }
  function rotateUniversePoint(point) {
    const cosine = Math.cos(state.universeRotation), sine = Math.sin(state.universeRotation);
    return [cosine * point[0] + sine * point[2], point[1], -sine * point[0] + cosine * point[2]];
  }
  function starPointSize(star) {
    const count = star.starCount;
    if (!Number.isSafeInteger(count) || count < 0) return 2.8;
    const cappedCount = Math.min(count, 100000);
    return 2.8 + 22.4 * Math.log1p(cappedCount) / Math.log1p(100000);
  }
  const STAR_VERTEX = `#version 300 es
    in vec3 a_position; in vec4 a_color; in float a_size; in float a_alpha; in float a_priority;
    uniform mat4 u_view; uniform mat4 u_projection; uniform float u_rotation; uniform float u_pixelRatio; uniform float u_time; uniform float u_priorityPulse;
    out vec4 v_color; out float v_alpha; out float v_priority; out float v_beat;
    vec3 rotatePoint(vec3 p){float c=cos(u_rotation),s=sin(u_rotation);return vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z);}
    void main(){ vec3 world=rotatePoint(a_position); vec4 view=u_view*vec4(world,1.0); gl_Position=u_projection*view;
      float depth=max(90.0,-view.z); float beat=0.5+0.5*sin(u_time*2.35+world.x*0.017+world.y*0.009);
      float pulse=a_priority*u_priorityPulse*(0.04+0.06*beat);
      gl_PointSize=clamp(a_size*(1.0+pulse)*u_pixelRatio*540.0/depth,1.0,38.0);
      v_color=a_color; v_alpha=a_alpha; v_priority=a_priority; v_beat=beat; }
  `;
  const STAR_FRAGMENT = `#version 300 es
    precision highp float; in vec4 v_color; in float v_alpha; in float v_priority; in float v_beat; out vec4 outColor;
    void main(){ float d=length(gl_PointCoord-vec2(0.5))*2.0; if(d>1.0) discard;
      float core=1.0-smoothstep(0.10,0.44,d); float halo=(1.0-smoothstep(0.32,1.0,d))*(0.25+v_priority*0.55);
      vec3 color=mix(v_color.rgb,vec3(1.0,0.83,0.48),v_priority*0.58);
      float alpha=(core+halo*(1.0+v_priority*v_beat))*v_alpha;
      outColor=vec4(color*(0.75+core*0.9+v_priority*(0.25+0.65*v_beat)),alpha); }
  `;
  const LINE_VERTEX = `#version 300 es
    in vec3 a_position; in vec4 a_color; in float a_alpha; in float a_flow; in float a_strength;
    uniform mat4 u_view; uniform mat4 u_projection; uniform float u_rotation; out vec4 v_color; out float v_alpha; out float v_flow; out float v_strength;
    vec3 rotatePoint(vec3 p){float c=cos(u_rotation),s=sin(u_rotation);return vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z);}
    void main(){ gl_Position=u_projection*u_view*vec4(rotatePoint(a_position),1.0); v_color=a_color; v_alpha=a_alpha; v_flow=a_flow; v_strength=a_strength; }
  `;
  const LINE_FRAGMENT = `#version 300 es
    precision highp float; in vec4 v_color; in float v_alpha; in float v_flow; in float v_strength;
    uniform float u_time; uniform float u_effect; out vec4 outColor;
    void main(){ float forwardPulse=pow(max(0.0,1.0-abs(fract(v_flow-u_time*.17)-.5)*2.0),7.0);
      float reversePulse=pow(max(0.0,1.0-abs(fract(1.0-v_flow-u_time*.13)-.5)*2.0),7.0);
      float breathe=.72+.28*sin(u_time*.8+v_flow*5.2); float glow=(forwardPulse+reversePulse)*(.18+.45*v_strength)*u_effect;
      outColor=vec4(v_color.rgb*(.82+glow*1.6),v_color.a*v_alpha*(breathe+glow)); }
  `;
  const DUST_VERTEX = `#version 300 es
    in vec3 a_position; in float a_size; uniform mat4 u_view; uniform mat4 u_projection; uniform float u_pixelRatio;
    void main(){ vec4 v=u_view*vec4(a_position,1.0); gl_Position=u_projection*v; gl_PointSize=clamp(a_size*u_pixelRatio*360.0/max(180.0,-v.z),1.0,4.0); }
  `;
  const DUST_FRAGMENT = `#version 300 es
    precision highp float; out vec4 outColor; void main(){ float d=length(gl_PointCoord-vec2(.5)); if(d>.5) discard; outColor=vec4(.55,.70,1.0,(1.0-smoothstep(.15,.5,d))*.45); }
  `;
  function colorFloats(hex, alpha) { return [parseInt(hex.slice(1, 3), 16) / 255, parseInt(hex.slice(3, 5), 16) / 255, parseInt(hex.slice(5, 7), 16) / 255, alpha]; }
  function createBuffer(gl, data, usage) { const buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, data, usage || gl.STATIC_DRAW); return buffer; }
  function bindAttribute(gl, programId, name, buffer, size) {
    const location = gl.getAttribLocation(programId, name); if (location < 0) return;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.enableVertexAttribArray(location); gl.vertexAttribPointer(location, size, gl.FLOAT, false, 0, 0);
  }
  function initRenderer() {
    const canvas = $("universe-canvas");
    const gl = canvas.getContext("webgl2", { alpha: false, antialias: state.quality !== "low", powerPreference: "high-performance", preserveDrawingBuffer: true });
    if (!gl) throw new Error(text("This browser does not support WebGL 2.", "Этот браузер не поддерживает WebGL 2."));
    state.gl = gl;
    const starsProgram = program(gl, STAR_VERTEX, STAR_FRAGMENT), linesProgram = program(gl, LINE_VERTEX, LINE_FRAGMENT), dustProgram = program(gl, DUST_VERTEX, DUST_FRAGMENT);
    const starPositions = new Float32Array(state.stars.length * 3), starColors = new Float32Array(state.stars.length * 4), starSizes = new Float32Array(state.stars.length), starAlphas = new Float32Array(state.stars.length), starPriorities = new Float32Array(state.stars.length);
    state.stars.forEach((star, index) => {
      starPositions.set(star.xyz, index * 3); starColors.set(colorFloats(star.color, 1), index * 4);
      starPriorities[index] = star.topStar ? 1 : 0;
      starSizes[index] = starPointSize(star); starAlphas[index] = 0.96;
      state.colors[index] = star.color;
    });
    const starPositionBuffer = createBuffer(gl, starPositions), starColorBuffer = createBuffer(gl, starColors), starSizeBuffer = createBuffer(gl, starSizes), starAlphaBuffer = createBuffer(gl, starAlphas, gl.DYNAMIC_DRAW), starPriorityBuffer = createBuffer(gl, starPriorities);
    const edgePositions = new Float32Array(state.edges.length * 6), edgeColors = new Float32Array(state.edges.length * 8), edgeAlphas = new Float32Array(state.edges.length * 2), edgeFlow = new Float32Array(state.edges.length * 2), edgeStrength = new Float32Array(state.edges.length * 2);
    state.edges.forEach((edge, index) => {
      const offset = index * 6, leftColor = colorFloats(state.stars[edge[0]].color, 0.42), rightColor = colorFloats(state.stars[edge[1]].color, 0.42);
      edgePositions.set(state.stars[edge[0]].xyz, offset); edgePositions.set(state.stars[edge[1]].xyz, offset + 3);
      edgeColors.set(leftColor, index * 8); edgeColors.set(rightColor, index * 8 + 4);
      edgeAlphas[index * 2] = 0.32; edgeAlphas[index * 2 + 1] = 0.32;
      edgeFlow[index * 2] = 0; edgeFlow[index * 2 + 1] = 1;
      edgeStrength[index * 2] = edgeStrength[index * 2 + 1] = Number(edge[2] || 0);
    });
    const linePositionBuffer = createBuffer(gl, edgePositions), lineColorBuffer = createBuffer(gl, edgeColors), lineAlphaBuffer = createBuffer(gl, edgeAlphas, gl.DYNAMIC_DRAW), lineFlowBuffer = createBuffer(gl, edgeFlow), lineStrengthBuffer = createBuffer(gl, edgeStrength);
    const rand = (seed) => { let x = seed >>> 0; return () => { x = (x * 1664525 + 1013904223) >>> 0; return x / 4294967296; }; };
    const random = rand(0xA1F2026), dustCount = 6500;
    const dustPositions = new Float32Array(dustCount * 3), dustSizes = new Float32Array(dustCount);
    for (let i = 0; i < dustCount; i++) { dustPositions[i * 3] = (random() - .5) * 1800; dustPositions[i * 3 + 1] = (random() - .5) * 1200; dustPositions[i * 3 + 2] = (random() - .5) * 1800; dustSizes[i] = .7 + random() * 1.4; }
    const dustPositionBuffer = createBuffer(gl, dustPositions), dustSizeBuffer = createBuffer(gl, dustSizes);
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
    state.renderer = { canvas, starsProgram, linesProgram, dustProgram, starPositionBuffer, starColorBuffer, starSizeBuffer, starAlphaBuffer, starPriorityBuffer,
      linePositionBuffer, lineColorBuffer, lineAlphaBuffer, lineFlowBuffer, lineStrengthBuffer, dustPositionBuffer, dustSizeBuffer, starAlphas, edgeCount: state.edges.length, dustCount, starCount: state.stars.length };
  }

  function perspective(fov, aspect, near, far) {
    const f = 1 / Math.tan(fov / 2), nf = 1 / (near - far);
    return new Float32Array([f / aspect,0,0,0, 0,f,0,0, 0,0,(far+near)*nf,-1, 0,0,2*far*near*nf,0]);
  }
  function lookAt(eye, center, up0) {
    const norm = (v) => { const n=Math.hypot(v[0],v[1],v[2])||1; return [v[0]/n,v[1]/n,v[2]/n]; };
    const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
    const sub = (a,b) => [a[0]-b[0],a[1]-b[1],a[2]-b[2]];
    const z=norm(sub(eye,center)), x=norm(cross(up0,z)), y=cross(z,x);
    return new Float32Array([x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,-(x[0]*eye[0]+x[1]*eye[1]+x[2]*eye[2]),-(y[0]*eye[0]+y[1]*eye[1]+y[2]*eye[2]),-(z[0]*eye[0]+z[1]*eye[1]+z[2]*eye[2]),1]);
  }
  function cameraAxes() {
    const { yaw, pitch } = state.camera;
    const forward = [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch)];
    const right = [Math.cos(yaw), 0, Math.sin(yaw)];
    const up = [-Math.sin(yaw) * Math.sin(pitch), Math.cos(pitch), Math.cos(yaw) * Math.sin(pitch)];
    return { forward, right, up };
  }
  function cameraView() {
    const axes = cameraAxes(), p = state.camera.position;
    return lookAt(p, [p[0] + axes.forward[0], p[1] + axes.forward[1], p[2] + axes.forward[2]], axes.up);
  }
  function resize() {
    if (!state.renderer) return;
    const { canvas } = state.renderer, cap = state.quality === "ultra" ? 2 : state.quality === "high" ? 1.6 : state.quality === "low" || state.autoLowResolution ? 1 : 1.35;
    const ratio = Math.min(cap, window.devicePixelRatio || 1), width = Math.max(1, Math.floor(canvas.clientWidth * ratio)), height = Math.max(1, Math.floor(canvas.clientHeight * ratio));
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; state.gl.viewport(0, 0, width, height); }
  }

  function draw() {
    if (!state.gl || !state.renderer) return;
    const gl = state.gl, r = state.renderer, now = performance.now(), dt = Math.min(.05, (now - (state.lastFrame || now)) / 1000);
    state.lastFrame = now; updateCamera(dt);
    resize(); gl.clearColor(.012, .018, .035, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const ratio = r.canvas.width / Math.max(1, r.canvas.clientWidth), projection = perspective(Math.PI / 3.15, r.canvas.width / Math.max(1, r.canvas.height), 1, 6500), view = cameraView();
    gl.useProgram(r.dustProgram); bindAttribute(gl, r.dustProgram, "a_position", r.dustPositionBuffer, 3); bindAttribute(gl, r.dustProgram, "a_size", r.dustSizeBuffer, 1);
    gl.uniformMatrix4fv(gl.getUniformLocation(r.dustProgram, "u_view"), false, view); gl.uniformMatrix4fv(gl.getUniformLocation(r.dustProgram, "u_projection"), false, projection);
    gl.uniform1f(gl.getUniformLocation(r.dustProgram, "u_pixelRatio"), ratio);
    const dustCount = state.quality === "low" || state.autoLowResolution ? 500 : state.quality === "medium" ? 2400 : state.quality === "high" ? 4400 : r.dustCount;
    gl.drawArrays(gl.POINTS, 0, dustCount);
    gl.useProgram(r.linesProgram); bindAttribute(gl, r.linesProgram, "a_position", r.linePositionBuffer, 3); bindAttribute(gl, r.linesProgram, "a_color", r.lineColorBuffer, 4); bindAttribute(gl, r.linesProgram, "a_alpha", r.lineAlphaBuffer, 1); bindAttribute(gl, r.linesProgram, "a_flow", r.lineFlowBuffer, 1); bindAttribute(gl, r.linesProgram, "a_strength", r.lineStrengthBuffer, 1);
    gl.uniformMatrix4fv(gl.getUniformLocation(r.linesProgram, "u_view"), false, view); gl.uniformMatrix4fv(gl.getUniformLocation(r.linesProgram, "u_projection"), false, projection); gl.uniform1f(gl.getUniformLocation(r.linesProgram, "u_rotation"), state.universeRotation);
    gl.uniform1f(gl.getUniformLocation(r.linesProgram, "u_time"), now / 1000);
    gl.uniform1f(gl.getUniformLocation(r.linesProgram, "u_effect"), state.mode === "neural" ? 1.45 : state.quality === "low" ? .3 : state.quality === "medium" ? .65 : 1.0);
    gl.lineWidth(1); gl.drawArrays(gl.LINES, 0, r.edgeCount * 2);
    gl.useProgram(r.starsProgram); bindAttribute(gl, r.starsProgram, "a_position", r.starPositionBuffer, 3); bindAttribute(gl, r.starsProgram, "a_color", r.starColorBuffer, 4); bindAttribute(gl, r.starsProgram, "a_size", r.starSizeBuffer, 1); bindAttribute(gl, r.starsProgram, "a_alpha", r.starAlphaBuffer, 1); bindAttribute(gl, r.starsProgram, "a_priority", r.starPriorityBuffer, 1);
    gl.uniformMatrix4fv(gl.getUniformLocation(r.starsProgram, "u_view"), false, view); gl.uniformMatrix4fv(gl.getUniformLocation(r.starsProgram, "u_projection"), false, projection); gl.uniform1f(gl.getUniformLocation(r.starsProgram, "u_rotation"), state.universeRotation);
    gl.uniform1f(gl.getUniformLocation(r.starsProgram, "u_pixelRatio"), ratio); gl.uniform1f(gl.getUniformLocation(r.starsProgram, "u_time"), now / 1000); gl.uniform1f(gl.getUniformLocation(r.starsProgram, "u_priorityPulse"), state.reducedMotion ? 0 : .9);
    gl.drawArrays(gl.POINTS, 0, r.starCount);
    state.frames++;
    if (now - state.lastFpsTime > 900) {
      state.fps = Math.round(state.frames * 1000 / Math.max(1, now - state.lastFpsTime)); state.frames = 0; state.lastFpsTime = now;
      const readout = $("fps-readout"); if (readout && state.quality === "auto") { readout.hidden = false; readout.textContent = state.fps + " FPS"; state.autoLowResolution = state.fps < 26; resize(); }
    }
    renderLabels(view, projection);
    state.raf = requestAnimationFrame(draw);
  }
  function updateCamera(dt) {
    const now = performance.now();
    const keys = state.keys, shiftHeld = keys.has("ShiftLeft") || keys.has("ShiftRight");
    const rotationInput = shiftHeld ? Number(keys.has("KeyD")) - Number(keys.has("KeyA")) : 0;
    if (rotationInput) state.universeRotation = (state.universeRotation + rotationInput * dt * 0.55) % (Math.PI * 2);
    if (state.cameraFlight) {
      const flight = state.cameraFlight, raw = Math.min(1, (now - flight.start) / flight.duration);
      const eased = raw * raw * (3 - 2 * raw);
      state.camera.position = flight.fromPosition.map((value, index) => value + (flight.toPosition[index] - value) * eased);
      const yawDelta = Math.atan2(Math.sin(flight.toYaw - flight.fromYaw), Math.cos(flight.toYaw - flight.fromYaw));
      state.camera.yaw = flight.fromYaw + yawDelta * eased;
      state.camera.pitch = flight.fromPitch + (flight.toPitch - flight.fromPitch) * eased;
      if (raw >= 1) {
        state.cameraFlight = null; state.target = flight.projectId;
        showProject(flight.projectId); state.journeyNextAt = now + 7000;
      }
      return;
    }
    if (state.journey && now >= state.journeyNextAt) flyJourneyNext();
    const axes = cameraAxes();
    const forward = Number(keys.has("KeyW") || state.touch.has("forward")) - Number(keys.has("KeyS") || state.touch.has("back"));
    const rotating = shiftHeld && (keys.has("KeyA") || keys.has("KeyD"));
    const side = rotating ? 0 : Number(keys.has("KeyD") || state.touch.has("right")) - Number(keys.has("KeyA") || state.touch.has("left"));
    const vertical = Number(keys.has("KeyE") || state.touch.has("up")) - Number(keys.has("KeyQ") || state.touch.has("down"));
    const boosted = keys.has("ShiftLeft") || keys.has("ShiftRight") || state.touch.has("boost"), speed = state.speed * (boosted ? 2.4 : 1) * dt;
    if (state.orbit && state.target) {
      const star = state.stars[state.starById.get(state.target)];
      if (star) {
        state.orbitAngle += dt * .20;
        const radius=132,p=rotateUniversePoint(star.xyz);
        state.camera.position=[p[0]+Math.sin(state.orbitAngle)*radius,p[1]+24+Math.sin(state.orbitAngle*.55)*18,p[2]+Math.cos(state.orbitAngle)*radius];
        const dx=p[0]-state.camera.position[0],dy=p[1]-state.camera.position[1],dz=p[2]-state.camera.position[2],distance=Math.hypot(dx,dy,dz);
        state.camera.yaw=Math.atan2(dx,-dz);state.camera.pitch=Math.asin(Math.max(-1,Math.min(1,dy/distance)));
      }
    } else {
      for (let axis = 0; axis < 3; axis++) state.camera.position[axis] += (axes.forward[axis] * forward + axes.right[axis] * side + (axis === 1 ? vertical : 0)) * speed;
    }
    if (state.cinematic && !state.reducedMotion) { state.camera.yaw += dt * .045; state.camera.position[2] += Math.sin(now * .00018) * dt * 13; }
  }
  function projectToScreen(point, view, projection, width, height) {
    point = rotateUniversePoint(point);
    const v = [view[0]*point[0]+view[4]*point[1]+view[8]*point[2]+view[12], view[1]*point[0]+view[5]*point[1]+view[9]*point[2]+view[13], view[2]*point[0]+view[6]*point[1]+view[10]*point[2]+view[14], 1];
    const x = projection[0]*v[0]+projection[8]*v[2], y = projection[5]*v[1]+projection[9]*v[2], z = projection[10]*v[2]+projection[14];
    const w = -v[2]; if (w <= 1) return null;
    const ndcX=x/w, ndcY=y/w, ndcZ=z/w; if (Math.abs(ndcX)>1.4 || Math.abs(ndcY)>1.4 || ndcZ < -1 || ndcZ > 1) return null;
    return { x:(ndcX*.5+.5)*width, y:(.5-ndcY*.5)*height };
  }
  function renderLabels(view, projection) {
    const labels = $("constellation-labels"); if (!labels) return;
    const width = labels.clientWidth, height = labels.clientHeight;
    const visible = [];
    for (const entry of state.labelNodes) {
      if (Number(entry.item.count) < 1) { entry.node.hidden = true; continue; }
      const point = projectToScreen(entry.item.center, view, projection, width, height);
      if (point) visible.push({ entry, point, selected: state.activeCategory.has(entry.item.name) });
      else entry.node.hidden = true;
    }
    visible.sort((a, b) => Number(b.selected) - Number(a.selected) || Number(b.entry.item.count) - Number(a.entry.item.count) || String(a.entry.item.name).localeCompare(String(b.entry.item.name)));
    const placed = [];
    const hostRect = labels.getBoundingClientRect();
    const shell = document.querySelector(".universe-shell");
    const controlsHidden = shell.classList.contains("interface-hidden");
    const blocked = controlsHidden ? [] : Array.from(document.querySelectorAll(
      ".universe-panel:not([hidden]), .stage-topline, .map-hud, .flight-help, .stage-controls, .universe-bottom, .touch-controls"
    )).filter((element) => getComputedStyle(element).display !== "none" && getComputedStyle(element).visibility !== "hidden")
      .map((element) => element.getBoundingClientRect());
    for (const candidate of visible) {
      const { entry, point } = candidate, node = entry.node;
      node.hidden = false;
      node.style.transform = "translate3d(" + Math.round(point.x) + "px," + Math.round(point.y) + "px,0) translate(-50%,-50%)";
      const box = { left: point.x - entry.width / 2, right: point.x + entry.width / 2,
        top: point.y - entry.height / 2, bottom: point.y + entry.height / 2 };
      const padded = { left: box.left - 7, right: box.right + 7, top: box.top - 5, bottom: box.bottom + 5 };
      const screenBox = { left: hostRect.left + padded.left, right: hostRect.left + padded.right,
        top: hostRect.top + padded.top, bottom: hostRect.top + padded.bottom };
      const hitsControls = blocked.some((rect) => screenBox.left < rect.right + 8 && screenBox.right > rect.left - 8 &&
        screenBox.top < rect.bottom + 6 && screenBox.bottom > rect.top - 6);
      const overlaps = placed.some((other) => padded.left < other.right && padded.right > other.left && padded.top < other.bottom && padded.bottom > other.top);
      if (hitsControls || overlaps) { node.hidden = true; continue; }
      placed.push(padded);
    }
    state.projectLabelNodes.forEach((node) => { node.hidden = true; });
    const camera = state.camera.position, nearby = [], proximity = Math.min(520, Math.max(280, width * .32));
    for (let index = 0; index < state.stars.length; index++) {
      if (!state.visible[index]) continue;
      const star = state.stars[index];
      if (!star.name) continue;
      const position=rotateUniversePoint(star.xyz),dx=position[0]-camera[0],dy=position[1]-camera[1],dz=position[2]-camera[2],distance=Math.hypot(dx,dy,dz);
      if (distance > proximity) continue;
      const point=projectToScreen(star.xyz,view,projection,width,height);
      if (point && point.x >= 8 && point.x <= width-8 && point.y >= 8 && point.y <= height-8) nearby.push({star,point,distance});
    }
    nearby.sort((a,b)=>a.distance-b.distance||Number(b.star.topStar)-Number(a.star.topStar)||Number(a.star.id)-Number(b.star.id));
    let labelIndex=0;
    for (const candidate of nearby) {
      if (labelIndex >= state.projectLabelNodes.length) break;
      const node=state.projectLabelNodes[labelIndex],star=candidate.star,id=String(star.id),count=star.starCount;
      const labelText=star.name+(Number.isSafeInteger(count)&&count>=0?" · ★ "+count.toLocaleString():"");
      if(node.dataset.projectId!==id){node.dataset.projectId=id;node.textContent=labelText;node.setAttribute("aria-label",text("Open project ","Открыть проект ")+labelText);}
      node.classList.toggle("top-star",Boolean(star.topStar));
      node.style.setProperty("--star-color",star.color);
      node.hidden=false;
      const rect=node.getBoundingClientRect(),point=candidate.point;
      const box={left:point.x-rect.width/2,right:point.x+rect.width/2,top:point.y-rect.height-13,bottom:point.y-13};
      const padded={left:box.left-6,right:box.right+6,top:box.top-5,bottom:box.bottom+5};
      const screenBox={left:hostRect.left+padded.left,right:hostRect.left+padded.right,top:hostRect.top+padded.top,bottom:hostRect.top+padded.bottom};
      const hitsControls=blocked.some((control)=>screenBox.left<control.right+8&&screenBox.right>control.left-8&&screenBox.top<control.bottom+6&&screenBox.bottom>control.top-6);
      const overlaps=placed.some((other)=>padded.left<other.right&&padded.right>other.left&&padded.top<other.bottom&&padded.bottom>other.top);
      if(hitsControls||overlaps){node.hidden=true;continue;}
      node.style.transform="translate3d("+Math.round(point.x)+"px,"+Math.round(point.y-13)+"px,0) translate(-50%,-100%)";
      placed.push(padded);labelIndex++;
    }
  }
  function createLabels() {
    const host = $("constellation-labels"); host.replaceChildren(); state.labelNodes = []; state.projectLabelNodes = [];
    for (const item of state.manifest.constellations || []) {
      if (Number(item.count) < 1) continue;
      const node = document.createElement("button"); node.type = "button"; node.className = "constellation-label"; node.textContent = item.name + " · " + item.count;
      node.style.setProperty("--constellation-color", item.color); node.addEventListener("click", () => { const name = item.name; const active = state.activeCategory.has(name);
        if (active && state.activeCategory.size === 1) state.activeCategory.clear(); else { state.activeCategory.clear(); state.activeCategory.add(name); } applyFilters(); });
      host.append(node);
      const labelSize = { width: node.offsetWidth, height: node.offsetHeight };
      node.hidden = true;
      state.labelNodes.push({ item, node, ...labelSize });
    }
    for(let i=0;i<10;i++){
      const node=document.createElement("button");node.type="button";node.className="project-star-label";node.hidden=true;
      node.addEventListener("click",()=>{const id=Number(node.dataset.projectId);if(Number.isSafeInteger(id))focusProject(id);});
      host.append(node);state.projectLabelNodes.push(node);
    }
  }
  function bindCanvas() {
    const canvas = $("universe-canvas");
    canvas.addEventListener("pointerdown", (event) => {
      state.pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: false }; canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!state.pointer || state.pointer.id !== event.pointerId) return;
      const dx=event.clientX-state.pointer.x, dy=event.clientY-state.pointer.y;
      if (Math.abs(dx)+Math.abs(dy)>4) state.pointer.moved=true;
      if (document.pointerLockElement === canvas || event.buttons === 1) {
        state.camera.yaw -= dx*.004; state.camera.pitch = Math.max(-1.48, Math.min(1.48, state.camera.pitch-dy*.004));
      }
      state.pointer.x=event.clientX; state.pointer.y=event.clientY;
    });
    canvas.addEventListener("pointerup", (event) => {
      const p=state.pointer; state.pointer=null;
      if (p && !p.moved) selectAt(event.clientX,event.clientY);
    });
    canvas.addEventListener("pointercancel", () => { state.pointer=null; });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault(); const amount=Math.max(24,Math.min(180,Math.abs(event.deltaY)*.45))*(event.deltaY>0?1:-1), axes=cameraAxes();
      state.camera.position=state.camera.position.map((value,index)=>value+axes.forward[index]*amount);
    }, { passive:false });
    canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); cancelAnimationFrame(state.raf); showError(new Error(text("Graphics context lost. Reload this page to try again.", "Графический контекст потерян. Обновите страницу."))); });
    document.addEventListener("keydown", (event) => { if (event.target.matches("input,select,textarea,button,a")) return; state.keys.add(event.code); if (event.code === "Space" || (event.shiftKey && (event.code === "KeyA" || event.code === "KeyD"))) event.preventDefault(); });
    document.addEventListener("keyup", (event) => state.keys.delete(event.code));
    window.addEventListener("blur", () => { state.keys.clear(); state.touch.clear(); });
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", () => { if (document.hidden) { cancelAnimationFrame(state.raf); } else if (state.renderer) { state.lastFrame=performance.now(); state.raf=requestAnimationFrame(draw); } });
  }
  function selectAt(clientX, clientY) {
    const canvas=$("universe-canvas"), rect=canvas.getBoundingClientRect(), mx=(clientX-rect.left)/rect.width*2-1, my=1-(clientY-rect.top)/rect.height*2, view=cameraView(), projection=perspective(Math.PI/3.15,rect.width/rect.height,1,6500);
    let best=null, bestDist=.035;
    for (let i=0;i<state.stars.length;i++) {
      const star=state.stars[i], screen=projectToScreen(star.xyz,view,projection,rect.width,rect.height); if (!screen || !state.visible[i]) continue;
      const dx=screen.x/rect.width*2-1-mx, dy=screen.y/rect.height*2-1-my, distance=dx*dx+dy*dy;
      if (distance<bestDist) { bestDist=distance; best=Number(star.id); }
    }
    if (best) showProject(best);
  }
  function changeQuality(value, save) {
    state.quality=value; if (save !== false) { try { localStorage.setItem("aip-universe-quality",value); } catch (_) {} }
    $("quality-select").value=value; resize();
    const note=$("fps-readout"); if (note) note.hidden=value!=="auto";
    state.autoLowResolution = value === "auto" && state.fps < 26;
  }
  function bindInputs() {
    $("fullscreen-button").addEventListener("click", () => document.fullscreenElement ? document.exitFullscreen() : document.querySelector(".universe-shell").requestFullscreen?.());
    $("interface-toggle").addEventListener("click", (event) => {
      const shell = document.querySelector(".universe-shell"), hidden = !shell.classList.contains("interface-hidden");
      shell.classList.toggle("interface-hidden", hidden); event.currentTarget.setAttribute("aria-pressed", String(hidden));
      event.currentTarget.textContent = hidden ? text("Show interface", "Показать интерфейс") : text("Hide interface", "Скрыть интерфейс");
    });
    $("home-view").addEventListener("click", overview); $("random-flight").addEventListener("click", randomFlight);
    $("flight-lock").addEventListener("click", () => { const canvas=$("universe-canvas"); if (document.pointerLockElement) document.exitPointerLock(); else canvas.requestPointerLock?.(); });
    $("screenshot-button").addEventListener("click", saveView);
    $("mode-select").addEventListener("change", (event) => {
      state.mode=event.target.value; state.cinematic=state.mode==="cinematic"; state.orbit=state.mode==="orbit";
      if (state.mode === "orbit") {
        const index=state.stars.findIndex((star,i)=>state.visible[i]);
        if(index>=0){focusProject(Number(state.stars[index].id));state.orbit=true;}
      }
      if(state.mode==="autopilot"){
        state.journey=true;state.journeyVisited.clear();state.journeyNextAt=performance.now();flyJourneyNext();
        $("journey-toggle").setAttribute("aria-pressed","true");
      }else if(state.mode==="galaxy"){
        state.journey=false;state.cameraFlight=null;$("journey-toggle").setAttribute("aria-pressed","false");
      }
      setStatus(text("Mode: ", "Режим: ")+event.target.selectedOptions[0].textContent);
    });
    $("quality-select").addEventListener("change", (event) => changeQuality(event.target.value));
    $("speed-control").addEventListener("input", (event) => { state.speed=Number(event.target.value); $("speed-value").value=String(state.speed); });
    $("cinematic-toggle").addEventListener("click", (event) => { state.cinematic=!state.cinematic; state.mode=state.cinematic?"cinematic":"galaxy";$("mode-select").value=state.mode;event.currentTarget.setAttribute("aria-pressed",String(state.cinematic)); });
    $("journey-toggle").addEventListener("click", (event) => {
      state.journey=!state.journey; state.journeyVisited.clear(); event.currentTarget.setAttribute("aria-pressed",String(state.journey));
      if(state.journey){state.mode="autopilot";$("mode-select").value="autopilot";state.journeyNextAt=performance.now();flyJourneyNext();}else{state.cameraFlight=null;if(state.mode==="autopilot"){state.mode="galaxy";$("mode-select").value="galaxy";}setStatus(text("Discovery journey stopped","Маршрут исследования остановлен"));}
    });
    $("universe-search").addEventListener("input", () => { clearTimeout(state.filterTimer); state.filterTimer=setTimeout(searchProjects,120); });
    $("language-filter").addEventListener("change",applyFilters); $("developer-filter").addEventListener("change",applyFilters); $("star-filter").addEventListener("change",applyFilters);
    ["hidden-gems","newborn-stars","archived-stars"].forEach((id)=>$(id).addEventListener("change",applyFilters));
    $("clear-filters").addEventListener("click",clearFilters); $("close-project").addEventListener("click",()=>{ $("project-panel").hidden=true; state.selected=null; state.orbit=false; });
    $("time-travel").addEventListener("click",openHistory);
    $("focus-project").addEventListener("click",()=>focusProject(state.selected)); $("orbit-project").addEventListener("click",()=>{ state.orbit=!state.orbit; if(state.orbit)state.orbitAngle=0; });
    $("follow-connection").addEventListener("click",followConnection); $("compare-project").addEventListener("click",compareProject); $("share-location").addEventListener("click",shareLocation);
    const constellationPanel=document.querySelector(".constellation-panel"),collapseButton=$("collapse-constellations");
    const setConstellationPanelCollapsed=(collapsed,save)=>{
      constellationPanel.classList.toggle("collapsed",collapsed);
      collapseButton.textContent=collapsed?"+":"−";
      collapseButton.setAttribute("aria-expanded",String(!collapsed));
      collapseButton.setAttribute("aria-label",collapsed?text("Expand constellations","Развернуть созвездия"):text("Collapse constellations","Свернуть созвездия"));
      if(save!==false){try{localStorage.setItem("aip-universe-constellations-collapsed",String(collapsed));}catch(_){}}
    };
    let panelCollapsed=false;try{panelCollapsed=localStorage.getItem("aip-universe-constellations-collapsed")==="true";}catch(_){}
    setConstellationPanelCollapsed(panelCollapsed,false);
    collapseButton.addEventListener("click",()=>setConstellationPanelCollapsed(!constellationPanel.classList.contains("collapsed"),true));
    document.querySelectorAll("[data-move]").forEach((button)=>{
      const start=(event)=>{event.preventDefault();state.touch.add(button.dataset.move);}; const stop=()=>state.touch.delete(button.dataset.move);
      button.addEventListener("pointerdown",start); button.addEventListener("pointerup",stop); button.addEventListener("pointerleave",stop); button.addEventListener("pointercancel",stop);
    });
    document.addEventListener("aip:languagechange",refreshDynamicText);
  }

  function projectTerms(project) {
    const values=[project.name,project.description,project.category,project.author_login,...(project.github_topics||[]),...(project.aip_tags||[]),...(project.languages||[])];
    return values.join(" ").normalize("NFKC").toLocaleLowerCase();
  }
  async function searchProjects() {
    const query=$("universe-search").value.trim().toLocaleLowerCase(), host=$("search-results"), count=$("search-count"), generation=++state.searchGeneration; host.replaceChildren();
    if (!query) { state.searchMatches=null; host.hidden=true; count.textContent=""; applyFilters(); return; }
    state.searchMatches=new Set(); host.hidden=false; count.textContent=text("Loading…","Загрузка…"); applyFilters();
    try {
      const projects=await loadAllProjects(); if(generation!==state.searchGeneration)return;
      const found=[]; state.searchMatches=new Set();
      for (const project of projects) if (projectTerms(project).includes(query)) { state.searchMatches.add(Number(project.repository_id)); if(found.length<8)found.push(project); }
      count.textContent=state.searchMatches.size ? state.searchMatches.size.toLocaleString() : text("No matches","Совпадений нет");
      for (const project of found) { const button=document.createElement("button"); button.type="button"; button.textContent=project.name+" · "+(project.author_login||"GitHub"); button.addEventListener("click",()=>{ const id=Number(project.repository_id); showProject(id); focusProject(id); host.hidden=true; }); host.append(button); }
      applyFilters();
    } catch(error) { if(generation===state.searchGeneration){count.textContent=text("Search data could not be loaded","Не удалось загрузить данные поиска");setStatus(error.message);} }
  }
  function applyFilters() {
    const language=$("language-filter").value, developer=$("developer-filter").value, stars=$("star-filter").value, hiddenGems=$("hidden-gems").checked, newborn=$("newborn-stars").checked, archived=$("archived-stars").checked;
    let count=0;
    for (let i=0;i<state.stars.length;i++) {
      const star=state.stars[i], langs=Array.isArray(star.languages)?star.languages:[];
      const numeric=Number(star.starCount), hasStars=star.starCount!==null&&star.starCount!==undefined&&Number.isFinite(numeric)&&numeric>=0;
      let ok=(!state.activeCategory.size||state.activeCategory.has(star.category))&&(!language||langs.includes(language))&&(!developer||String(star.developer||"").toLocaleLowerCase()===developer.toLocaleLowerCase())&&(!state.searchMatches||state.searchMatches.has(Number(star.id)));
      if (stars!=="all") { const [lo,hi]=stars.endsWith("+")?[Number(stars.slice(0,-1)),Infinity]:stars.split("-").map(Number); ok=ok&&hasStars&&numeric>=lo&&numeric<=(Number.isFinite(hi)?hi:Infinity); }
      if (hiddenGems) ok=ok&&hasStars&&numeric<100;
      if (newborn) { const date=Date.parse(star.addedAt||""); ok=ok&&Number.isFinite(date)&&Date.now()-date<=30*86400000; }
      if (archived) { const pushed=Date.parse(star.pushedAt||""); const inactive=Number.isFinite(pushed)&&Date.now()-pushed>365*86400000; ok=ok&&(Boolean(star.archived)||inactive); }
      state.visible[i]=ok?1:0; count+=Number(ok);
      if (state.renderer) {
        const alpha=ok?0.98:0.035; state.renderer.starAlphas[i]=alpha;
      }
    }
    if (state.gl&&state.renderer) { state.gl.bindBuffer(state.gl.ARRAY_BUFFER,state.renderer.starAlphaBuffer);state.gl.bufferSubData(state.gl.ARRAY_BUFFER,0,state.renderer.starAlphas); }
    $("project-total").textContent=count.toLocaleString();
    if (state.selected) showProject(state.selected,false);
  }
  function populateFilters() {
    const languages=new Set(); for(const star of state.stars) { const list=Array.isArray(star.languages)?star.languages:[]; list.forEach((item)=>languages.add(String(item))); }
    const select=$("language-filter"); for(const name of [...languages].sort((a,b)=>a.localeCompare(b))) { const option=document.createElement("option");option.value=name;option.textContent=name;select.append(option); }
    const developers=new Set(state.stars.map((star)=>String(star.developer||"").trim()).filter(Boolean));
    const developerSelect=$("developer-filter");for(const name of [...developers].sort((a,b)=>a.localeCompare(b))){const option=document.createElement("option");option.value=name;option.textContent=name;developerSelect.append(option);}
    const host=$("constellation-list"); host.replaceChildren();
    for(const category of state.manifest.constellations||[]) {
      if(Number(category.count)<1)continue;
      const button=document.createElement("button");button.type="button";button.className="constellation-item";button.dataset.category=category.name;button.setAttribute("aria-pressed","true");button.style.setProperty("--constellation-color",category.color);
      const dot=document.createElement("i"), label=document.createElement("strong"), total=document.createElement("small"); dot.className="constellation-swatch";dot.style.color=category.color;dot.style.backgroundColor=category.color;dot.setAttribute("aria-hidden","true");label.textContent=category.name;total.textContent=Number(category.count).toLocaleString();button.append(dot,label,total);
      button.addEventListener("click",()=>{if(state.activeCategory.has(category.name))state.activeCategory.delete(category.name);else state.activeCategory.add(category.name);button.setAttribute("aria-pressed",String(!state.activeCategory.size||state.activeCategory.has(category.name)));button.classList.toggle("selected",state.activeCategory.has(category.name));applyFilters();}); host.append(button);
    }
    const summary=state.manifest.summary||{}, parts=[];
    if (summary.missingStarCounts) parts.push(text(summary.missingStarCounts+" projects have no GitHub star count","У "+summary.missingStarCounts+" проектов нет данных о звёздах GitHub"));
    if (summary.missingLanguageBytes) parts.push(text(summary.missingLanguageBytes+" projects have no language byte breakdown","У "+summary.missingLanguageBytes+" проектов нет распределения байтов по языкам"));
    $("metadata-coverage").textContent=parts.join(" · ");
    const historyCount=Number(state.manifest.historySnapshotCount||0), historyButton=$("time-travel");
    historyButton.disabled=historyCount<2;
    historyButton.title=historyCount<2?text("History begins with this published snapshot; older data is unavailable.","История начинается с этого снимка; более ранних данных нет."):text("Open compact historical catalog summaries","Открыть краткие исторические сводки каталога");
    $("project-total").textContent=state.stars.length.toLocaleString();$("constellation-total").textContent=(state.manifest.constellationCount||0).toLocaleString();$("connection-total").textContent=(state.manifest.connectionCount||0).toLocaleString();
    const built=document.querySelector(".universe-built");if(built)built.textContent=text("Built from ","Построено по ")+state.stars.length.toLocaleString()+text(" catalog projects"," проектам каталога");
  }
  function clearFilters() {
    state.activeCategory.clear(); $("language-filter").value="";$("developer-filter").value="";$("star-filter").value="all";["hidden-gems","newborn-stars","archived-stars"].forEach((id)=>$(id).checked=false);
    $("universe-search").value="";state.searchMatches=null;$("search-results").hidden=true;$("search-count").textContent="";state.searchGeneration++;
    document.querySelectorAll(".constellation-filter,.constellation-item").forEach((button)=>{button.classList.remove("selected");button.setAttribute("aria-pressed","true");}); document.querySelectorAll(".constellation-label").forEach((button)=>button.classList.remove("selected")); applyFilters();
  }

  async function openHistory() {
    const descriptor=state.manifest.files&&state.manifest.files.history;
    if(!descriptor||Number(state.manifest.historySnapshotCount)<2)return;
    const dialog=$("history-dialog"),select=$("history-date"),summary=$("history-summary");
    try{
      const history=await fetchJson("data/universe/"+descriptor.path,descriptor),snapshots=Array.isArray(history.snapshots)?history.snapshots:[];
      if(snapshots.length<2)throw new Error("At least two published catalog snapshots are needed.");
      select.replaceChildren();
      for(const snapshot of snapshots){const option=document.createElement("option");option.value=String(snapshot.date||snapshot.catalogVersion);option.textContent=String(snapshot.date||snapshot.catalogVersion);select.append(option);}
      const render=()=>{const item=snapshots[select.selectedIndex];if(!item)return;summary.replaceChildren();
        const lines=[text("Projects: ","Проектов: ")+Number(item.projectCount||0).toLocaleString(),
          text("Added since the previous published day: ","Добавлено со дня предыдущей публикации: ")+Number(item.addedCount||0).toLocaleString(),
          text("Removed: ","Удалено: ")+Number(item.removedCount||0).toLocaleString(),
          text("GitHub stars in cached data: ","Звёзд GitHub в сохранённых данных: ")+Number(item.totalStars||0).toLocaleString(),
          text("Star data coverage: ","Покрытие данными о звёздах: ")+Number(item.starCountCoverage||0).toLocaleString()];
        for(const lineText of lines){const line=document.createElement("p");line.textContent=lineText;summary.append(line);}
        const categories=Object.entries(item.categoryCounts||{}).sort((a,b)=>b[1]-a[1]).slice(0,5).map(([name,count])=>name+" · "+count).join(", ");
        const languages=Object.entries(item.languageProjectCounts||{}).slice(0,5).map(([name,count])=>name+" · "+count).join(", ");
        for(const [label,value] of [[text("Top categories: ","Основные категории: "),categories],[text("Top languages: ","Основные языки: "),languages]]){const line=document.createElement("p");line.textContent=label+(value||"—");summary.append(line);}
      };
      select.onchange=render;select.value=String(snapshots[snapshots.length-1].date||snapshots[snapshots.length-1].catalogVersion);render();dialog.showModal();
    }catch(error){setStatus(text("History could not be loaded: ","Не удалось загрузить историю: ")+error.message);}
  }

  async function showProject(id, openPanel) {
    const numeric=Number(id); if(!state.starById.has(numeric))return; state.selected=numeric;
    let project; try { project=await loadProject(numeric); } catch(error) { setStatus(error.message); return; }
    if(state.selected!==numeric)return;
    if(openPanel!==false) $("project-panel").hidden=false;
    const star=state.stars[state.starById.get(Number(id))];
    $("project-name").textContent=project.name||text("Unnamed project","Проект без названия");
    const developer=$("project-developer");developer.textContent=project.author_login?"@"+project.author_login:"GitHub";
    if(project.author_profile_url && safeRepoUrl(project.author_profile_url)) { const link=document.createElement("a");link.href=project.author_profile_url;link.target="_blank";link.rel="noopener noreferrer";link.textContent=developer.textContent;developer.replaceChildren(link); }
    $("project-description").textContent=project.description||project.github_description||text("No description is available.","Описание отсутствует.");
    const rawStars=project.stargazers_count??project.stars??project.star_count;
    const stars=rawStars===null||rawStars===undefined?NaN:Number(rawStars);
    $("project-category").textContent=project.category||text("Unclassified","Без категории");
    $("project-stars").textContent=Number.isFinite(stars)&&stars>=0?"★ "+stars.toLocaleString():text("Stars: unavailable","Звёзды: нет данных");
    const added=project.added_at?new Date(project.added_at):null;$("project-added").textContent=added&&!Number.isNaN(added.valueOf())?text("Listed ","Добавлен ")+added.toLocaleDateString(lang()==="ru"?"ru-RU":"en-US"):"";
    const topics=[...new Set([...(project.github_topics||[]),...(project.aip_tags||[])])];const topicHost=$("project-topics");topicHost.replaceChildren();
    for(const topic of topics.slice(0,20)){const chip=document.createElement("span");chip.textContent=String(topic);topicHost.append(chip);}
    const languageHost=$("project-languages");languageHost.replaceChildren();const languages=Array.isArray(project.languages)?project.languages:Object.keys(project.languages||{});
    if(languages.length){for(const name of languages){const line=document.createElement("span");line.textContent=String(name);languageHost.append(line);}}
    else {const missing=document.createElement("span");missing.textContent=text("Language details unavailable","Данные о языках отсутствуют");languageHost.append(missing);}
    const related=$("project-connections");related.replaceChildren();const index=state.starById.get(Number(id)), neighbours=[];
    for(const edge of state.edges){if(edge[0]===index)neighbours.push(edge[1]);else if(edge[1]===index)neighbours.push(edge[0]);}
    for(const neighbour of neighbours.slice(0,5)){const relatedId=Number(state.stars[neighbour].id),li=document.createElement("li"),button=document.createElement("button");button.type="button";button.textContent=text("Loading project…","Загружаем проект…");button.addEventListener("click",()=>{showProject(relatedId);focusProject(relatedId);});li.append(button);related.append(li);loadProject(relatedId).then((relatedProject)=>{button.textContent=relatedProject.name||String(relatedId);}).catch(()=>{button.textContent=String(relatedId);});}
    const repository=safeRepoUrl(project.url);const repositoryLink=$("open-repository");
    if(repository){repositoryLink.href=repository;repositoryLink.hidden=false;}else{repositoryLink.removeAttribute("href");repositoryLink.hidden=true;}
    const projectLink=$("view-project");projectLink.href=safeProjectUrl(Number(id));
    $("comparison-card").hidden=!state.comparison;
    const share=new URL(location.href);share.searchParams.set("project",String(id));history.replaceState(null,"",share.href);
    document.querySelectorAll(".constellation-label").forEach((label)=>label.classList.toggle("selected",label.textContent.startsWith((project.category||"")+" ·")));
    if(state.renderer){const i=state.starById.get(Number(id));if(i!==undefined){state.renderer.starAlphas[i]=1;state.gl.bindBuffer(state.gl.ARRAY_BUFFER,state.renderer.starAlphaBuffer);state.gl.bufferSubData(state.gl.ARRAY_BUFFER,i*4,new Float32Array([1]));}}
    if(state.renderer){const selectedIndex=state.starById.get(Number(id)),alpha=new Float32Array(state.edges.length*2);state.edges.forEach((edge,edgeIndex)=>{const related=edge[0]===selectedIndex||edge[1]===selectedIndex,value=related ? .95 : .16;alpha[edgeIndex*2]=value;alpha[edgeIndex*2+1]=value;});state.gl.bindBuffer(state.gl.ARRAY_BUFFER,state.renderer.lineAlphaBuffer);state.gl.bufferSubData(state.gl.ARRAY_BUFFER,0,alpha);}
  }
  function focusProject(id, moveCamera) {
    const numeric=Number(id);if(!state.starById.has(numeric))return;state.cameraFlight=null;state.target=numeric;state.orbit=false;
    if(moveCamera!==false){const star=state.stars[state.starById.get(numeric)], p=rotateUniversePoint(star.xyz);state.camera.position=[p[0],p[1]+24,p[2]+118];const dx=p[0]-state.camera.position[0],dy=p[1]-state.camera.position[1],dz=p[2]-state.camera.position[2];state.camera.yaw=Math.atan2(dx,-dz);state.camera.pitch=Math.asin(Math.max(-1,Math.min(1,dy/Math.hypot(dx,dy,dz))));}
    showProject(numeric);const project=state.byId.get(numeric);setStatus(text("Focused on ","Фокус на проекте ")+(project?.name||numeric));
  }
  function overview() {
    state.camera.position=[0,0,780];state.camera.yaw=0;state.camera.pitch=0;state.target=null;state.orbit=false;state.cinematic=false;state.journey=false;state.cameraFlight=null;
    $("project-panel").hidden=true;setStatus(text("Showing the full universe","Показана вселенная целиком"));
  }
  function randomFlight() {
    if(!state.stars.length)return;const star=state.stars[Math.floor(Math.random()*state.stars.length)];const p=rotateUniversePoint(star.xyz);
    state.camera.position=[p[0]+(Math.random()-.5)*420,p[1]+(Math.random()-.5)*260,p[2]+(Math.random()-.5)*420];
    const target=[p[0]-state.camera.position[0],p[1]-state.camera.position[1],p[2]-state.camera.position[2]];state.camera.yaw=Math.atan2(target[0],-target[2]);state.camera.pitch=Math.asin(target[1]/Math.hypot(...target));
    state.target=Number(star.id);showProject(Number(star.id));setStatus(text("Random flight","Случайный полёт"));
  }
  function flyJourneyNext() {
    if(!state.journey||state.stars.length<1)return;
    const currentId=state.target||state.selected,currentIndex=state.starById.get(Number(currentId)),candidates=[];
    if(currentIndex!==undefined)for(const edge of state.edges){if(edge[0]===currentIndex)candidates.push(edge[1]);else if(edge[1]===currentIndex)candidates.push(edge[0]);}
    let next=candidates.map((index)=>Number(state.stars[index].id)).filter((id)=>state.visible[state.starById.get(id)]&&!state.journeyVisited.has(id));
    if(!next.length)next=state.stars.map((star)=>Number(star.id)).filter((id)=>state.visible[state.starById.get(id)]&&!state.journeyVisited.has(id));
    if(!next.length){state.journeyVisited.clear();next=state.stars.map((star)=>Number(star.id)).filter((id)=>state.visible[state.starById.get(id)]);}
    if(!next.length){state.journey=false;setStatus(text("No visible projects match the journey filters","Фильтры не оставили проектов для маршрута"));return;}
    const projectId=next[Math.floor(Math.random()*next.length)],star=state.stars[state.starById.get(projectId)],p=rotateUniversePoint(star.xyz);
    state.journeyVisited.add(Number(currentId));
    const fromPosition=[...state.camera.position],toPosition=[p[0],p[1]+24,p[2]+118],dx=p[0]-toPosition[0],dy=p[1]-toPosition[1],dz=p[2]-toPosition[2],distance=Math.hypot(dx,dy,dz);
    state.cameraFlight={projectId,fromPosition,toPosition,fromYaw:state.camera.yaw,toYaw:Math.atan2(dx,-dz),fromPitch:state.camera.pitch,toPitch:Math.asin(Math.max(-1,Math.min(1,dy/distance))),start:performance.now(),duration:state.reducedMotion?40:2200};
    state.target=projectId;showProject(projectId);setStatus(text("Following a thematic connection","Переход по тематической связи"));
  }
  function followConnection() {
    if(!state.selected)return;const index=state.starById.get(state.selected), candidates=[];
    for(const edge of state.edges){if(edge[0]===index)candidates.push(edge[1]);else if(edge[1]===index)candidates.push(edge[0]);}
    if(!candidates.length){setStatus(text("No connected project is available.","Нет связанных проектов."));return;}
    const current=state.selected, next=candidates[Math.floor(Math.random()*candidates.length)], id=Number(state.stars[next].id);
    state.selected=current;focusProject(id);setStatus(text("Followed a related project","Переход по тематической связи"));
  }
  function compareProject() {
    if(!state.selected)return;
    const project=state.byId.get(state.selected), card=$("comparison-card");if(!project)return;
    if(state.comparison===null){state.comparison=state.selected;card.hidden=false;card.textContent=text("Saved for comparison: ","Для сравнения сохранён проект: ")+project.name;setStatus(text("Choose another project to compare it.","Выберите второй проект для сравнения."));return;}
    const other=state.byId.get(state.comparison);
    if(other){card.hidden=false;card.replaceChildren();const title=document.createElement("strong");title.textContent=text("Comparison","Сравнение");card.append(title);
      for(const field of ["name","category","description"]){const row=document.createElement("p");row.textContent=(field==="name"?text("Project","Проект"):field==="category"?text("Category","Категория"):text("Description","Описание"))+": "+String(other[field]||"")+" ↔ "+String(project[field]||"");card.append(row);}}
    state.comparison=null;
  }
  async function shareLocation() {
    if(!state.selected)return;const url=new URL(location.href);url.searchParams.set("project",String(state.selected));
    try{await navigator.clipboard.writeText(url.href);$("share-status").textContent=text("Link copied.","Ссылка скопирована.");}
    catch(_){$("share-status").textContent=url.href;}
  }
  function saveView() {
    try{const link=document.createElement("a");link.download="aip-project-universe.png";link.href=$("universe-canvas").toDataURL("image/png");link.click();}
    catch(_){setStatus(text("The browser could not save the image.","Браузер не смог сохранить изображение."));}
  }
  function refreshDynamicText() {
    if(state.selected)showProject(state.selected,false);
    const interfaceButton=$("interface-toggle");if(interfaceButton){const hidden=document.querySelector(".universe-shell").classList.contains("interface-hidden");interfaceButton.textContent=hidden?text("Show interface","Показать интерфейс"):text("Hide interface","Скрыть интерфейс");}
    const collapseButton=$("collapse-constellations");if(collapseButton){const collapsed=document.querySelector(".constellation-panel").classList.contains("collapsed");collapseButton.setAttribute("aria-label",collapsed?text("Expand constellations","Развернуть созвездия"):text("Collapse constellations","Свернуть созвездия"));}
    const labelHost=$("constellation-labels");if(labelHost)labelHost.setAttribute("aria-label",text("Project and constellation names on the map","Названия проектов и созвездий на карте"));
    const legend=$("star-legend");if(legend)legend.textContent=text("Star size scales with GitHub stars · max 10× at 100k · Top 20 pulse","Размер по звёздам GitHub · предел 10× при 100 тыс. · топ‑20 пульсирует");
    const built=document.querySelector(".universe-built");if(built)built.textContent=text("Built from ","Построено по ")+state.stars.length.toLocaleString()+text(" catalog projects"," проектам каталога");
  }
  function enableKeyboardShortcut() {
    document.addEventListener("keydown",(event)=>{
      if(event.target.matches("input,select,textarea,button,a"))return;
      if(event.code==="Escape"){state.keys.clear();state.touch.clear();$("project-panel").hidden=true;}
      if(event.code==="Home")overview();
      if(event.code==="KeyR")randomFlight();
    });
  }
  let loadRetry = 0, starting = false;
  async function start() {
    if (starting) return;
    starting = true; clearTimeout(loadRetry); loadRetry = 0;
    $("universe-error").hidden = true; $("load-state").hidden = false;
    let dataLoaded = false;
    state.loadStarted=performance.now();
    try{
      const progress=$("load-progress");progress.value=0;
      await loadData(); dataLoaded = true; populateFilters();createLabels();
      const savedQuality=(()=>{try{return localStorage.getItem("aip-universe-quality");}catch(_){return null;}})();
      if(savedQuality&&["low","medium","high","ultra","auto"].includes(savedQuality))state.quality=savedQuality;
      $("quality-select").value=state.quality;state.mode=$("mode-select").value;state.speed=Number($("speed-control").value);
      initRenderer();bindCanvas();bindInputs();enableKeyboardShortcut();applyFilters();refreshDynamicText();
      const restored = window.AIPSiteUpdate?.restored?.universe;
      if (restored) {
        for (const [id, value] of Object.entries(restored.fields || {})) {
          const field = $(id); if (!field) continue;
          field.value = value.value; if (typeof value.checked === "boolean") field.checked = value.checked;
        }
        state.activeCategory = new Set(restored.categories || []);
        document.querySelectorAll(".constellation-item").forEach((button) => {
          const selected = state.activeCategory.has(button.dataset.category);
          button.classList.toggle("selected", selected);
          button.setAttribute("aria-pressed", String(!state.activeCategory.size || selected));
        });
        if (restored.camera && Array.isArray(restored.camera.position) && restored.camera.position.length === 3 &&
            restored.camera.position.every(Number.isFinite) && Number.isFinite(restored.camera.yaw) && Number.isFinite(restored.camera.pitch)) state.camera = restored.camera;
        if (Number.isFinite(restored.rotation)) state.universeRotation = restored.rotation;
        state.speed = Number($("speed-control").value); changeQuality($("quality-select").value, false);
        if (restored.selected && state.starById.has(Number(restored.selected))) showProject(Number(restored.selected), false);
        if ($("universe-search").value) searchProjects(); else applyFilters();
      }
      const elapsed=Math.round(performance.now()-state.loadStarted);$("load-progress").value=100;$("load-message").textContent=text("Ready","Готово");
      setTimeout(()=>{$("load-state").hidden=true;},350);state.lastFpsTime=performance.now();state.raf=requestAnimationFrame(draw);
      const requested=Number(new URL(location.href).searchParams.get("project"));if(!restored&&requested&&state.starById.has(requested)){showProject(requested);focusProject(requested);}
      else setStatus(text("Map ready in ","Карта готова за ")+elapsed+" ms");
      if(state.manifest.summary.missingStarCounts||state.manifest.summary.missingLanguageBytes)
        setStatus(text("Map ready · some GitHub metadata is not published","Карта готова · часть метаданных GitHub в каталоге отсутствует"));
    }catch(error){
      showError(error);
      if (!dataLoaded) loadRetry = setTimeout(start, 60000);
    } finally { starting = false; }
  }
  window.addEventListener("online", () => { if (loadRetry) start(); });
  document.addEventListener("DOMContentLoaded",start,{once:true});
})();
