// <parallax-scene> - dependency-free web component for scenes exported by web-parallax-studio.
// Modes: "layers" (separate depth planes moved by CSS transforms), "hybrid" (a connected surface through a
// WebGL depth map, detached planes as cards above it), "depth" (one image and its depth map).
// Inputs: pointer, tilt (gyroscope), scroll, drag (touch).
// MIT License. https://github.com/hlibsuslov/web-parallax-studio

const Base = typeof HTMLElement === "undefined" ? class {} : HTMLElement;
const clamp = (v, lo = -1, hi = 1) => Math.max(lo, Math.min(hi, v));

const CSS = `
:host { display: block; position: relative; overflow: hidden; contain: layout paint; isolation: isolate; }
.stage { position: absolute; left: 0; top: 0; pointer-events: none; }
.mount { position: absolute; inset: 0; }
.plane { position: absolute; inset: 0; will-change: transform; backface-visibility: hidden; }
.plane picture, .plane img, .plane svg-img { position: absolute; display: block; }
.plane img { width: 100%; height: 100%; user-select: none; -webkit-user-drag: none; }
.poster { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; transition: opacity .4s ease; }
.poster.hidden { opacity: 0; pointer-events: none; }
::slotted(*) { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
/* Without fit the poster child keeps sizing the host, so upgrading the element never collapses it (no CLS). */
:host(:not([fit])) ::slotted(img) { position: relative; display: block; height: auto; }
:host([data-live]) ::slotted(*) { visibility: hidden; }
canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
`;

function srcsetOf(list) {
  return list.map((s) => `${s.url} ${s.w}w`).join(", ");
}

function pictureFor(entry, base, alt = "") {
  const pic = document.createElement("picture");
  const set = entry.srcset || {};
  for (const fmt of ["avif", "webp"]) {
    if (!set[fmt]?.length) continue;
    const s = document.createElement("source");
    s.type = `image/${fmt}`;
    s.srcset = srcsetOf(set[fmt].map((x) => ({ ...x, url: new URL(x.url, base).href })));
    pic.append(s);
  }
  const img = document.createElement("img");
  const fallback = entry.svg ? { url: entry.svg } : (set.webp || set.avif || []).at(-1);
  if (fallback) img.src = new URL(fallback.url, base).href;
  if (entry.svg) pic.replaceChildren(); // an SVG scales itself; no raster sources needed
  img.alt = alt;
  img.decoding = "async";
  img.draggable = false;
  pic.append(img);
  return { pic, img };
}

// ---------- input ----------

class Input {
  constructor(host, inputs) {
    this.host = host;
    this.inputs = inputs;
    this.target = { x: 0, y: 0, s: 0 };
    this.listeners = [];
    const on = (t, ev, fn) => {
      t.addEventListener(ev, fn, { passive: true });
      this.listeners.push([t, ev, fn]);
    };
    if (inputs.has("pointer")) {
      on(window, "pointermove", (e) => {
        if (e.pointerType === "touch" && !inputs.has("drag")) return;
        const local = host.getAttribute("pointer-scope") === "element";
        const r = local ? host.getBoundingClientRect() : { left: 0, top: 0, width: innerWidth, height: innerHeight };
        this.target.x = clamp(((e.clientX - r.left) / r.width) * 2 - 1);
        this.target.y = clamp(((e.clientY - r.top) / r.height) * 2 - 1);
        host._wake();
      });
    }
    if (inputs.has("tilt")) {
      on(window, "deviceorientation", (e) => {
        if (e.gamma == null) return;
        this.target.x = clamp(e.gamma / 25);
        this.target.y = clamp((e.beta - 40) / 25);
        host._wake();
      });
    }
    if (inputs.has("scroll")) {
      const onScroll = () => {
        const r = host.getBoundingClientRect();
        // -1 when the element enters from the bottom, +1 when it leaves at the top.
        const p = clamp(1 - (2 * (r.top + r.height)) / (innerHeight + r.height));
        this.target.s = p;
        if (!inputs.has("pointer") && !inputs.has("tilt")) this.target.y = p;
        host._wake();
      };
      on(window, "scroll", onScroll);
      onScroll();
    }
  }
  dispose() {
    for (const [t, ev, fn] of this.listeners) t.removeEventListener(ev, fn);
  }
}

