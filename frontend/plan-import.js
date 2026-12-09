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
    reviewPanel.hidden = !result || (review?.state !== "correction_required" && !manualReview && !edits.length);
    const previous = target.value;
    target.replaceChildren();
    if (reviewPanel.hidden) return;
    const flagged = new Set(review?.targets ?? []);
    for (const i of new Set([...flagged, ...result.detections.keys()])) {
      const d = result.detections[i];
      if (["room", "wall", "door", "window"].includes(d.kind) && !edits.some(e => e.target === i)) {
        const prefix = flagged.has(i) ? "À vérifier · " : "";
        target.add(new Option(`${prefix}${labels[d.kind]} ${i+1} · ${d.label}`, String(i)));
      }
    }
    for (const kind of ["wall","room","door","window"]) target.add(new Option("Ajouter · " + labels[kind], kind));
    if ([...target.options].some(o => o.value === previous)) target.value = previous;
    $("img-remove").disabled = edits.length >= 4 || !/^\d+$/.test(target.value);
    $("img-draw").disabled = edits.length >= 4;
    $("img-undo").disabled = !edits.length;
    $("img-draw").textContent = drawing ? "Annuler le tracé" : "Tracer le rectangle";
    $("img-edits").textContent = drawing ? "Marquez deux coins opposés de la zone visible sur le plan."
      : edits.length ? edits.map(e => {
          const op = {add:"Ajout", replace:"Tracé", remove:"Retrait"}[e.action];
          return `${op} · ${labels[e.kind]} ${e.target === undefined ? "" : e.target+1}`;
        }).join(" / ") + ` (${edits.length}/4). Relancez l’import pour valider.`
        : "Sélectionnez un élément pour le repérer sur le plan. Pour une baie, tracez son emprise dans le mur.";
  }
  function stopDrawing() { drawing = false; firstCorner = undefined; }
  $("img-open-review").addEventListener("click", () => {
    if (busy) return;
    manualReview = !manualReview;
    stopDrawing(); refreshReview(); redraw();
  });
  $("img-fit").addEventListener("change", redraw);
  target.addEventListener("change", () => { stopDrawing(); refreshReview(); redraw(); });
  $("img-draw").addEventListener("click", () => {
    firstCorner = undefined;
    drawing = !drawing;
    refreshReview(); redraw();
    if (drawing) overlay.focus({preventScroll: true});
  });
  $("img-remove").addEventListener("click", () => {
    const index = Number(target.value);
    edits.push({action: "remove", target: index, kind: result.detections[index].kind});
    stopDrawing(); refreshReview(); redraw();
  });
  $("img-undo").addEventListener("click", () => {
    edits.pop(); stopDrawing(); refreshReview(); redraw();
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
      for (const edit of edits.filter(e => e.action === "add"))
        displayed.push({kind: edit.kind, points: editRectangle(edit.corners), holes: [], edited: true});
      for (const candidate of displayed.filter(Boolean)) {
        const path = shape("path", { d: [candidate.points, ...candidate.holes].map(polygonPath).join(" "),
          class: `detection detection-${candidate.kind}`, "fill-rule": "evenodd", "vector-effect": "non-scaling-stroke" });
        if (!reviewPanel.hidden && (candidate.edited || String(candidate.index) === target.value)) {
          path.style.stroke = candidate.edited ? "#008348" : "#c00087";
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
      if (firstCorner[0] === point[0] || firstCorner[1] === point[1]) return;
      const corners = [firstCorner,point];
      const id = target.value;
      edits.push(/^\d+$/.test(id)
        ? {action:"replace", target:Number(id), kind:result.detections[Number(id)].kind, corners}
        : {action:"add", kind:id, corners});
      stopDrawing(); refreshReview(); redraw();
      return;
    }
    if (points.length === 2) points = [];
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
    result = null;
    review = null;
    manualReview = false;
    edits = [];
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

  button.addEventListener("click", async () => {
    if (busy) return;
    showError("");
    const file = input.files[0];
    if (!file) return showError("Choisissez d'abord une image de plan.");
    if (drawing) { status.textContent = "Terminez ou annulez le tracé en cours."; return; }
    if (points.length && points.length !== 2 || points.length === 2 && !(distance.valueAsNumber > 0)) {
      status.textContent = "Indiquez les deux points et une distance positive en mètres.";
      return;
    }
    const form = new FormData();
    form.append("image", file);
    if (edits.length) form.append("corrections", JSON.stringify({evidence_key:review.evidence_key, edits}));
    if (distance.value) form.append("known_dimension_m", distance.value);
    if (points.length === 2) {
      for (const [index, key] of ["x1", "y1", "x2", "y2"].entries())
        form.append(key, points.flat()[index]);
    }
    const request = revision;
    const previous = getPlan();
    busy = button.disabled = reset.disabled = true;
    reviewPanel.disabled = true;
    status.textContent = "Analyse du plan en cours…";
    diagnostics([]);
    try {
      const response = await api("/api/plan/import", { method: "POST", body: form });
      if (request !== revision) return;
      result = response.analysis;
      review = response.review;
      fittedEdits = JSON.stringify(edits);
      refreshReview();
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
        showWarnings(response.warnings);
        status.textContent = (review?.state === "assisted" ? "Plan métrique corrigé et validé." : "Plan métrique reconstruit automatiquement.")
          + " Consultez les vues 2D et 3D.";
      } else if (response.plan) {
        status.textContent = "Analyse terminée. Relancez l'import pour afficher ce plan.";
      } else {
        status.textContent = response.status === "invalid_calibration" ? "Corrigez la référence de calibration."
          : review?.state === "unsupported" ? "Les indices sont insuffisants pour cet import. Vérifiez la lisibilité et isolez un seul niveau."
          : review?.state === "correction_required" ? "Vérifiez les détections signalées sur l’image, puis relancez l’import."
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
      reset.disabled = !points.length;
    }
  });
}
