const SVG = "http://www.w3.org/2000/svg";
const labels = { wall: "Mur", room: "Pièce", window: "Fenêtre", door: "Porte",
  outside: "Extérieur", railing: "Garde-corps" };

function shape(tag, attrs) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  return node;
}

function polygonPath(points) {
  return "M " + points.map(([x, y]) => x + "," + y).join(" L ") + " Z";
}

export function connectPlanImport({ api, setPlan, getPlan, showWarnings, showError }) {
  const $ = id => document.getElementById(id);
  const input = $("img-file"), image = $("img-preview"), overlay = $("img-overlay");
  const button = $("btn-import"), distance = $("img-dim"), status = $("img-status");
  const reset = $("img-reset"), showDetections = $("img-detections");
  let fileUrl, result, dimensions, points = [], cursor, revision = 0, busy = false;
  const reviewPanel = $("img-review"), target = $("img-target");
  let review, edits = [], drawing = false, firstCorner, manualReview = false, fittedEdits;
  let validatedPlan;
  let history = [];
  const parent = $("img-parent"), exportButton = $("img-export");
  function invalidateExport() { validatedPlan = null; exportButton.hidden = true; }
  document.addEventListener("plan-changed", invalidateExport);
  distance.addEventListener("input", invalidateExport);
  exportButton.addEventListener("click", () => {
    if (!validatedPlan || getPlan() !== validatedPlan) { invalidateExport(); return; }
    const url = URL.createObjectURL(new Blob([JSON.stringify(validatedPlan, null, 2)], {type:"application/json"}));
    const a = document.createElement("a");
    a.href = url; a.download = validatedPlan.plan_id + ".json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  function editRectangle(corners) {
    const [[x,y],[xx,yy]] = corners;
    return [[x,y],[xx,y],[xx,yy],[x,yy]];
  }

  function refreshReview() {
    const accepted = ["automatic", "assisted"].includes(review?.state);
    $("img-open-review").hidden = !result || !accepted || !!edits.length;
    $("img-open-review").textContent = manualReview ? "Fermer les corrections" : "Corriger les détections";
    const showFit = review?.geometry && fittedEdits === JSON.stringify(edits);
    $("img-fit-control").hidden = !showFit;
    if (!showFit) $("img-fit").checked = false;
    reviewPanel.hidden = !result || (review?.state !== "correction_required" && !manualReview && !edits.length && !history.length);
    const previous = target.value;
    target.replaceChildren();
    if (reviewPanel.hidden) return;
    const flagged = new Set(review?.targets ?? []);
    for (const i of new Set([...flagged, ...result.detections.keys()])) {
      const d = result.detections[i];
      if (["room", "wall", "door", "window"].includes(d.kind) && !edits.some(e => e.target === i && e.action === "remove")) {
        const prefix = flagged.has(i) ? "À vérifier · " : "";
        target.add(new Option(`${prefix}${labels[d.kind]} ${i+1} · ${d.label}`, String(i)));
      }
    }
    edits.forEach((e,i) => {
      if (e.action === "add") target.add(new Option("Ajout · " + labels[e.kind] + " " + (i+1), "added-" + i));
    });
    for (const kind of ["wall","room","door","window"]) target.add(new Option("Ajouter · " + labels[kind], kind));
    if ([...target.options].some(o => o.value === previous)) target.value = previous;
    const added = target.value.startsWith("added-");
    const kind = added ? edits[Number(target.value.slice(6))].kind : result.detections[target.value]?.kind ?? target.value;
    const wallIndex = parent.value;
    parent.replaceChildren(new Option("Tracer librement", ""));
    if (!edits.some(e => e.kind === "wall") || showFit)
      review?.geometry?.walls.forEach((_, i) => parent.add(new Option("Mur " + (i+1), String(i))));
    $("img-parent-control").hidden = !["window", "door"].includes(kind) || parent.length < 2;
    if (!$("img-parent-control").hidden && [...parent.options].some(o => o.value === wallIndex)) parent.value = wallIndex;
    const full = edits.length >= 32 && !added && !edits.some(e => String(e.target) === target.value);
    $("img-remove").disabled = full || (!added && !/^\d+$/.test(target.value));
    $("img-draw").disabled = full;
    $("img-undo").disabled = !history.length;
    $("img-draw").textContent = drawing ? "Annuler le tracé" : "Tracer le rectangle";
    $("img-edits").textContent = drawing ? (parent.value ? "Marquez les deux extrémités de la baie sur le mur surligné." : "Marquez deux coins opposés de la zone visible sur le plan.")
      : edits.length ? edits.map(e => {
          const op = {add:"Ajout", replace:"Tracé", remove:"Retrait"}[e.action];
          return `${op} · ${labels[e.kind]} ${e.target === undefined ? "" : e.target+1}`;
        }).join(" / ") + ` (${edits.length}/32). Relancez l’import pour valider.`
        : "Sélectionnez un élément pour le repérer sur le plan. Pour une baie, tracez son emprise dans le mur.";
    if (!drawing && fittedEdits === JSON.stringify(edits) && review?.opening_hints?.[target.value])
      $("img-edits").textContent += " " + review.opening_hints[target.value];
  }
  function stopDrawing() { drawing = false; firstCorner = undefined; }
  function record(action, corners) {
    history.push(edits);
    if (history.length > 64) history.shift();
    edits = [...edits];
    const id = target.value;
    if (id.startsWith("added-")) {
      const i = Number(id.slice(6));
      if (action === "remove") edits.splice(i,1);
      else edits[i] = {...edits[i], corners};
    } else if (/^\d+$/.test(id)) {
      const index = Number(id);
      edits = edits.filter(e => e.target !== index);
      edits.push({action, target:index, kind:result.detections[index].kind, corners});
    } else edits.push({action:"add", kind:id, corners});
    invalidateExport(); stopDrawing(); refreshReview(); redraw();
  }
  $("img-open-review").addEventListener("click", () => {
    if (busy) return;
    manualReview = !manualReview;
    stopDrawing(); refreshReview(); redraw();
  });
  $("img-fit").addEventListener("change", redraw);
  target.addEventListener("change", () => { parent.value = ""; stopDrawing(); refreshReview(); redraw(); });
  parent.addEventListener("change", () => { stopDrawing(); refreshReview(); redraw(); });
  $("img-draw").addEventListener("click", () => {
    firstCorner = undefined;
    drawing = !drawing;
    invalidateExport(); showDetections.checked = true;
    refreshReview(); redraw();
    if (drawing) overlay.focus({preventScroll: true});
  });
  $("img-remove").addEventListener("click", () => {
    record("remove");
  });
  $("img-undo").addEventListener("click", () => {
    edits = history.pop(); stopDrawing(); refreshReview(); redraw();
    invalidateExport();
  });

  function redraw() {
    overlay.replaceChildren();
    if (!dimensions) return;
    const [width, height] = dimensions;
    overlay.setAttribute("viewBox", `0 0 ${width} ${height}`);
    if (result && showDetections.checked) {
      const displayed = result.detections.map((d, i) => {
        const edit = edits.find(e => e.target === i);
        if (edit?.action === "remove") return null;
        return { ...d, ...(edit ? {points: editRectangle(edit.corners), holes: []} : {}), index: i, edited: !!edit };
      });
      edits.forEach((edit,i) => {
        if (edit.action === "add") displayed.push({kind: edit.kind, points: editRectangle(edit.corners), holes: [], edited: true, index:"added-"+i});
      });
      for (const candidate of displayed.filter(Boolean)) {
        const path = shape("path", { d: [candidate.points, ...candidate.holes].map(polygonPath).join(" "),
          class: `detection detection-${candidate.kind}`, "fill-rule": "evenodd", "vector-effect": "non-scaling-stroke" });
        if (!reviewPanel.hidden && (candidate.edited || String(candidate.index) === target.value)) {
          path.style.stroke = String(candidate.index) === target.value ? "#c00087" : "#008348";
          path.style.strokeWidth = "3";
        }
        const title = shape("title", {});
        title.textContent = candidate.edited ? labels[candidate.kind] + " · correction manuelle"
          : `${labels[candidate.kind]} · ${candidate.label} · ${Math.round(candidate.score * 100)} %`;
        path.append(title);
        overlay.append(path);
      }
      for (const detection of result.junctions) {
        overlay.append(shape("circle", { cx: detection.point[0], cy: detection.point[1],
          r: Math.max(width, height) / 500, class: "detection-junction" }));
      }
    }
    if ($("img-fit").checked && review?.geometry) {
      for (const [x,y,xx,yy] of review.geometry.rooms)
        overlay.append(shape("rect", {x,y,width:xx-x,height:yy-y,fill:"none",stroke:"#00744e",
          "stroke-dasharray":"4 2","vector-effect":"non-scaling-stroke"}));
      function line([[x1,y1],[x2,y2]], stroke, width) {
        overlay.append(shape("line", {x1,y1,x2,y2,stroke,"stroke-width":width,"vector-effect":"non-scaling-stroke"}));
      }
      for (const wall of review.geometry.walls) line(wall, "#223879", 2);
      for (const bay of review.geometry.openings) line(bay.points, bay.kind === "door" ? "#d56912" : "#0099cf", 4);
    }
    const radius = Math.max(width, height) / 105;
    if (!reviewPanel.hidden && parent.value) {
      const [[x1,y1],[x2,y2]] = review.geometry.walls[Number(parent.value)];
      overlay.append(shape("line", {x1,y1,x2,y2,stroke:"#c00087","stroke-width":2,"vector-effect":"non-scaling-stroke"}));
    }
    if (firstCorner) overlay.append(shape("circle", {cx:firstCorner[0], cy:firstCorner[1], r:radius, fill:"#c00087"}));
    if (points.length === 2) {
      const [[x1, y1], [x2, y2]] = points;
      overlay.append(shape("line", { x1, y1, x2, y2, class: "scale-reference", "vector-effect": "non-scaling-stroke" }));
    }
    for (const [cx, cy] of points) {
      overlay.append(shape("circle", { cx, cy, r: radius, class: "scale-marker", "vector-effect": "non-scaling-stroke" }));
    }
    if (cursor && overlay === document.activeElement)
      overlay.append(shape("circle", { cx: cursor[0], cy: cursor[1], r: radius / 2, class: "scale-marker" }));
  }

  function selectPoint(point) {
    if (drawing) {
      if (!firstCorner) { firstCorner = point; redraw(); return; }
      let corners = [firstCorner,point];
      if (parent.value) {
        const i = Number(parent.value), [a,b] = review.geometry.walls[i];
        const along = a[0] === b[0] ? 1 : 0, across = 1-along;
        const half = review.geometry.wall_widths[i]/2;
        if (corners.some(p => Math.abs(p[across]-a[across]) > 2*half ||
            p[along] < Math.min(a[along],b[along]) || p[along] > Math.max(a[along],b[along]))) {
          firstCorner = undefined; redraw();
          $("img-edits").textContent = "Les deux extrémités doivent se trouver sur le mur choisi. Recommencez le tracé.";
          return;
        }
        corners = corners.map((p,j) => { const q = [...p]; q[across] = a[across]+(j ? half : -half); return q; });
      }
      if (corners[0].some((v,i) => v === corners[1][i])) return;
      record("replace", corners);
      return;
    }
    if (points.length === 2) points = [];
    invalidateExport();
    points.push(point);
    status.textContent = points.length === 1 ? "Choisissez le deuxième point."
      : "Indiquez la longueur réelle du segment, puis importez.";
    reset.disabled = false;
    redraw();
  }

  function diagnostics(items) {
    $("img-diagnostics").replaceChildren(...items.map(item => {
      const li = document.createElement("li");
      li.textContent = item.message;
      return li;
    }));
    $("img-diagnostics").hidden = !items.length;
  }

  input.addEventListener("change", () => {
    revision++;
    invalidateExport();
    result = null;
    review = null;
    manualReview = false;
    edits = [];
    history = [];
    stopDrawing(); refreshReview();
    dimensions = null;
    cursor = null;
    points = [];
    reset.disabled = true;
    distance.value = "";
    diagnostics([]);
    if (fileUrl) URL.revokeObjectURL(fileUrl);
    $("img-stage").hidden = true;
    fileUrl = input.files[0] ? URL.createObjectURL(input.files[0]) : undefined;
    if (fileUrl) image.src = fileUrl;
    status.textContent = fileUrl ? "Chargez l'aperçu ou lancez une analyse en pixels." : "";
    redraw();
  });
  image.addEventListener("load", () => {
    if (!fileUrl || image.src !== fileUrl) return;
    dimensions = [image.naturalWidth, image.naturalHeight];
    status.textContent = "Sélectionnez deux points de référence, ou analysez en pixels.";
    $("img-stage").hidden = false;
    redraw();
  });
  overlay.addEventListener("click", event => {
    if (!dimensions || busy) return;
    const transform = overlay.getScreenCTM();
    if (!transform) return;
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(transform.inverse());
    if (p.x >= 0 && p.y >= 0 && p.x <= dimensions[0] && p.y <= dimensions[1]) selectPoint([p.x, p.y]);
  });
  overlay.addEventListener("keydown", event => {
    if (!dimensions || busy) return;
    const directions = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (!directions[event.key] && event.key !== "Enter") return;
    event.preventDefault();
    cursor ??= dimensions.map(length => length / 2);
    if (event.key === "Enter") selectPoint([...cursor]);
    else {
      const step = event.shiftKey ? 20 : 2;
      cursor = cursor.map((c, i) => Math.min(dimensions[i], Math.max(0, c + directions[event.key][i] * step)));
      redraw();
    }
  });
  overlay.addEventListener("blur", redraw);
  reset.addEventListener("click", () => {
    invalidateExport();
    points = [];
    cursor = null;
    reset.disabled = true;
    status.textContent = "Sélectionnez deux nouveaux points de référence.";
    redraw();
  });
  showDetections.addEventListener("change", redraw);
  window.addEventListener("pagehide", event => {
    if (!event.persisted && fileUrl) URL.revokeObjectURL(fileUrl);
  });

  button.addEventListener("click", () => submit(false));
  $("img-check").addEventListener("click", () => submit(true));
  async function submit(previewOnly) {
    if (busy) return;
    showError("");
    const file = input.files[0];
    if (!file) return showError("Choisissez d'abord une image de plan.");
    if (drawing) { status.textContent = "Terminez ou annulez le tracé en cours."; return; }
    if (!previewOnly && (points.length && points.length !== 2 || points.length === 2 && !(distance.valueAsNumber > 0))) {
      status.textContent = "Indiquez les deux points et une distance positive en mètres.";
      return;
    }
    const form = new FormData();
    form.append("image", file);
    if (edits.length) form.append("corrections", JSON.stringify({evidence_key:review.evidence_key, edits}));
    if (!previewOnly && distance.value) form.append("known_dimension_m", distance.value);
    if (!previewOnly && points.length === 2) {
      for (const [index, key] of ["x1", "y1", "x2", "y2"].entries())
        form.append(key, points.flat()[index]);
    }
    const request = revision;
    invalidateExport();
    const previous = getPlan();
    busy = button.disabled = reset.disabled = true;
    reviewPanel.disabled = true;
    distance.disabled = true;
    status.textContent = "Analyse du plan en cours…";
    diagnostics([]);
    try {
      const response = await api("/api/plan/import", { method: "POST", body: form });
      if (request !== revision) return;
      result = response.analysis;
      review = response.review;
      fittedEdits = JSON.stringify(edits);
      refreshReview();
      if (previewOnly && review?.geometry) $("img-fit").checked = true;
      if (result) {
        const original = [result.transform.width, result.transform.height];
        if (dimensions && dimensions.some((value, i) => value !== original[i])) {
          points = [];
          status.textContent = "Le repère de l'aperçu diffère de celui du serveur. Vérifiez l'image orientée.";
          result = null;
          return;
        }
        diagnostics(result.diagnostics);
        redraw();
      }
      if (response.plan && previous === getPlan()) {
        setPlan(response.plan);
        validatedPlan = getPlan(); exportButton.hidden = false;
        showWarnings(response.warnings);
        status.textContent = (review?.state === "assisted" ? "Plan métrique corrigé et validé." : "Plan métrique reconstruit automatiquement.")
          + " Comparez les pièces et les ouvertures à l’image avant d’utiliser le JSON.";
      } else if (response.plan) {
        status.textContent = "Analyse terminée. Relancez l'import pour afficher ce plan.";
      } else {
        status.textContent = response.status === "invalid_calibration" ? "Corrigez la référence de calibration."
          : review?.state === "unsupported" ? "Les indices sont insuffisants pour cet import. Vérifiez la lisibilité et isolez un seul niveau."
          : review?.state === "correction_required" ? "Vérifiez les détections signalées sur l’image, puis relancez l’import."
          : previewOnly ? "Ajustement vérifié en pixels. Contrôlez la superposition puis confirmez l’import avec une cote."
          : response.status === "calibration_required"
          ? "Analyse en pixels prête. Sélectionnez deux points et indiquez leur distance."
          : "Géométrie incomplète ou non prise en charge. Consultez les détails.";
      }
    } catch (error) {
      if (request === revision) {
        status.textContent = "L'import de l'image a échoué.";
        showError(error.message);
      }
    } finally {
      busy = button.disabled = false;
      reviewPanel.disabled = false;
      distance.disabled = false;
      reset.disabled = !points.length;
    }
  }
}
