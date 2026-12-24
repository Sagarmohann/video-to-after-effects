// A small stand-in for After Effects' object model, strict about the mistakes that break real scripts.
// It checks logic and maths. It does not replace a run in After Effects.
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const PVT = { OneD: 1, TwoD: 2, TwoD_SPATIAL: 3, ThreeD: 4, ThreeD_SPATIAL: 5, COLOR: 6, TEXT: 7, MARKER: 8 };
const SPEC = {
  "ADBE Position": [PVT.ThreeD_SPATIAL, [0, 0, 0]], "ADBE Anchor Point": [PVT.ThreeD_SPATIAL, [0, 0, 0]],
  "ADBE Scale": [PVT.ThreeD, [100, 100, 100]], "ADBE Rotate Z": [PVT.OneD, 0], "ADBE Opacity": [PVT.OneD, 100],
  "ADBE Vector Rect Size": [PVT.TwoD, [100, 100]], "ADBE Vector Ellipse Size": [PVT.TwoD, [100, 100]],
  "ADBE Vector Rect Roundness": [PVT.OneD, 0], "ADBE Vector Fill Color": [PVT.COLOR, [1, 0, 0, 1]],
  "ADBE Vector Fill Opacity": [PVT.OneD, 100], "ADBE Vector Stroke Color": [PVT.COLOR, [1, 1, 1, 1]],
  "ADBE Vector Stroke Width": [PVT.OneD, 2], "ADBE Vector Stroke Opacity": [PVT.OneD, 100], "ADBE Time Remapping": [PVT.OneD, 0],
};
class Ease { constructor(s, i) { assert(isFinite(s)); assert(i >= 0.1 && i <= 100, "influence " + i); this.speed = s; this.influence = i; } }
class Prop {
  constructor(m, vm_) { this.matchName = this.name = m; const s = SPEC[m]; this.kids = {}; this.keys = [];
    if (s) { this.propertyValueType = s[0]; this._v = vm_.arr(s[1]); this.vm = vm_; } else this.vm = vm_; }
  get isSpatial() { return this.propertyValueType === PVT.ThreeD_SPATIAL; }
  get value() { return this._v; }
  get numKeys() { return this.keys.length; }
  property(m) { assert(SPEC[m] || this.kids[m] || /Group|Properties/.test(m), "no property " + m); return this.kids[m] = this.kids[m] || new Prop(m, this.vm); }
  addProperty(m) { const p = new Prop(m, this.vm); (this.list = this.list || []).push(p); this.kids[m] = p; return p; }
  check(v) { if (Array.isArray(this._v)) { assert(v && v.length === this._v.length, this.name + " wants " + this._v.length + " values"); v.forEach(x => assert(isFinite(x))); }
    else if (this.propertyValueType === PVT.OneD) assert(typeof v === "number" && isFinite(v), this.name + " wants a number"); }
  setValue(v) { assert(!this.keys.length, "setValue on a keyed property"); this.check(v); this._v = v; }
  setValueAtTime(t, v) { this.check(v); const k = this.keys.find(k => Math.abs(k.t - t) < 1e-6);
    if (k) k.v = v; else { this.keys.push({ t, v }); this.keys.sort((a, b) => a.t - b.t); } }
  setValuesAtTimes(ts, vs) { assert(ts.length === vs.length); for (let i = 0; i < ts.length; i++) this.setValueAtTime(ts[i], vs[i]); }
  setInterpolationTypeAtKey(i, a, b) { this.keys[i - 1].type = b === undefined ? a : b; }
  setSpatialTangentsAtKey(i, a, b) { assert(this.isSpatial); assert(this.keys[i - 1]); }
  setTemporalEaseAtKey(i, a, b) { const n = { [PVT.TwoD]: 2, [PVT.ThreeD]: 3 }[this.propertyValueType] || 1;
    assert(a.length === n && b.length === n, this.name + " wants " + n + " eases"); Object.assign(this.keys[i - 1], { in: a, out: b }); }
  at(t) { const K = this.keys; if (!K.length) return this._v; if (t <= K[0].t) return K[0].v; if (t >= K[K.length - 1].t) return K[K.length - 1].v;
    const i = K.findIndex(k => k.t > t) - 1, a = K[i], b = K[i + 1]; if (a.type === "HOLD") return a.v;
    const A = [].concat(a.v), B = [].concat(b.v), dt = b.t - a.t; const len = Math.hypot(...A.map((x, j) => B[j] - x));
    const prog = (d, o, n) => { if (!o || !d) return (t - a.t) / dt; const x1 = o.influence / 100, x2 = 1 - n.influence / 100,
      y1 = o.speed * x1 * dt / d, y2 = 1 - n.speed * (1 - x2) * dt / d; let lo = 0, hi = 1, f = (s, p, q) => 3 * (1 - s) ** 2 * s * p + 3 * (1 - s) * s * s * q + s ** 3;
      for (let j = 0; j < 50; j++) { const m = (lo + hi) / 2; f(m, x1, x2) < (t - a.t) / dt ? lo = m : hi = m; } return f(lo, y1, y2); };
    const eased = a.out && b.in; const r = A.map((x, j) => x + (B[j] - x) * (this.isSpatial || A.length === 1 ? prog(this.isSpatial ? len : B[j] - x, eased && a.out[0], eased && b.in[0]) : prog(B[j] - x, eased && a.out[j], eased && b.in[j])));
    return Array.isArray(a.v) ? r : r[0]; }
}
function runScript(file) {
  const out = { comps: [], alerts: [], undo: 0 };
  const ctx = vm.createContext({});
  const env = { arr: v => Array.isArray(v) ? vm.runInContext(JSON.stringify(v), ctx) : v };
  const layer = (comp, kind, extra) => { const l = Object.assign({ kind, name: kind, _in: 0, _out: comp.duration, startTime: 0, root: new Prop("Root Group", env),
      property(m) { return this.root.property(m); }, sourceRectAtTime() { return { left: -50, top: -20, width: 100, height: 25 }; },
      get inPoint() { return this._in; }, set inPoint(v) { this._out += v - this._in; this._in = v; }, get outPoint() { return this._out; },
      set outPoint(v) { assert(v > this._in, this.name + ": out before in"); this._out = Math.min(v, comp.duration); },
      moveToEnd() { comp.list.push(comp.list.splice(comp.list.indexOf(this), 1)[0]); } }, {});
    Object.defineProperties(l, Object.getOwnPropertyDescriptors(extra || {})); comp.list.unshift(l); return l; };
  const project = { items: { addComp(name, w, h, pa, d, f) { [w, h, d, f].forEach(x => assert(x > 0)); const c = { isComp: true, name, width: w, height: h, duration: d, frameRate: f, list: [], openInViewer() {}, markerProperty: new Prop("marker", env) };
      c.markerProperty.check = () => {}; 
      c.layers = { addShape: () => layer(c, "shape"), addNull: () => layer(c, "null"), add: item => layer(c, item.isComp ? "comp" : "footage", { source: item }),
        addText: s => { const l = layer(c, "text"), td = new Prop("ADBE Text Document", env); td.check = () => {}; td._v = { text: s, font: "Default", resetCharStyle() {} }; l.root.property("ADBE Text Properties").kids["ADBE Text Document"] = td; return l; } };
      out.comps.push(c); return c; }, addFolder: name => ({ name }) },
    importFile(o) { return { file: o.file.fsName, name: o.file.fsName, hasVideo: true, hasAudio: true, width: 100, height: 100, duration: 5 }; } };
  Object.assign(ctx, { app: { project, version: "24.0", beginUndoGroup() { out.undo++; }, endUndoGroup() { out.undo--; } }, PropertyValueType: PVT, KeyframeEase: Ease,
    KeyframeInterpolationType: { LINEAR: "LINEAR", BEZIER: "BEZIER", HOLD: "HOLD" }, ParagraphJustification: { CENTER_JUSTIFY: 2, LEFT_JUSTIFY: 1 },
    MarkerValue: function (c) { this.comment = c; }, ImportOptions: function (f) { this.file = f; }, alert: m => out.alerts.push(m),
    File: function (p) { this.fsName = p; this.exists = fs.existsSync(p); this.parent = { fsName: require("path").dirname(p) }; }, $: { writeln() {}, fileName: file } });
  ctx.File.prototype = {};
  const src = fs.readFileSync(file, "utf8");
  const code = src.replace(/"(?:[^"\\]|\\.)*"/g, '""').replace(/\/\/.*$/gm, "").replace(/\/\*[\s\S]*?\*\//g, "");
  assert(!/=>|`|\b(let|const|class)\b/.test(code), "ExtendScript is ES3: modern syntax found");
  assert(/^[\x00-\x7f]*$/.test(src), "script must be ASCII");
  vm.runInContext(src, ctx, { filename: file });
  assert.equal(out.undo, 0, "undo group left open");
  return out;
}
module.exports = { runScript };
