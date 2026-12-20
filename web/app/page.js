"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const MAX_ZOOM = 16;
const MAX_PRINT_MP = 200;

function fmtBytes(n) {
  return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.round(n / 1024) + " KB";
}

const DEFAULT_DPI = 300; // same rule as the backend (output_dpi in backend/common/sizing.py)

/* DPI stored in the file itself (JPEG JFIF/EXIF, PNG pHYs), or null when there is none. */
async function readDpi(file) {
  try {
    const b = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
    const ok = (v) => (v >= 10 ? Math.round(v) : null);
    if (b.getUint32(0) === 0x89504e47) { // PNG: look for the pHYs chunk
      for (let i = 8; i + 8 < b.byteLength;) {
        const len = b.getUint32(i), type = b.getUint32(i + 4);
        if (type === 0x70485973) return b.getUint8(i + 16) === 1 ? ok(b.getUint32(i + 8) * 0.0254) : null; // "pHYs", per metre
        if (type === 0x49444154) return null; // "IDAT": image data started, no pHYs
        i += 12 + len;
      }
      return null;
    }
    if (b.getUint16(0) !== 0xffd8) return null; // not a JPEG
    let exifDpi = null;
    for (let i = 2; i + 4 < b.byteLength;) {
      const marker = b.getUint16(i), len = b.getUint16(i + 2);
      if (marker === 0xffda) break; // start of scan
      if (marker === 0xffe0 && b.getUint32(i + 4) === 0x4a464946) { // APP0 "JFIF"
        const unit = b.getUint8(i + 11), x = b.getUint16(i + 12);
        if (unit === 1) return ok(x);
        if (unit === 2) return ok(x * 2.54);
      }
      if (marker === 0xffe1 && b.getUint32(i + 4) === 0x45786966) { // APP1 "Exif"
        const t = i + 10, le = b.getUint16(t) === 0x4949;
        const u16 = (o) => b.getUint16(t + o, le), u32 = (o) => b.getUint32(t + o, le);
        const ifd = u32(4);
        let x = null, unit = 2;
        for (let k = 0, n = u16(ifd); k < n; k++) {
          const e = ifd + 2 + k * 12, tag = u16(e);
          if (tag === 0x011a) { const o = u32(e + 8); x = u32(o) / (u32(o + 4) || 1); }
          if (tag === 0x0128) unit = u16(e + 8);
        }
        if (x) exifDpi = ok(unit === 3 ? x * 2.54 : x);
      }
      i += 2 + len;
    }
    return exifDpi;
  } catch {
    return null;
  }
}

function printSize(w, h, dpi) {
  const wi = w / dpi, hi = h / dpi;
  const fmt = (v) => (v >= 100 ? v.toFixed(0) : v.toFixed(1));
  const feet = wi >= 36 ? ` · ${fmt(wi / 12)} × ${fmt(hi / 12)} ft` : "";
  return `${fmt(wi)} × ${fmt(hi)} in (${fmt(wi * 2.54)} × ${fmt(hi * 2.54)} cm)${feet}`;
}

function readDims(url) {
  return new Promise((resolve, reject) => {
    const im = new Image();
    im.onload = () => resolve({ w: im.naturalWidth, h: im.naturalHeight });
    im.onerror = reject;
    im.src = url;
  });
}

