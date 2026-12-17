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

export function connectPlanImport({ api, setPlan, getPlan, showWarnings, showError, compliance }) {
  const $ = id => document.getElementById(id);
  const input = $("img-file"), image = $("img-preview"), overlay = $("img-overlay");
  const mode = $("img-mode");
  mode.dataset.active = mode.value;
  const button = $("btn-import"), distance = $("img-dim"), status = $("img-status");
  const reset = $("img-reset"), showDetections = $("img-detections");
  let fileUrl, result, dimensions, points = [], cursor, revision = 0, busy = false;
  const reviewPanel = $("img-review"), target = $("img-target");
  let review, edits = [], drawing = false, firstCorner, manualReview = false, fittedEdits;
  let fittedWalls, wallCheck;
  let validatedPlan;
  let importWarnings = [];
  let history = [];
  const parent = $("img-parent"), exportButton = $("img-export");
  function invalidateExport() {
    validatedPlan = null;
    exportButton.hidden = true;
    $("img-spaces").hidden = true;
  }
  function changeCalibration() {
    if (validatedPlan && validatedPlan === getPlan()) pendingImport(true);
    invalidateExport();
  }
  function publish(plan, warnings, presentation) {
    setPlan(plan, presentation);
    validatedPlan = getPlan();
    importWarnings = warnings;
    exportButton.hidden = false;
    showWarnings(warnings);
    const spaces = plan.import_metadata?.spaces ?? [];
    $("img-spaces").hidden = !spaces.length;
    $("img-space-names").replaceChildren(...spaces.map((space, i) => {
      const label = document.createElement("label");
      const field = document.createElement("input");
      field.type = "text";
      field.maxLength = 120;
      field.value = space.name ?? "";
      label.append(`Espace ${i + 1}`, field);
      return label;
    }));
  }
  $("img-space-form").addEventListener("submit", async event => {
    event.preventDefault();
    const source = validatedPlan;
    const spaces = source?.import_metadata?.spaces;
    if (!spaces?.length || source !== getPlan()) return;
    const form = event.currentTarget;
    const names = [...form.querySelectorAll("input")];
    const updated = { ...source, import_metadata: { ...source.import_metadata,
      spaces: spaces.map((space, i) => ({ ...space, name: names[i].value.trim() })) } };
    const save = form.querySelector("button");
    save.disabled = true;
    try {
      const result = await api("/api/plan/validate?completed=true&normalized=true", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(updated)
      });
      if (validatedPlan !== source || getPlan() !== source) return;
      publish(result.plan, [...importWarnings.filter(w => !w.startsWith("Accès depuis l'extérieur")),
        ...result.warnings], {retainCompliance:true});
      status.textContent = "Noms enregistrés dans le plan et le JSON.";
    } catch (error) {
      showError(error.message);
    } finally {
      save.disabled = false;
    }
  });
  function pendingImport(pending) {
    const active = pending && !!getPlan();
    $("img-pending").hidden = !active;
    $("view3d").hidden = active;
    $("plan-view").closest(".panel").hidden = active;
    $("plan-json").hidden = active;
    $("btn-validate").disabled = active;
    compliance.setPending(active);
  }
  $("img-previous").addEventListener("click", () => pendingImport(false));
  document.addEventListener("plan-changed", () => { invalidateExport(); pendingImport(false); });
  distance.addEventListener("input", changeCalibration);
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

  function visibleCandidates() {
    const candidates = new Map();
    result.detections.forEach((d, i) => {
      const edit = edits.find(e => e.target === i);
      if (edit?.action !== "remove") candidates.set(String(i), {
        ...d,
        ...(edit?.corners ? {points: editRectangle(edit.corners), holes: []} : {}),
        edited: !!edit,
        proposed: !edit && Object.hasOwn(result.opening_proposals ?? {}, i)
      });
    });
    edits.forEach((edit, i) => {
      if (edit.action === "add") candidates.set("added-" + i,
        {kind: edit.kind, points: editRectangle(edit.corners), holes: [], edited: true});
    });
    return candidates;
  }

  function refreshReview() {
    const help = $("img-tool-help");
    help.hidden = !drawing;
    const accepted = ["automatic", "assisted"].includes(review?.state);
    $("img-open-review").hidden = !result || !accepted || !!edits.length;
    const hasProposals = !!Object.keys(result?.opening_proposals ?? {}).length;
    $("img-open-review").textContent = manualReview ? "Fermer les corrections"
      : hasProposals ? "Vérifier les baies proposées" : "Corriger les détections";
    const showFit = review?.geometry && fittedEdits === JSON.stringify(edits);
    $("img-fit-control").hidden = !showFit;
    if (!showFit) $("img-fit").checked = false;
    const stale = fittedEdits !== undefined && fittedEdits !== JSON.stringify(edits);
    reviewPanel.hidden = !result || (review?.state !== "correction_required" && !manualReview && !stale && !edits.length && !history.length);
    const previous = target.value;
    target.replaceChildren();
    if (reviewPanel.hidden) return;
    const candidates = visibleCandidates();
    const flagged = new Set(showFit ? review.targets?.map(String) : []);
    for (const id of new Set([...flagged, ...candidates.keys()])) {
      const d = candidates.get(id);
      if (!d || !["room", "wall", "door", "window"].includes(d.kind)) continue;
      const prefix = d.proposed ? "Proposition · " : flagged.has(id) ? "À vérifier · " : "";
      const name = id.startsWith("added-") ? "Ajout · " + labels[d.kind] + " " + (Number(id.slice(6))+1)
        : labels[d.kind] + " " + (Number(id)+1) + " · " + d.label;
      target.add(new Option(prefix + name, id));
    }
    for (const kind of ["wall","room","door","window"]) target.add(new Option("Ajouter · " + labels[kind], kind));
    if ([...target.options].some(o => o.value === previous)) target.value = previous;
    const selected = candidates.get(target.value);
    const kind = selected?.kind ?? target.value;
    const fragments = showFit && review.room_fragments?.[target.value];
    $("img-fragments-control").hidden = !fragments?.length;
    $("img-fragments-label").textContent = fragments?.length
      ? "Conserver les " + fragments.length + " pièces proposées en retraçant le reste" : "";
    if (!fragments?.length || target.value !== previous) $("img-fragments").checked = false;
    const wallIndex = parent.value;
    parent.replaceChildren(new Option("Tracer librement", ""));
    if (fittedWalls === JSON.stringify(edits.filter(e => e.kind === "wall")))
      review?.geometry?.walls.forEach((_, i) => parent.add(new Option("Mur " + (i+1), String(i))));
    $("img-parent-control").hidden = !["window", "door"].includes(kind) || parent.length < 2;
    if (!$("img-parent-control").hidden && [...parent.options].some(o => o.value === wallIndex)) parent.value = wallIndex;
    const limit = review.max_edits;
    const cost = selected?.edited ? 0 : 1;
    const full = edits.length + cost > limit;
    const retain = $("img-fragments").checked ? fragments.length : 0;
    $("img-remove").disabled = full || !selected;
    $("img-confirm-opening").hidden = !selected?.proposed || !showFit
      || review.accepted_proposals?.includes(Number(target.value));
    $("img-confirm-opening").disabled = full || drawing;
    const split = showFit && review.room_splits?.[target.value];
    $("img-confirm-split").hidden = !split;
    if (split) {
      $("img-confirm-split").textContent = "Confirmer la division en " + split.length + " pièces";
      $("img-confirm-split").disabled = !!drawing || edits.length + cost + split.length - 1 > limit;
    }
    $("img-draw").disabled = edits.length + cost + retain > limit && !drawing;
    $("img-extend").hidden = !selected || kind !== "wall";
    $("img-extend").disabled = full;
    for (const id of ["img-split-x", "img-split-y"]) {
      $(id).hidden = !selected || kind !== "room";
      $(id).disabled = edits.length + cost + 1 > limit;
    }
    $("img-undo").disabled = !history.length;
    $("img-draw").textContent = drawing ? "Annuler le tracé" : parent.value ? "Placer la baie" : "Tracer le rectangle";
    const errors = result.diagnostics.filter(item => item.severity === "error").length;
    $("img-review-title").textContent = accepted && showFit ? "Vérification du plan" : "Réparation · export bloqué";
    $("img-guidance").textContent = result.model_revision === "trace" && !accepted
      ? "Tracez chaque mur par deux coins opposés, épaisseur comprise. Fermez le contour puis ajoutez les cloisons. Vérifiez le tracé et placez les portes et fenêtres sur leurs murs."
      : !showFit ? "Brouillon modifié. Vérifiez en pixels pour actualiser les erreurs et les murs disponibles."
      : accepted ? "Comparez le tracé à l’image. Vérifiez aussi les pièces et les baies manquantes."
      : errors + " erreur(s). Fermez les murs, ajustez les pièces, puis rattachez les baies. Vérifiez les pointillés orange.";
    const instructions = {
      pick: "Cliquez sur un élément. Réactivez la sélection au même endroit pour parcourir les éléments superposés.",
      extend: "Cliquez sur la jonction souhaitée. Le bout le plus proche se déplace sur l’axe du mur.",
      splitX: "Cliquez dans la pièce à la position de la séparation verticale. Aucun mur ne sera ajouté.",
      splitY: "Cliquez dans la pièce à la position de la séparation horizontale. Aucun mur ne sera ajouté.",
      rectangle: parent.value ? "Marquez les deux extrémités de la baie sur le mur surligné."
        : "Marquez deux coins opposés de la zone visible sur le plan."
    };
    const hint = split ? "Vérifiez les rectangles verts sur le plan avant de confirmer la division."
      : showFit && review.opening_hints?.[target.value];
    help.textContent = instructions[drawing] || "";
    $("img-edits").textContent = edits.length + "/" + limit + " corrections. "
      + (full ? "Limite atteinte. Annulez ou révisez une correction." : hint || "Sélection en rose, corrections en vert.");
  }
  function stopDrawing() { drawing = false; firstCorner = undefined; }

  function scheduleWallCheck() {
    clearTimeout(wallCheck);
    if (fittedWalls === undefined || fittedWalls === JSON.stringify(edits.filter(e => e.kind === "wall"))) return;
    wallCheck = setTimeout(() => {
      if (!drawing && !busy) submit(true);
    }, 900);
  }

  function record(action, corners, extraRooms = []) {
    history.push(edits);
    if (history.length > review.max_edits) history.shift();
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
    for (const corners of extraRooms) edits.push({action:"add", kind:"room", corners});
    $("img-fragments").checked = false;
    invalidateExport();
    pendingImport(true);
    diagnostics([]);
    status.textContent = "Brouillon à vérifier. Le plan métrique affiché reste celui du dernier import validé.";
    stopDrawing(); refreshReview(); redraw();
    scheduleWallCheck();
  }
  $("img-open-review").addEventListener("click", () => {
    if (busy) return;
    manualReview = !manualReview;
    stopDrawing(); refreshReview(); redraw();
  });
  $("img-fit").addEventListener("change", redraw);
  target.addEventListener("change", () => {
    parent.value = ""; $("img-fragments").checked = false;
    stopDrawing(); refreshReview(); redraw(); scheduleWallCheck();
  });
  parent.addEventListener("change", () => { stopDrawing(); refreshReview(); redraw(); scheduleWallCheck(); });
  $("img-fragments").addEventListener("change", () => { stopDrawing(); refreshReview(); redraw(); scheduleWallCheck(); });
  function startTool(tool) {
    firstCorner = undefined;
    drawing = tool;
    if (tool && tool !== "pick") invalidateExport();
    showDetections.checked = true;
    refreshReview(); redraw();
    if (drawing) {
      overlay.focus({preventScroll: true});
      overlay.scrollIntoView({block:"center"});
    } else scheduleWallCheck();
  }
  $("img-draw").addEventListener("click", () => startTool(drawing ? false : "rectangle"));
  $("img-pick").addEventListener("click", () => startTool(drawing === "pick" ? false : "pick"));
  $("img-extend").addEventListener("click", () => startTool("extend"));
  $("img-split-x").addEventListener("click", () => startTool("splitX"));
  $("img-split-y").addEventListener("click", () => startTool("splitY"));
  $("img-confirm-split").addEventListener("click", () => {
    if (busy || drawing || fittedEdits !== JSON.stringify(edits)) return;
    const split = review?.room_splits?.[target.value];
    if (!split) return;
    const [first, ...others] = split.map(([x,y,xx,yy]) => [[x,y],[xx,yy]]);
    record("replace", first, others);
    submit(true);
  });
  $("img-remove").addEventListener("click", () => {
    record("remove");
  });
  $("img-confirm-opening").addEventListener("click", () => {
    record("confirm");
    submit(true);
  });
  $("img-undo").addEventListener("click", () => {
    edits = history.pop();
    status.textContent = "Correction annulée. Vérifiez le brouillon en pixels.";
    diagnostics([]);
    stopDrawing(); refreshReview(); redraw();
    invalidateExport();
    scheduleWallCheck();
  });

  function redraw() {
    overlay.replaceChildren();
    if (!dimensions) return;
    const [width, height] = dimensions;
    overlay.setAttribute("viewBox", `0 0 ${width} ${height}`);
    if (result && showDetections.checked) {
      const flagged = new Set(fittedEdits === JSON.stringify(edits) ? review?.targets?.map(String) : []);
      for (const [id, candidate] of visibleCandidates()) {
        const path = shape("path", { d: [candidate.points, ...candidate.holes].map(polygonPath).join(" "),
          class: `detection detection-${candidate.kind}`, "fill-rule": "evenodd", "vector-effect": "non-scaling-stroke" });
        path.dataset.id = id;
        if (flagged.has(id) || candidate.proposed) path.classList.add("uncertain");
        if (!reviewPanel.hidden && (candidate.edited || id === target.value)) {
          path.style.stroke = id === target.value ? "#c00087" : "#008348";
          path.style.strokeWidth = "3";
        }
        const title = shape("title", {});
        title.textContent = candidate.edited ? labels[candidate.kind] + " · correction manuelle"
          : !result.checkpoint_sha256 ? labels[candidate.kind] + " · tracé mesuré"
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
    if (!reviewPanel.hidden && ($("img-fragments").checked || !$("img-confirm-split").hidden)) {
      const regions = $("img-fragments").checked ? review.room_fragments : review.room_splits;
      for (const [x,y,xx,yy] of regions[target.value]) {
        overlay.append(shape("rect", {x,y,width:xx-x,height:yy-y,fill:"none",stroke:"#008348",
          "stroke-width":"3","vector-effect":"non-scaling-stroke"}));
      }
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
    if (drawing === "pick") {
      const local = new DOMPoint(...point);
      const ids = [...overlay.querySelectorAll("path[data-id]")].filter(path =>
        (path.isPointInFill(local) || path.isPointInStroke(local)) &&
        [...target.options].some(o => o.value === path.dataset.id)).map(path => path.dataset.id);
      if (!ids.length) {
        $("img-tool-help").textContent = "Aucun élément ici. Réessayez ou annulez le tracé.";
        return;
      }
      target.value = ids[(ids.indexOf(target.value) + 1) % ids.length];
      parent.value = "";
      $("img-fragments").checked = false;
      stopDrawing(); refreshReview(); redraw();
      scheduleWallCheck();
      return;
    }
    if (drawing === "extend" || drawing === "splitX" || drawing === "splitY") {
      const pts = visibleCandidates().get(target.value).points;
      const low = [0,1].map(i => Math.min(...pts.map(p => p[i])));
      const high = [0,1].map(i => Math.max(...pts.map(p => p[i])));
      if (drawing === "extend") {
        const axis = high[0]-low[0] >= high[1]-low[1] ? 0 : 1;
        const end = point[axis] < (high[axis]+low[axis])/2 ? low : high;
        end[axis] = point[axis];
        record("replace", [low, high]);
      } else {
        if (point.some((v,i) => v <= low[i] || v >= high[i])) {
          $("img-tool-help").textContent = "Cliquez à l’intérieur de la pièce à diviser.";
          return;
        }
        const axis = drawing === "splitX" ? 0 : 1;
        const end = [...high], start = [...low];
        end[axis] = start[axis] = point[axis];
        record("replace", [low,end], [[start,high]]);
      }
      return;
    }
    if (drawing) {
      if (!firstCorner) {
        firstCorner = point;
        $("img-tool-help").textContent = parent.value ? "Marquez la seconde extrémité." : "Marquez le coin opposé.";
        redraw();
        return;
      }
      let corners = [firstCorner,point];
      if (parent.value) {
        const i = Number(parent.value), [a,b] = review.geometry.walls[i];
        const along = a[0] === b[0] ? 1 : 0, across = 1-along;
        const half = review.geometry.wall_widths[i]/2;
        if (corners.some(p => Math.abs(p[across]-a[across]) > 2*half ||
            p[along] < Math.min(a[along],b[along]) || p[along] > Math.max(a[along],b[along]))) {
          firstCorner = undefined; redraw();
          $("img-tool-help").textContent = "Les deux extrémités doivent se trouver sur le mur choisi. Recommencez le tracé.";
          return;
        }
        corners = corners.map((p,j) => { const q = [...p]; q[across] = a[across]+(j ? half : -half); return q; });
      }
      if (corners[0].some((v,i) => v === corners[1][i])) {
        $("img-tool-help").textContent = "Zone vide. Choisissez un autre second point.";
        return;
      }
      const fragments = $("img-fragments").checked ? review.room_fragments[target.value] : [];
      const [a, b] = corners;
      if (fragments.some(([x,y,xx,yy]) =>
        Math.min(xx, Math.max(a[0], b[0])) > Math.max(x, Math.min(a[0], b[0])) &&
        Math.min(yy, Math.max(a[1], b[1])) > Math.max(y, Math.min(a[1], b[1])))) {
        $("img-tool-help").textContent = "Le tracé recouvre une pièce conservée. Choisissez un autre coin.";
        return;
      }
      record("replace", corners, fragments.map(([x,y,xx,yy]) => [[x,y],[xx,yy]]));
      return;
    }
    if (points.length === 2) points = [];
    changeCalibration();
    points.push(point);
    status.textContent = points.length === 1 ? "Choisissez le deuxième point."
      : "Indiquez la longueur réelle du segment, puis importez.";
    reset.disabled = false;
    redraw();
  }

  function diagnostics(items) {
    const counts = new Map();
    for (const item of items) counts.set(item.message, (counts.get(item.message) ?? 0) + 1);
    $("img-diagnostics").replaceChildren(...[...counts].map(([message, count]) => {
      const li = document.createElement("li");
      li.textContent = count > 1 ? count + " × " + message : message;
      return li;
    }));
    $("img-diagnostics").hidden = !items.length;
  }

  mode.addEventListener("change", () => {
    if (edits.length && !confirm("Changer de méthode efface les corrections. Continuer ?")) {
      mode.value = mode.dataset.active;
      return;
    }
    mode.dataset.active = mode.value;
    if (!input.files.length) return;
    clearTimeout(wallCheck);
    result = review = fittedEdits = fittedWalls = undefined;
    edits = []; history = []; manualReview = false;
    stopDrawing(); refreshReview(); invalidateExport(); redraw();
    submit(true);
  });
  input.addEventListener("change", () => {
    clearTimeout(wallCheck);
    fittedWalls = undefined;
    revision++;
    invalidateExport();
    pendingImport(!!input.files.length);
    mode.dataset.active = mode.value;
    fittedEdits = undefined;
    $("img-fit").checked = false;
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
    if (mode.value === "trace") submit(true);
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
    if (event.key === "Escape" && drawing) {
      stopDrawing(); refreshReview(); redraw(); scheduleWallCheck();
      return;
    }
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
    changeCalibration();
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
    clearTimeout(wallCheck);
    showError("");
    const file = input.files[0];
    if (!file) return showError("Choisissez d'abord une image de plan.");
    if (drawing) { status.textContent = "Terminez ou annulez le tracé en cours."; return; }
    if (!previewOnly && ((points.length || distance.value)
                         && (points.length !== 2 || !(distance.valueAsNumber > 0)))) {
      status.textContent = "Indiquez les deux points et une distance positive en mètres.";
      return;
    }
    const form = new FormData();
    let context;
    form.append("image", file);
    form.append("mode", mode.value);
    if (edits.length) form.append("corrections", JSON.stringify({evidence_key:review.evidence_key, edits}));
    if (!previewOnly && points.length === 2) {
      form.append("known_dimension_m", distance.value);
      for (const [index, key] of ["x1", "y1", "x2", "y2"].entries())
        form.append(key, points.flat()[index]);
      try {
        context = compliance.requestOptions("imported");
        if (context.regulatory_profile) {
          form.append("regulatory_profile", context.regulatory_profile);
          form.append("regulatory_context", JSON.stringify(context.regulatory_context));
        }
      } catch (error) {
        showError(error.message);
        return;
      }
    }
    const request = revision;
    invalidateExport();
    const previous = getPlan();
    pendingImport(true);
    mode.disabled = true;
    input.disabled = true;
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
      parent.value = "";
      fittedEdits = JSON.stringify(edits);
      fittedWalls = JSON.stringify(edits.filter(e => e.kind === "wall"));
      refreshReview();
      if (review?.geometry && (previewOnly || !result?.checkpoint_sha256)) $("img-fit").checked = true;
      if (result) {
        const original = [result.transform.width, result.transform.height];
        if (dimensions && dimensions.some((value, i) => value !== original[i])) {
          points = [];
          status.textContent = "Le repère de l'aperçu diffère de celui du serveur. Vérifiez l'image orientée.";
          result = null;
          refreshReview();
          redraw();
          return;
        }
        diagnostics(result.diagnostics);
        redraw();
      }
      const accepted = !review || ["automatic", "assisted"].includes(review.state);
      if (response.plan && accepted && previous === getPlan()) {
        publish(response.plan, response.warnings,
          {regulation:response.regulation, context, description:file.name, source:"imported"});
        status.textContent = (review?.state === "assisted" ? "Plan métrique corrigé et validé." : "Plan métrique reconstruit automatiquement.")
          + " Comparez les pièces et les ouvertures à l’image avant d’utiliser le JSON.";
      } else if (response.plan) {
        status.textContent = "Analyse terminée. Relancez l'import pour afficher ce plan.";
      } else {
        status.textContent = response.status === "invalid_calibration" ? "Corrigez la référence de calibration."
          : review?.state === "unsupported" ? "Choisissez « Tracer sur l’image à partir de zéro » pour commencer manuellement."
          : review?.state === "correction_required" ? "Réparation en cours. Corrigez les erreurs sur l’image avant l’export."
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
      mode.disabled = false;
      input.disabled = false;
      reviewPanel.disabled = false;
      distance.disabled = false;
      reset.disabled = !points.length;
    }
  }
}