export async function requestTiltPermission() {
  const DOE = globalThis.DeviceOrientationEvent;
  if (typeof DOE?.requestPermission !== "function") return "granted";
  try {
    return await DOE.requestPermission();
  } catch {
    return "denied";
  }
}

// ---------- renderers ----------

function layerRenderer(host, scene, base) {
  const stage = host._stage;
  const root = host._mountRoot;
  const strength = host._num("strength", 0.03);
  const zs = scene.layers.map((l) => l.z);
  const focusZ = scene.focusZ ?? zs[Math.floor(zs.length / 2)];
  const dolly = host._num("dolly", 0);
  const planes = scene.layers.map((layer, i) => {
    const plane = document.createElement("div");
    plane.className = "plane";
    const { pic, img } = pictureFor(layer, base);
    const [bx, by, bw, bh] = layer.box || [0, 0, 1, 1];
    Object.assign(pic.style, { left: `${bx * 100}%`, top: `${by * 100}%`, width: `${bw * 100}%`, height: `${bh * 100}%` });
    if (layer.blur) plane.style.filter = `blur(${layer.blur}px)`;
    plane.append(pic);
    root.append(plane);
    // Positive = nearer than the focus plane (follows the pointer); negative = behind it.
    const factor = focusZ / layer.z - 1;
    const touches = bx <= 0.002 || by <= 0.002 || bx + bw >= 0.998 || by + bh >= 0.998;
    const overscan = touches && !scene.overlay ? 1 + 2 * Math.abs(factor) * strength * 1.15 + (i === 0 ? 0.01 : 0) : 1;
    return { plane, img, pic, factor, overscan, bw, motion: layer.motion, phase: i * 1.7 };
  });
  const sizes = () => {
    const w = stage.getBoundingClientRect().width;
    for (const p of planes) p.img.sizes = `${Math.ceil(w * p.bw * p.overscan)}px`;
  };
  return {
    ready: Promise.all(planes.map((p) => p.img.decode().catch(() => {}))),
    resize: sizes,
    animated: planes.some((p) => p.motion),
    render({ x, y, s }, t) {
      for (const p of planes) {
        const k = p.factor * strength * 100;
        let tx = x * k, ty = y * k * 0.7, rot = 0;
        if (p.motion && t != null) {
          const period = p.motion.period || 6;
          const w = (2 * Math.PI * t) / period + p.phase;
          ty += (p.motion.float || 0) * 100 * Math.sin(w);
          tx += (p.motion.drift || 0) * 100 * Math.cos(w);
          rot = (p.motion.rotate || 0) * Math.sin(w);
        }
        const scale = p.overscan * (1 + dolly * Math.max(0, p.factor) * (s + 1) * 0.5);
        p.plane.style.transform = `translate3d(${tx.toFixed(3)}%, ${ty.toFixed(3)}%, 0) rotate(${rot.toFixed(3)}deg) scale(${scale.toFixed(4)})`;
      }
    },
  };
}

const VS = `attribute vec2 p; varying vec2 uv;
void main(){ uv = p * 0.5 + 0.5; uv.y = 1.0 - uv.y; gl_Position = vec4(p, 0.0, 1.0); }`;
// Steep parallax: march from the nearest depth level to the farthest; the first level whose
// surface reaches it is what this pixel sees. Nearer surfaces correctly occlude farther ones.
const FS = `precision highp float; varying vec2 uv;
uniform sampler2D color, depth; uniform vec2 off; uniform float focus, zoom, flip;
float near(vec2 c){ float d = texture2D(depth, c).r; return mix(d, 1.0 - d, flip); }
void main(){
  vec2 c = (uv - 0.5) / zoom + 0.5;
  const int STEPS = 40;
  vec2 hit = c + off * focus;
  for (int i = 0; i < STEPS; i++) {
    float level = 1.0 - float(i) / float(STEPS - 1);
    vec2 q = c - off * (level - focus);
    if (near(q) >= level) { hit = q; break; }
  }
  gl_FragColor = texture2D(color, clamp(hit, 0.0, 1.0));
}`;

function loadImage(src) {
  return new Promise((ok, fail) => {
    const i = new Image();
    i.crossOrigin = "anonymous";
    i.onload = () => ok(i);
    i.onerror = fail;
    i.src = src;
  });
}

