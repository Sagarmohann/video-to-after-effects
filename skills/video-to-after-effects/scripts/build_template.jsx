// Builds one new comp from a blueprint. Adds to the open project, never saves it, and undoes in one step.
(function () {
    var B = /*BLUEPRINT*/null;
    var notes = [];

    // cubic-bezier(x1,y1,x2,y2) between two keys -> After Effects influence (%) and speed (units per second)
    function outEase(e, delta, dt) {
        var x = Math.max(e[0], 0.001);
        return new KeyframeEase(e[1] / x * delta / dt, Math.min(100, Math.max(0.1, x * 100)));
    }
    function inEase(e, delta, dt) {
        var x = Math.max(1 - e[2], 0.001);
        return new KeyframeEase((1 - e[3]) / x * delta / dt, Math.min(100, Math.max(0.1, x * 100)));
    }
    function dims(prop) {
        if (prop.propertyValueType === PropertyValueType.TwoD) { return 2; }
        if (prop.propertyValueType === PropertyValueType.ThreeD) { return 3; }
        return 1;                                  // sliders, and Position, whose speed runs along its path
    }
    function fit(v, prop) {
        if (!(prop.value instanceof Array)) { return v[0]; }
        var out = v.slice(0);
        while (out.length < prop.value.length) { out.push(prop.matchName === "ADBE Scale" ? 100 : 0); }
        return out;
    }
    function applyKeys(prop, keys) {
        var i, k, n, d, dt, a, b, outs, ins, e, sum;
        if (!keys || !keys.length) { return; }
        if (keys.length === 1) { prop.setValue(fit(keys[0].v, prop)); return; }
        for (i = 0; i < keys.length; i++) { prop.setValueAtTime(keys[i].t, fit(keys[i].v, prop)); }
        if (prop.numKeys !== keys.length) { notes.push(prop.name + ": keys on the same time were merged"); return; }
        n = dims(prop);
        outs = []; ins = [];
        for (i = 0; i < keys.length; i++) { outs.push(null); ins.push(null); }
        for (i = 0; i < keys.length - 1; i++) {
            e = keys[i].ease || [0.333, 0.333, 0.667, 0.667];
            a = fit(keys[i].v, prop); b = fit(keys[i + 1].v, prop);
            dt = keys[i + 1].t - keys[i].t;
            outs[i] = []; ins[i + 1] = [];
            for (k = 0; k < n; k++) {
                if (n > 1) { d = b[k] - a[k]; }
                else if (a instanceof Array) {
                    sum = 0;
                    for (d = 0; d < a.length; d++) { sum += (b[d] - a[d]) * (b[d] - a[d]); }
                    d = Math.sqrt(sum);
                } else { d = b - a; }
                outs[i].push(outEase(e, d, dt));
                ins[i + 1].push(inEase(e, d, dt));
            }
        }
        for (i = 0; i < keys.length; i++) {
            prop.setInterpolationTypeAtKey(i + 1, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
            prop.setTemporalEaseAtKey(i + 1, ins[i] || outs[i], outs[i] || ins[i]);
            if (prop.isSpatial) { prop.setSpatialTangentsAtKey(i + 1, fit([0, 0], prop), fit([0, 0], prop)); }
        }
    }
    function shape(comp, L) {
        var layer = comp.layers.addShape(), c, s, f;
        c = layer.property("ADBE Root Vectors Group").addProperty("ADBE Vector Group").property("ADBE Vectors Group");
        s = c.addProperty(L.type === "ellipse" ? "ADBE Vector Shape - Ellipse" : "ADBE Vector Shape - Rect");
        s.property(L.type === "ellipse" ? "ADBE Vector Ellipse Size" : "ADBE Vector Rect Size").setValue([L.w, L.h]);
        if (L.radius && L.type === "box") { s.property("ADBE Vector Rect Roundness").setValue(L.radius); }
        f = c.addProperty("ADBE Vector Graphic - Fill");
        f.property("ADBE Vector Fill Color").setValue([L.color[0], L.color[1], L.color[2], 1]);
        return layer;
    }
    function text(comp, L) {
        var layer = comp.layers.addText(L.text), p = layer.property("ADBE Text Properties").property("ADBE Text Document"), d = p.value, r;
        d.resetCharStyle();
        d.fontSize = L.size;
        d.applyFill = true;
        d.fillColor = L.color;
        d.justification = ParagraphJustification.CENTER_JUSTIFY;
        if (L.tracking) { d.tracking = L.tracking; }
        if (L.font) { d.font = L.font; }
        p.setValue(d);
        if (L.font && p.value.font !== L.font) { notes.push(L.name + ": font " + L.font + " is not installed"); }
        r = layer.sourceRectAtTime(0, false);
        layer.property("ADBE Transform Group").property("ADBE Anchor Point").setValue([r.left + r.width / 2, r.top + r.height / 2, 0]);
        return layer;
    }
    function footage(path) {
        var f = new File(path);
        if (!f.exists) { notes.push("missing file: " + path); return null; }
        return app.project.importFile(new ImportOptions(f));
    }

    app.beginUndoGroup("Build from blueprint");
    try {
        if (!app.project) { app.newProject(); }
        var C = B.comp, i, L, layer, item, tr, m;
        var comp = app.project.items.addComp(C.name, C.width, C.height, 1, C.duration, C.fps);
        if (B.reference) {
            item = footage(B.reference);
            if (item) {
                layer = comp.layers.add(item);
                layer.name = "reference (guide)";
                layer.guideLayer = true;
                layer.audioEnabled = false;
                layer.property("ADBE Transform Group").property("ADBE Opacity").setValue(50);
                layer.locked = true;
            }
        }
        for (i = 0; i < B.cuts.length; i++) {
            m = new MarkerValue("cut " + (i + 1));
            comp.markerProperty.setValueAtTime(B.cuts[i], m);
        }
        for (i = 0; i < B.layers.length; i++) {
            L = B.layers[i];
            layer = null;
            if (L.type === "text") { layer = text(comp, L); }
            else if (L.type === "null") { layer = comp.layers.addNull(C.duration); }
            else if (L.type === "image") {
                item = footage(L.file);
                if (item) { layer = comp.layers.add(item); }
            } else { layer = shape(comp, L); }
            if (!layer) { continue; }
            layer.name = L.name;
            layer.inPoint = L.start;
            layer.outPoint = L.end;                // after inPoint: moving inPoint can drag outPoint along
            tr = layer.property("ADBE Transform Group");
            applyKeys(tr.property("ADBE Position"), L.keys.position);
            applyKeys(tr.property("ADBE Scale"), L.keys.scale);
            applyKeys(tr.property("ADBE Rotate Z"), L.keys.rotation);
            applyKeys(tr.property("ADBE Opacity"), L.keys.opacity);
        }
        comp.openInViewer();
    } finally {
        app.endUndoGroup();
    }
    if (notes.length) { alert("Built, with notes:\n" + notes.join("\n")); }
})();