/* Zoomable / pannable viewer. With `after` it becomes a before/after comparison. */
function Viewer({ before, after, w, h, busy, elapsed, busyNote, beforeLabel, scaleLabel, onDownload, onCancel }) {
  const stageRef = useRef(null);
  const [view, setView] = useState({ s: 1, tx: 0, ty: 0 });
  const [fitS, setFitS] = useState(1);
  const [pos, setPos] = useState(50);
  const [panning, setPanning] = useState(false);
  const drag = useRef(null);
  const compare = !!after;

  const fit = useCallback(() => {
    const el = stageRef.current;
    if (!el) return;
    const sw = el.clientWidth, sh = el.clientHeight;
    const s = Math.min(sw / w, sh / h);
    setFitS(s);
    setView({ s, tx: (sw - w * s) / 2, ty: (sh - h * s) / 2 });
  }, [w, h]);

  useEffect(() => { fit(); }, [fit, compare]);

  const zoomAt = useCallback((factor, mx, my) => {
    setView((v) => {
      const min = Math.min(fitS * 0.5, 1);
      const ns = Math.min(MAX_ZOOM, Math.max(min, v.s * factor));
      const k = ns / v.s;
      return { s: ns, tx: mx - (mx - v.tx) * k, ty: my - (my - v.ty) * k };
    });
  }, [fitS]);

  useEffect(() => {
    const el = stageRef.current;
    const onWheel = (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  const center = () => [stageRef.current.clientWidth / 2, stageRef.current.clientHeight / 2];
  const oneToOne = () => {
    const el = stageRef.current;
    setView({ s: 1, tx: (el.clientWidth - w) / 2, ty: (el.clientHeight - h) / 2 });
  };

  const onDown = (e) => {
    if (e.target.closest(".zoombox, .dl, .cancel")) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    if (e.target.closest(".handle")) drag.current = { type: "slider" };
    else { drag.current = { type: "pan", x: e.clientX, y: e.clientY }; setPanning(true); }
  };
  const onMove = (e) => {
    const d = drag.current;
    if (!d) return;
    if (d.type === "slider") {
      const r = stageRef.current.getBoundingClientRect();
      setPos(Math.min(100, Math.max(0, ((e.clientX - r.left) / r.width) * 100)));
    } else {
      const dx = e.clientX - d.x, dy = e.clientY - d.y;
      d.x = e.clientX; d.y = e.clientY;
      setView((v) => ({ ...v, tx: v.tx + dx, ty: v.ty + dy }));
    }
  };
  const onUp = () => { drag.current = null; setPanning(false); };

  const contentStyle = {
    width: w, height: h,
    transform: `translate(${view.tx}px, ${view.ty}px) scale(${view.s})`,
  };
  const crisp = view.s > 1.5 ? "crisp" : "";

  return (
    <div
      ref={stageRef}
      className={"stage" + (panning ? " panning" : "")}
      onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
      onDoubleClick={(e) => { if (!e.target.closest(".zoombox, .dl, .cancel")) fit(); }}
    >
      {compare && (
        <div className="layer">
          <div className="content" style={contentStyle}><img src={after} alt="Result" draggable={false} /></div>
        </div>
      )}
      <div className="layer" style={compare ? { clipPath: `inset(0 ${100 - pos}% 0 0)` } : undefined}>
        <div className="content" style={contentStyle}>
          <img className={crisp} src={before} alt="Original" draggable={false} />
        </div>
      </div>

      {compare ? (
        <>
          <span className="tag l"><small>BEFORE</small> {beforeLabel}</span>
          <span className="tag r"><small>AFTER</small> {scaleLabel}</span>
          <div className="handle" style={{ left: `${pos}%` }}>
            <span className="side-l">◀ Before</span><i>⇄</i><span className="side-r">After ▶</span>
          </div>
          <button className="primary dl" onClick={onDownload}>↓ Download</button>
        </>
      ) : (
        <span className="tag l"><small>INPUT</small> {beforeLabel}</span>
      )}

      <div className="zoombox">
        <button onClick={() => zoomAt(1 / 1.4, ...center())} aria-label="Zoom out">−</button>
        <span className="z">{Math.round(view.s * 100)}%</span>
        <button onClick={() => zoomAt(1.4, ...center())} aria-label="Zoom in">+</button>
        <span className="sep" />
        <button onClick={fit}>Fit</button>
        <button onClick={oneToOne}>100%</button>
      </div>

      {busy && (
        <div className="busy">
          <div>
            <div className="spin" />
            <b>Processing your image…</b>
            <p className="hint">{elapsed}s elapsed · {busyNote}</p>
            <button className="cancel" onClick={onCancel}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}

const TOOLS = [
  { id: "ready", name: "Ready to Print", icon: "✦", title: "Ready to Print", sub: "Enhance image resolution while maintaining quality" },
  { id: "blur", name: "Anti Blur", icon: "◎", title: "Anti Blur", sub: "Remove blur from your design" },
  { id: "scaler", name: "Super Scaler", icon: "⤢", title: "Super Scaler", sub: "Convert your images into print ready photos" },
];
// Ready to Print · Basic presets (they set the same values the Advanced controls show)
const SIZES = [[2, "Double size (2x)"], [3, "Triple size (3x)"], [4, "Four times size (4x)"]];
const CHANGES = [[15, "Less changes"], [35, "More changes"], [65, "A lot of changes"]];
const LOOKS = [[30, "Fresh look"], [60, "Similar look"], [85, "Same look"]];
const BUSY_NOTE = {
  ready: "Gemini takes about 30–90 s",
  blur: "Pro takes about 30–60 s, Legacy a few seconds",
  scaler: "Neutral takes seconds, Creative about 30–60 s, 8x takes longer",
};

function Info({ text }) {
  return <i className="info" title={text} aria-label={text}>?</i>;
}

function Seg({ items, value, onChange, disabled }) {
  return (
    <div className="seg">
      {items.map(([v, label]) => (
        <button key={v} className={value === v ? "on" : ""} onClick={() => onChange(v)} disabled={disabled}>{label}</button>
      ))}
    </div>
  );
}

function Slider({ value, onChange, disabled, suffix }) {
  return (
    <div className="slider">
      <input type="range" min="0" max="100" value={value} disabled={disabled} onChange={(e) => onChange(+e.target.value)} />
      <div className="num">
        <input type="number" min="0" max="100" value={value} disabled={disabled}
          onChange={(e) => onChange(Math.max(0, Math.min(100, +e.target.value || 0)))} />
        {suffix && <span>{suffix}</span>}
      </div>
    </div>
  );
}

async function errorText(res) {
  try { return (await res.json()).detail || `Server error (${res.status})`; } catch { return `Server error (${res.status})`; }
}
const BACKEND_DOWN = "Could not reach the backend. Is the API running on port 8000?";

export default function Home() {
  const inputRef = useRef(null);
  const abortRef = useRef(null);
  const [over, setOver] = useState(false);
  const [file, setFile] = useState(null);
  const [srcUrl, setSrcUrl] = useState(null);
  const [srcDims, setSrcDims] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState("");
  const [tool, setTool] = useState("ready"); // "ready" | "blur" | "scaler"
  const [imgUrl, setImgUrl] = useState("");
  const [fetching, setFetching] = useState(false);

  // Ready to Print
  const [mode, setMode] = useState("basic");
  const [scale, setScale] = useState(2);
  const [creativity, setCreativity] = useState(35);
  const [resemblance, setResemblance] = useState(60);
  const [outFmt, setOutFmt] = useState("png");
  const [promptOn, setPromptOn] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [dpi, setDpi] = useState(300);
  const [keepDpi, setKeepDpi] = useState(true);
  const [srcDpi, setSrcDpi] = useState(null); // DPI written in the original file, or null
  const [original, setOriginal] = useState(null); // the image the user uploaded
  const [steps, setSteps] = useState([]); // tool results already applied to the current input

  // Super Scaler
  const [sMode, setSMode] = useState("neutral"); // "neutral" | "creative" | "detail"
  const [sColour, setSColour] = useState("pure"); // "pure" | "prism"
  const [sQuality, setSQuality] = useState("keep"); // "keep" | "enlarge"
  const [sSize, setSSize] = useState(2); // 2 | 4 | 8
  const [sRefine, setSRefine] = useState("medium"); // "off" | "soft" | "medium" | "strong"

  // Anti Blur
  const [blurModel, setBlurModel] = useState("pro"); // "pro" | "legacy"
  const [blurStyle, setBlurStyle] = useState("neutral"); // "neutral" | "creative"

  // Super Scaler

  const meta = TOOLS.find((t) => t.id === tool);

  // Ready to Print output size
  const readyOut = srcDims && { w: srcDims.w * scale, h: srcDims.h * scale };
  const readyTooBig = readyOut && (readyOut.w * readyOut.h) / 1e6 > MAX_PRINT_MP;

  // Super Scaler output size ("Enlarge to 1100px" first enlarges small images)
  const scalerOut = srcDims && (() => {
    const k = sQuality === "enlarge" && Math.max(srcDims.w, srcDims.h) < 1100 ? 1100 / Math.max(srcDims.w, srcDims.h) : 1;
    const bw = Math.round(srcDims.w * k), bh = Math.round(srcDims.h * k);
    const fits = (n) => (bw * n * bh * n) / 1e6 <= MAX_PRINT_MP;
    const w = bw * sSize, h = bh * sSize;
    return { w, h, tooBig: !fits(sSize), best: [8, 4, 2].find(fits) };
  })();


  useEffect(() => {
    if (!busy) return;
    const t0 = Date.now();
    const id = setInterval(() => setElapsed(((Date.now() - t0) / 1000) | 0), 500);
    return () => clearInterval(id);
  }, [busy]);

  const pick = async (f, chainSteps = []) => {
    if (!f) return;
    if (!f.type.startsWith("image/")) { setError("Please choose an image file (PNG, JPG or WebP)."); return; }
    setError("");
    if (srcUrl) URL.revokeObjectURL(srcUrl);
    if (result) URL.revokeObjectURL(result.url);
    const url = URL.createObjectURL(f);
    setFile(f); setSrcUrl(url); setResult(null); setSrcDims(null); setSrcDpi(null);
    setSteps(chainSteps);
    if (!chainSteps.length) setOriginal(f);
    readDpi(f).then(setSrcDpi);
    try { setSrcDims(await readDims(url)); } catch { setError("This image could not be opened."); }
  };

  const loadFromUrl = async () => {
    const link = imgUrl.trim();
    if (!link) return;
    setFetching(true); setError("");
    try {
      const res = await fetch(`${API}/api/fetch-image?url=${encodeURIComponent(link)}`);
      if (!res.ok) throw new Error(await errorText(res));
      const blob = await res.blob();
      await pick(new File([blob], res.headers.get("X-Filename") || "image.png", { type: blob.type }));
      setImgUrl("");
    } catch (e) {
      setError(e instanceof TypeError ? BACKEND_DOWN : e.message);
    } finally {
      setFetching(false);
    }
  };

  const reset = () => {
    if (srcUrl) URL.revokeObjectURL(srcUrl);
    if (result) URL.revokeObjectURL(result.url);
    setFile(null); setSrcUrl(null); setSrcDims(null); setResult(null); setError("");
    setOriginal(null); setSteps([]);
  };

  // One request per tool; each tool has its own API endpoint
  const buildRequest = () => {
    const fd = new FormData();
    fd.append("file", file);
    if (tool === "ready") {
      fd.append("scale", scale);
      fd.append("creativity", creativity);
      fd.append("resemblance", resemblance);
      if (promptOn && prompt.trim()) fd.append("prompt", prompt.trim());
      fd.append("output_format", outFmt);
      if (!keepDpi) fd.append("dpi", dpi);
      return [`${API}/api/ready-to-print`, fd, `Ready to Print ${scale}x`];
    }
    if (tool === "blur") {
      fd.append("model", blurModel);
      if (blurModel === "pro") fd.append("style", blurStyle);
      if (!keepDpi) fd.append("dpi", dpi);
      const how = blurModel === "legacy" ? "Legacy" : blurStyle === "creative" ? "Pro · Creative+" : "Pro · Neutral";
      return [`${API}/api/anti-blur`, fd, `Anti Blur ${how}`];
    }
    fd.append("mode", sMode);
    fd.append("colour", sColour);
    fd.append("quality", sQuality);
    fd.append("size", sSize);
    fd.append("refine", sRefine);
    if (!keepDpi) fd.append("dpi", dpi);
    return [`${API}/api/super-scaler`, fd, `Super Scaler ${sSize}x · ${{ creative: "Creative", detail: "Detail" }[sMode] || "Neutral"}${sRefine === "off" ? "" : ` · Tile refine ${sRefine}`}`];
  };

  const run = async () => {
    setBusy(true); setElapsed(0); setError("");
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const [url, body, label] = buildRequest();
      const res = await fetch(url, { method: "POST", body, signal: ctrl.signal });
      if (!res.ok) throw new Error(await errorText(res));
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const d = await readDims(objUrl);
      if (result) URL.revokeObjectURL(result.url);
      setResult({
        url: objUrl, blob, w: d.w, h: d.h, tool, label,
        outputFile: res.headers.get("X-Output-File"),
        fullSize: res.headers.get("X-Full-Size"),
      });
    } catch (e) {
      if (e.name === "AbortError") return;
      setError(e instanceof TypeError ? BACKEND_DOWN : e.message);
    } finally {
      setBusy(false);
    }
  };

  const cancel = () => abortRef.current?.abort();

  // Chain tools: the latest result becomes the new input (e.g. Ready to Print → Anti Blur → Super Scaler).
  // Big results are shown as a preview, so the full-size file is fetched from the server.
  const useResult = async () => {
    try {
      let blob = result.blob;
      if (result.fullSize && result.fullSize !== `${result.w}x${result.h}`) {
        const res = await fetch(`${API}/api/files/${encodeURIComponent(result.outputFile)}`);
        if (!res.ok) throw new Error(await errorText(res));
        blob = await res.blob();
      }
      const base = file.name.replace(/\.[^.]+$/, "");
      const ext = blob.type === "image/jpeg" ? "jpg" : "png";
      await pick(new File([blob], `${base}_${result.tool}.${ext}`, { type: blob.type || "image/png" }), [...steps, result.label]);
    } catch (e) {
      setError(e instanceof TypeError ? BACKEND_DOWN : e.message);
    }
  };

  // Switching tool after a run continues from the latest result, not the original upload
  const selectTool = async (id) => {
    if (id === tool) return;
    if (result) await useResult();
    setTool(id);
  };

  const backToOriginal = () => pick(original);

  const serverDownload = (name) => {
    const a = document.createElement("a");
    a.href = `${API}/api/files/${encodeURIComponent(name)}`; // sent as an attachment, page stays put
    a.click();
  };

  const download = () => serverDownload(result.outputFile); // full size, with format + DPI from the server

  // Output pixels of the selected tool, and the DPI that will be written into the file
  const outDims = tool === "ready" ? readyOut : tool === "blur" ? srcDims : scalerOut;
  const effDpi = keepDpi ? (srcDpi || DEFAULT_DPI) : dpi;

  const dpiCard = (
    <div className="card">
      <div className="lbl between">
        <span>DPI <Info text="The resolution (dots per inch) written into the output file." /></span>
        <label className="check"><input type="checkbox" checked={keepDpi} onChange={(e) => setKeepDpi(e.target.checked)} disabled={busy} /> Keep as is
          <Info text="Keep the DPI of your original image (300 if it has none)." /></label>
      </div>
      <div className="slider">
        <input type="range" min="72" max="600" step="1" value={dpi} disabled={busy || keepDpi} onChange={(e) => setDpi(+e.target.value)} />
        <div className="num"><input type="number" min="10" max="1200" value={dpi} disabled={busy || keepDpi}
          onChange={(e) => setDpi(Math.max(10, Math.min(1200, +e.target.value || 300)))} /></div>
      </div>
      {file && (
        <p className="note">
          {keepDpi && (srcDpi ? `Original file: ${srcDpi} DPI. ` : `Original file has no DPI, so ${DEFAULT_DPI} DPI will be written. `)}
          {outDims && <>Prints at <b className="hl">{printSize(outDims.w, outDims.h, effDpi)}</b> at {effDpi} DPI.</>}
        </p>
      )}
    </div>
  );

  const viewW = result ? result.w : srcDims?.w;
  const viewH = result ? result.h : srcDims?.h;
  const runDisabled = busy || !srcDims || (tool === "ready" && readyTooBig) || (tool === "scaler" && scalerOut?.tooBig);

  return (
    <main className="app">
      {/* ---------- Left: tool menu ---------- */}
      <nav className="menu" aria-label="Tools">
        <header className="brand">
          <div className="logo">✦</div>
          <div><h1>AI Image Studio</h1><p>Print-ready images</p></div>
        </header>
        <div className="group">Upscalers</div>
        {TOOLS.map((t) => (
          <button key={t.id} className={"item" + (tool === t.id ? " on" : "")} onClick={() => selectTool(t.id)} disabled={busy}>
            <span className="ic">{t.icon}</span>{t.name}
          </button>
        ))}
      </nav>

      {/* ---------- Center: the image ---------- */}
      <section className="work">
        {error && <div className="error">{error}</div>}
        {!file ? (
          <div
            className={"drop" + (over ? " over" : "")}
            onClick={() => inputRef.current.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}
          >
            <div>
              <div className="up">↑</div>
              <strong>No image selected</strong>
              <span>Drop an image here, click to browse, or paste an image URL on the right</span>
            </div>
          </div>
        ) : viewW ? (
          <Viewer before={srcUrl} after={result?.url} w={viewW} h={viewH} busy={busy} elapsed={elapsed}
            busyNote={BUSY_NOTE[tool]} beforeLabel={steps.length ? steps[steps.length - 1] : "Original"} scaleLabel={result?.label} onDownload={download} onCancel={cancel} />
        ) : (
          <div className="stage" />
        )}
        {file && (
          <p className="hint">
            {result ? "Drag the slider to compare · scroll to zoom · drag to pan · double-click to fit"
              : "Scroll to zoom and drag to pan to inspect your image"}
          </p>
        )}
        <input ref={inputRef} type="file" accept="image/*" hidden onChange={(e) => { pick(e.target.files[0]); e.target.value = ""; }} />
      </section>

      {/* ---------- Right: input + controls for the selected tool ---------- */}
      <aside className="controls">
        <header className="ttl">
          <h2>{meta.title}</h2>
          <p>{meta.sub}</p>
        </header>

        <div className="card">
          <button className="upload" onClick={() => inputRef.current.click()} disabled={busy}>⇧ Upload image</button>
          <label className="lbl">Or paste image URL</label>
          <div className="row">
            <input className="text" type="url" placeholder="https://example.com/image.png" value={imgUrl}
              onChange={(e) => setImgUrl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && loadFromUrl()} disabled={busy || fetching} />
            <button onClick={loadFromUrl} disabled={busy || fetching || !imgUrl.trim()}>{fetching ? "…" : "Use URL"}</button>
          </div>
          {file && (
            <div className="meta">
              <b title={file.name}>{file.name}</b>
              <span>{srcDims ? `${srcDims.w} × ${srcDims.h}` : "…"} · {fmtBytes(file.size)}</span>
              <span className="chain">Input: {steps.length ? <>Original → {steps.join(" → ")}</> : "your original upload"}</span>
              {steps.length > 0 && <button className="link" onClick={backToOriginal} disabled={busy}>↺ Start again from the original</button>}
            </div>
          )}
        </div>

        {tool === "ready" && (
          <>
            <Seg items={[["basic", "Basic"], ["advanced", "Advanced"]]} value={mode} onChange={setMode} disabled={busy} />

            {mode === "basic" ? (
              <>
                <Seg items={SIZES} value={scale} onChange={setScale} disabled={busy} />
                <Seg items={CHANGES} value={creativity} onChange={setCreativity} disabled={busy} />
                <Seg items={LOOKS} value={resemblance} onChange={setResemblance} disabled={busy} />
              </>
            ) : (
              <>
                <div className="grid2">
                  <div className="card">
                    <label className="lbl">Scale factor <Info text="How much larger the output will be. Higher values take longer." /></label>
                    <div className="row">
                      <div className="num"><input type="number" min="1" max="4" value={scale} disabled={busy}
                        onChange={(e) => setScale(Math.max(1, Math.min(4, +e.target.value || 1)))} /><span>x</span></div>
                      <select value={scale} onChange={(e) => setScale(+e.target.value)} disabled={busy} aria-label="Select scale">
                        {[1, 2, 3, 4].map((v) => <option key={v} value={v}>{v}x</option>)}
                      </select>
                    </div>
                  </div>
                  <div className="card">
                    <label className="lbl">Creativity <Info text="How much new detail the AI adds. Higher values create more intricate results." /></label>
                    <Slider value={creativity} onChange={setCreativity} disabled={busy} suffix="%" />
                  </div>
                  <div className="card">
                    <label className="lbl">Output format</label>
                    <div className="toggle">
                      <span className={outFmt === "jpg" ? "on" : ""}>JPEG</span>
                      <button className={"sw" + (outFmt === "png" ? " right" : "")} disabled={busy}
                        onClick={() => setOutFmt(outFmt === "png" ? "jpg" : "png")} aria-label="Switch output format"><i /></button>
                      <span className={outFmt === "png" ? "on" : ""}>PNG</span>
                    </div>
                  </div>
                  <div className="card">
                    <label className="lbl">Resemblance <Info text="How closely the result matches the original. Higher values keep more of the original." /></label>
                    <Slider value={resemblance} onChange={setResemblance} disabled={busy} />
                  </div>
                </div>
                <div className="card">
                  <div className="lbl between">
                    <span>Prompt <Info text="Optional: tell the AI what to fix or improve." /></span>
                    <button className={"sw" + (promptOn ? " right" : "")} onClick={() => setPromptOn(!promptOn)} disabled={busy} aria-label="Enable prompt"><i /></button>
                  </div>
                  {promptOn ? (
                    <textarea className="text" rows={3} maxLength={500} value={prompt} disabled={busy}
                      onChange={(e) => setPrompt(e.target.value)} placeholder='e.g. "the left side has lost its colour, fix the faces"' />
                  ) : (
                    <p className="note">Enable to add a prompt that will guide the upscaling process</p>
                  )}
                </div>
              </>
            )}

            {dpiCard}

            {readyOut && (
              <p className={"note" + (readyTooBig ? " bad" : "")}>
                Output {readyOut.w.toLocaleString()} × {readyOut.h.toLocaleString()} px
                {readyTooBig ? ` · too large (max ${MAX_PRINT_MP} MP), choose a smaller scale` : ""}
              </p>
            )}
          </>
        )}

        {tool === "blur" && (
          <>
            <div className="card">
              <label className="lbl">AI models <Info text="Pro uses Gemini AI. Legacy is the original Real-ESRGAN anti blur on our own GPU." /></label>
              <Seg items={[["pro", "Pro Mode"], ["legacy", "Legacy Mode"]]} value={blurModel} onChange={setBlurModel} disabled={busy} />
              <p className="note center">{blurModel === "pro"
                ? "Best quality · Gemini AI · about 30–60 s"
                : "The same old anti blur · fast · runs on our GPU"}</p>
            </div>
            {blurModel === "pro" && (
              <Seg items={[["neutral", "Neutral"], ["creative", "Creative+"]]} value={blurStyle} onChange={setBlurStyle} disabled={busy} />
            )}
            {blurModel === "pro" && (
              <p className="note">{blurStyle === "neutral"
                ? "Neutral: only sharpens and cleans what is already in the image."
                : "Creative+: also re-creates crisp fine detail and texture where it was lost."}</p>
            )}
            {dpiCard}
            <p className="note">Same size as your image.</p>
          </>
        )}

        {tool === "scaler" && (
          <>
            <div className="card">
              <label className="lbl">AI mode <Info text="Neutral keeps the image as it is (Real-ESRGAN on our GPU). Creative lets Gemini AI add new fine detail. Detail: Real-ESRGAN first, then Gemini redraws the image tile by tile for rich fine detail, locked to the original colours and shapes (one paid Gemini call per tile, a few minutes)." /></label>
              <Seg items={[["neutral", "Neutral"], ["creative", "Creative"], ["detail", "Detail"]]} value={sMode} onChange={setSMode} disabled={busy} />
              <label className="lbl">Detail enhancement options <Info text="Pure Match keeps the original colours. Prism Shift makes colours richer and more vivid." /></label>
              <Seg items={[["pure", "Pure Match"], ["prism", "Prism Shift"]]} value={sColour} onChange={setSColour} disabled={busy} />
              <label className="lbl">Quality mode <Info text="Enlarge to 1100px: small images are first enlarged so the long side is 1100 px, for a bigger, more detailed result." /></label>
              <Seg items={[["keep", "Keep original"], ["enlarge", "Enlarge to 1100px"]]} value={sQuality} onChange={setSQuality} disabled={busy} />
              <label className="lbl">Output size <Info text="2x and 4x: all detail from the AI. 8x: AI 4x, then smooth enlargement with sharpening." /></label>
              <Seg items={[[2, "2x"], [4, "4x"], [8, "8x"]]} value={sSize} onChange={setSSize} disabled={busy} />
              <label className="lbl">Tile refine <Info text="No AI. After scaling, the image is split into overlapping tiles; each tile is sharpened as much as its own detail allows (busy areas more, flat areas less), then the tiles are blended back with no seams. Colours stay the same." /></label>
              <Seg items={[["off", "Off"], ["soft", "Soft"], ["medium", "Medium"], ["strong", "Strong"]]} value={sRefine} onChange={setSRefine} disabled={busy} />
            </div>
            {dpiCard}
            {scalerOut && (
              <p className={"note" + (scalerOut.tooBig ? " bad" : "")}>
                Output {scalerOut.w.toLocaleString()} × {scalerOut.h.toLocaleString()} px
              </p>
            )}
            {scalerOut?.tooBig && (
              <div className="warn">
                <b>{sSize}x is too large for this image</b>
                <span>{scalerOut.w.toLocaleString()} × {scalerOut.h.toLocaleString()} px is {Math.round((scalerOut.w * scalerOut.h) / 1e6)} MP; the limit is {MAX_PRINT_MP} MP.
                  {srcDims.w * srcDims.h > 8e6 && " This image is already large (maybe upscaled before)."}</span>
                {scalerOut.best
                  ? <button onClick={() => setSSize(scalerOut.best)} disabled={busy}>Use {scalerOut.best}x instead</button>
                  : <span>Even 2x is too large; use the image as it is, or lower its size first.</span>}
              </div>
            )}
          </>
        )}

        <button className="primary run" onClick={run} disabled={runDisabled}>{busy ? "Processing…" : "Submit"}</button>

        {result && (
          <div className="card">
            <div className="meta">
              <span>Result <em>{(result.fullSize || `${result.w}x${result.h}`).replace("x", " × ")}</em> · {result.label}</span>
              {result.fullSize && result.fullSize !== `${result.w}x${result.h}` && <span>Preview shown at {result.w} × {result.h}; download is full size</span>}
            </div>
            <button className="primary" onClick={download}>↓ Download {(result.outputFile || "").split(".").pop().toUpperCase()}</button>
            <button onClick={useResult} disabled={busy} title="Run again on this result (switching tool does this automatically)">Use this result as input</button>
          </div>
        )}
        {file && <button onClick={reset} disabled={busy}>New image</button>}
      </aside>
    </main>
  );
}