async function depthRenderer(host, scene, base, colorSrcset = scene.poster.srcset) {
  const root = host._mountRoot; // captured now: a remount during the awaits leaves this one detached
  const strength = host._num("strength", 0.03) * 1.4;
  const w = host.getBoundingClientRect().width * devicePixelRatio;
  const colorSet = colorSrcset.webp;
  const best = colorSet.find((s) => s.w >= w) || colorSet.at(-1);
  const [color, depth] = await Promise.all([loadImage(new URL(best.url, base).href), loadImage(new URL(scene.depth.map, base).href)]);
  const canvas = document.createElement("canvas");
  root.append(canvas);
  const gl = canvas.getContext("webgl", { premultipliedAlpha: false, antialias: false });
  if (!gl) throw new Error("WebGL unavailable");
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    host._showFallback();
  });
  canvas.addEventListener("webglcontextrestored", () => host._mount());
  const sh = (type, src) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  };
  const prog = gl.createProgram();
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS));
  gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(prog);
  gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, "p");
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  [color, depth].forEach((img, unit) => {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    gl.uniform1i(gl.getUniformLocation(prog, unit ? "depth" : "color"), unit);
  });
  const u = (n) => gl.getUniformLocation(prog, n);
  const focus = host._num("focus", scene.depth.focus ?? 0.35);
  gl.uniform1f(u("focus"), focus);
  gl.uniform1f(u("zoom"), 1 + strength * 2.2);
  gl.uniform1f(u("flip"), scene.depth.convention === "black-near" ? 1 : 0);
  let last = { x: 0, y: 0, s: 0 };
  const draw = (v) => {
    last = v;
    gl.uniform2f(u("off"), -v.x * strength, -v.y * strength * 0.7);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  return {
    ready: Promise.resolve(),
    strength,
    focus,
    zoom: 1 + strength * 2.2,
    dispose() {
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    },
    resize() {
      const r = host._stage.getBoundingClientRect();
      canvas.width = Math.round(r.width * devicePixelRatio);
      canvas.height = Math.round(r.height * devicePixelRatio);
      gl.viewport(0, 0, canvas.width, canvas.height);
      draw(last);
    },
    render: draw,
  };
}

// Hybrid: the connected surface renders through the depth map; detached layers (birds, clouds, props)
// float above as cards, displaced by the same law as the depth surface at their nearness.
async function hybridRenderer(host, scene, base) {
  const root = host._mountRoot;
  const surface = await depthRenderer(host, scene, base, scene.hybrid.base.srcset);
  const { strength, focus, zoom } = surface;
  const cards = scene.hybrid.overlays.map((layer, i) => {
    const plane = document.createElement("div");
    plane.className = "plane";
    const { pic, img } = pictureFor(layer, base);
    const [bx, by, bw, bh] = layer.box;
    Object.assign(pic.style, { left: `${bx * 100}%`, top: `${by * 100}%`, width: `${bw * 100}%`, height: `${bh * 100}%` });
    plane.append(pic);
    root.append(plane);
    return { plane, img, bw, k: (layer.near - focus) * zoom * 100, motion: layer.motion, phase: i * 1.7 };
  });
  return {
    dispose: () => surface.dispose(),
    ready: Promise.all(cards.map((c) => c.img.decode().catch(() => {}))),
    animated: cards.some((c) => c.motion),
    resize() {
      surface.resize();
      const w = host._stage.getBoundingClientRect().width;
      for (const c of cards) c.img.sizes = `${Math.ceil(w * c.bw * zoom)}px`;
    },
    render(v, t) {
      surface.render(v);
      for (const c of cards) {
        let tx = -v.x * strength * c.k, ty = -v.y * strength * 0.7 * c.k, rot = 0;
        if (c.motion && t != null) {
          const w = (2 * Math.PI * t) / (c.motion.period || 6) + c.phase;
          ty += (c.motion.float || 0) * 100 * Math.sin(w);
          tx += (c.motion.drift || 0) * 100 * Math.cos(w);
          rot = (c.motion.rotate || 0) * Math.sin(w);
        }
        c.plane.style.transform = `translate3d(${tx.toFixed(3)}%, ${ty.toFixed(3)}%, 0) rotate(${rot.toFixed(3)}deg) scale(${zoom.toFixed(4)})`;
      }
    },
  };
}

/** Centre of scene.safe ([x, y, w, h] fractions) or of the canvas. */
function safeCenter(scene) {
  const s = Array.isArray(scene.safe) && scene.safe.length === 4 && scene.safe.every(Number.isFinite) ? scene.safe : null;
  return s ? [clamp(s[0] + s[2] / 2, 0, 1), clamp(s[1] + s[3] / 2, 0, 1)] : [0.5, 0.5];
}

