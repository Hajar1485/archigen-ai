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

  function redraw() {
    overlay.replaceChildren();
    if (!dimensions) return;
    const [width, height] = dimensions;
    overlay.setAttribute("viewBox", `0 0 ${width} ${height}`);
    if (result && showDetections.checked) {
      for (const candidate of result.detections) {
        const path = shape("path", { d: [candidate.points, ...candidate.holes].map(polygonPath).join(" "),
          class: `detection detection-${candidate.kind}`, "fill-rule": "evenodd", "vector-effect": "non-scaling-stroke" });
        const title = shape("title", {});
        title.textContent = `${labels[candidate.kind]} · ${candidate.label} · ${Math.round(candidate.score * 100)} %`;
        path.append(title);
        overlay.append(path);
      }
      for (const detection of result.junctions) {
        overlay.append(shape("circle", { cx: detection.point[0], cy: detection.point[1],
          r: Math.max(width, height) / 500, class: "detection-junction" }));
      }
    }
    const radius = Math.max(width, height) / 105;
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
    if (points.length && points.length !== 2 || points.length === 2 && !(distance.valueAsNumber > 0)) {
      status.textContent = "Indiquez les deux points et une distance positive en mètres.";
      return;
    }
    const form = new FormData();
    form.append("image", file);
    if (distance.value) form.append("known_dimension_m", distance.value);
    if (points.length === 2) {
      for (const [index, key] of ["x1", "y1", "x2", "y2"].entries())
        form.append(key, points.flat()[index]);
    }
    const request = revision;
    const previous = getPlan();
    busy = button.disabled = reset.disabled = true;
    status.textContent = "Analyse du plan en cours…";
    diagnostics([]);
    try {
      const response = await api("/api/plan/import", { method: "POST", body: form });
      if (request !== revision) return;
      result = response.analysis;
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
        status.textContent = "Plan métrique reconstruit. Consultez les vues 2D et 3D.";
      } else if (response.plan) {
        status.textContent = "Analyse terminée. Relancez l'import pour afficher ce plan.";
      } else {
        status.textContent = response.status === "calibration_required"
          ? "Analyse en pixels prête. Sélectionnez deux points et indiquez leur distance."
          : response.status === "invalid_calibration" ? "Corrigez la référence de calibration."
            : "Géométrie incomplète ou non prise en charge. Consultez les détails.";
      }
    } catch (error) {
      if (request === revision) {
        status.textContent = "L'import de l'image a échoué.";
        showError(error.message);
      }
    } finally {
      busy = button.disabled = false;
      reset.disabled = !points.length;
    }
  });
}