// ---------- element ----------

export class ParallaxScene extends Base {
  static observedAttributes = ["src"];

  constructor() {
    super();
    this._root = this.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = CSS;
    this._stage = document.createElement("div");
    this._stage.className = "stage";
    // Children (e.g. a server-rendered poster <img>) show until the scene is live: LCP and no-JS fallback.
    this._root.append(style, document.createElement("slot"), this._stage);
    this._raf = 0;
    this._visible = true;
    this._reduce = matchMedia("(prefers-reduced-motion: reduce)");
  }

  _num(name, dflt) {
    const v = parseFloat(this.getAttribute(name));
    return Number.isFinite(v) ? v : dflt;
  }

  set scene(obj) {
    this._sceneObj = obj;
    if (this.isConnected) this._mount();
  }

  connectedCallback() {
    if (this.getAttribute("loading") !== "lazy" || typeof IntersectionObserver === "undefined") {
      this._mount();
      return;
    }
    // Lazy scenes fetch nothing (scene.json, layers, depth) until they come near the viewport.
    this._lazy?.disconnect();
    this._lazy = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      this._lazy.disconnect();
      this._lazy = null;
      if (this.isConnected) this._mount();
    }, { rootMargin: "300px 0px" });
    this._lazy.observe(this);
  }

  disconnectedCallback() {
    this._lazy?.disconnect();
    this._lazy = null;
    this._teardown();
  }

  attributeChangedCallback(name, old, val) {
    if (old !== null && old !== val && this.isConnected) this._mount();
  }

  _teardown() {
    this._token = null; // any mount still awaiting sees it is stale and stops
    cancelAnimationFrame(this._raf);
    this._raf = 0;
    this._input?.dispose();
    this._io?.disconnect();
    this._ro?.disconnect();
    this._reduce.removeEventListener("change", this._onReduce);
    if (this._onTap) this.removeEventListener("click", this._onTap);
    this._renderer?.dispose?.();
    this._stage.replaceChildren();
    this._root.querySelector(".poster")?.remove();
    this.removeAttribute("data-live");
    this._renderer = null;
  }

  /** WebGL lost or renderer failed: show the poster (or the slotted fallback) again. */
  _showFallback() {
    this.removeAttribute("data-live");
    this._root.querySelector(".poster")?.classList.remove("hidden");
  }

  async _mount() {
    try {
      await this._mountOnce();
    } catch (err) {
      console.warn("[parallax-scene]", err);
      this._showFallback();
    }
  }

  async _mountOnce() {
    this._teardown();
    const token = (this._token = Symbol());
    const live = () => token === this._token && this.isConnected;
    this._mountRoot = document.createElement("div");
    this._mountRoot.className = "mount";
    this._stage.append(this._mountRoot);
    const src = this.getAttribute("src");
    const base = new URL(src || ".", location.href);
    let scene = this._sceneObj;
    if (!scene) {
      const res = await fetch(base);
      if (!res.ok) throw new Error(`scene ${base} answered ${res.status}`);
      scene = await res.json();
    }
    if (!live()) return;
    this._scene = scene;

    const alt = this.getAttribute("alt");
    if (alt) {
      this.setAttribute("role", "img");
      this.setAttribute("aria-label", alt);
    } else {
      this.setAttribute("aria-hidden", "true");
    }
    if (!this.getAttribute("fit")) this.style.aspectRatio ||= `${scene.width} / ${scene.height}`;

    let poster;
    if (scene.poster && !this.children.length) {
      ({ img: poster } = pictureFor(scene.poster, base, alt || ""));
      poster.className = "poster";
      if (this.getAttribute("fit") === "cover") poster.style.objectPosition = safeCenter(scene).map((v) => `${v * 100}%`).join(" ");
      const lqip = scene.poster.lqip;
      if (typeof lqip === "string" && /^data:image\/(webp|png|jpeg);base64,[A-Za-z0-9+/=]+$/.test(lqip)) {
        poster.style.background = `center / cover url("${lqip}")`;
      }
      poster.loading = this.getAttribute("loading") || "eager";
      poster.fetchPriority = this.hasAttribute("priority") ? "high" : "auto";
      this._root.append(poster);
    }

    let mode = this.getAttribute("mode") || scene.mode;
    if (mode === "hybrid" && !scene.hybrid) mode = "layers";
    if (scene.mode === "frames") {
      throw new Error("turntable (frames) scenes are no longer supported; re-export the object as a layered scene");
    }
    try {
      this._renderer = mode === "depth" ? await depthRenderer(this, scene, base)
        : mode === "hybrid" ? await hybridRenderer(this, scene, base)
          : layerRenderer(this, scene, base);
    } catch (err) {
      console.warn("[parallax-scene] falling back to the poster:", err);
      return;
    }
    if (!live()) {
      this._renderer?.dispose?.();
      return;
    }

    const inputs = new Set((this.getAttribute("inputs") || "pointer tilt").split(/\s+/).filter(Boolean));
    this._input = new Input(this, inputs);
    this._cur = { x: 0, y: 0, s: this._input.target.s };
    this._ro = new ResizeObserver(() => this._layout());
    this._ro.observe(this);
    this._io = new IntersectionObserver(([e]) => {
      this._visible = e.isIntersecting;
      this._wake();
    });
    this._io.observe(this);
    this._onReduce = () => this._wake();
    this._reduce.addEventListener("change", this._onReduce);
    if (inputs.has("tilt") && typeof globalThis.DeviceOrientationEvent?.requestPermission === "function") {
      this._onTap = () => requestTiltPermission();
      this.addEventListener("click", this._onTap, { once: true });
    }
    this._layout();
    await this._renderer.ready;
    if (!live()) return;
    this._renderer.render(this._cur, this._reduce.matches ? null : 0);
    poster?.classList.add("hidden");
    this.setAttribute("data-live", "");
    this.dispatchEvent(new CustomEvent("parallax-ready", { bubbles: true }));
    this._wake();
  }

  _layout() {
    const r = this.getBoundingClientRect();
    const ar = this._scene.width / this._scene.height;
    let w = r.width, h = r.width / ar;
    const cover = this.getAttribute("fit") === "cover";
    if (cover && h < r.height) {
      h = r.height;
      w = h * ar;
    }
    // Cover crops: keep the scene's safe area (subject, copy space) as central as the crop allows.
    const [cx, cy] = cover ? safeCenter(this._scene) : [0.5, 0.5];
    const left = Math.min(0, Math.max(r.width - w, r.width / 2 - cx * w));
    const top = Math.min(0, Math.max(r.height - h, r.height / 2 - cy * h));
    Object.assign(this._stage.style, { width: `${w}px`, height: `${h}px`, left: `${left}px`, top: `${top}px`, transform: "none" });
    this._renderer?.resize();
  }

  /** Stop all movement (for a user-facing pause control). */
  pause() {
    this._paused = true;
  }

  play() {
    this._paused = false;
    this._wake();
  }

  /** Called on user input and visibility changes: restarts the 5 s idle-motion window. */
  _wake() {
    this._lastInput = performance.now();
    this._schedule();
  }

  _schedule() {
    if (!this._raf && this._renderer) this._raf = requestAnimationFrame((t) => this._tick(t));
  }

  _tick(time) {
    this._raf = 0;
    if (!this._visible || !this._renderer) return;
    const still = this._reduce.matches || this._paused;
    const t = still ? { x: 0, y: 0, s: 0 } : this._input.target;
    const c = this._cur;
    const k = 0.075;
    c.x += (t.x - c.x) * k;
    c.y += (t.y - c.y) * k;
    c.s += (t.s - c.s) * k;
    // WCAG 2.2.2: motion that starts by itself stops within 5 s unless idle="loop" (then give users pause()).
    const idleFor = time - (this._lastInput ?? time);
    const animated = this._renderer.animated && !still && (this.getAttribute("idle") === "loop" || idleFor < 5000);
    if (animated) this._frozen = time / 1000;
    this._renderer.render(c, this._reduce.matches ? null : this._frozen ?? 0);
    this.style.setProperty("--ps-x", c.x.toFixed(4));
    this.style.setProperty("--ps-y", c.y.toFixed(4));
    const moving = Math.abs(t.x - c.x) + Math.abs(t.y - c.y) + Math.abs(t.s - c.s) > 0.0005;
    if (moving || animated) this._schedule();
  }
}

if (typeof customElements !== "undefined" && !customElements.get("parallax-scene")) {
  customElements.define("parallax-scene", ParallaxScene);
}
