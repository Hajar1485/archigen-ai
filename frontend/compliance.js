const ECONOMIC = "MA_HABITAT_ECONOMIQUE";
const profiles = {
  NONE: "Sans adaptation réglementaire",
  [ECONOMIC]: "Habitat économique — Maroc",
};
const statuses = {
  COMPLIANT: "Conforme",
  NON_COMPLIANT: "Non conforme",
  NOT_VERIFIABLE: "Non vérifiable",
  NOT_APPLICABLE: "Non applicable",
};
const priority = ["NON_COMPLIANT", "NOT_VERIFIABLE", "COMPLIANT", "NOT_APPLICABLE"];
const uses = {
  habitable: "Pièce d’habitation", kitchen: "Cuisine", bathroom: "Salle d’eau", wc: "WC",
  circulation: "Dégagement", service: "Pièce de service", excluded: "Autre usage établi",
};
const roomTypes = {living:"Séjour", bedroom:"Chambre", kitchen:"Cuisine", dining:"Salle à manger",
  bathroom:"Salle d’eau", wc:"WC", toilet:"WC", corridor:"Dégagement"};
const fields = {
  target_area: ["Surface visée", "m²"], min_area: ["Surface minimale", "m²"], max_area: ["Surface maximale", "m²"],
  min_width: ["Largeur minimale", "m"], min_depth: ["Profondeur minimale", "m"],
  ceiling_height: ["Hauteur libre", "m"], target_total_area: ["Surface totale visée", "m²"],
  max_building_width: ["Largeur maximale", "m"], max_building_depth: ["Profondeur maximale", "m"],
};
const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 4});

function node(tag, text, attributes = {}) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  return element;
}

function measure(value, unit = "") {
  return value == null ? "Non renseigné" : number.format(value) + (unit ? " " + unit : "");
}

const relations = { adjacent:"Adjacence", open_space:"Ouverture directe" };

function valueLabel(value, field) {
  if (value && typeof value === "object") {
    if (value.room_ids) return `${relations[value.kind] ?? value.kind} (${value.room_ids.join(", ")})`;
    return [value.width, value.height].filter(v => v != null).map(v => measure(v, "m")).join(" × ")
      + (value.sill != null ? " · allège " + measure(value.sill, "m") : "");
  }
  return typeof value === "string" ? value : measure(value, fields[field]?.[1]);
}

function sourceLink(reference, rule) {
  if (!reference) return null;
  const text = `${reference.title} · ${reference.article}`;
  const url = /^https?:\/\//i.test(reference.url) ? reference.url : null;
  const source = node("p", undefined, {class:"compliance-ref"});
  source.append(rule + " · ", url
    ? node("a", text, {href:url, target:"_blank", rel:"noopener noreferrer"})
    : node("span", text));
  return source;
}

function reading(label, value) {
  const box = node("span", undefined, {class:"compliance-value"});
  box.append(node("span", label), node("strong", value));
  return box;
}

function spacesOf(plan) {
  if (!plan) return [];
  const spaces = plan.import_metadata?.spaces;
  return spaces?.length ? spaces.map((space, i) => ({
    id:space.id, label:space.name || `Espace ${i + 1}`, members:space.room_ids,
  })) : plan.rooms.map(room => ({id:room.id, label:room.name || roomTypes[room.type] || room.id, members:[room.id]}));
}

function shortProgram(program, title, plan) {
  const box = node("div", undefined, {class:"compliance-program"});
  box.append(node("h3", title));
  if (!program) {
    box.append(node("p", "Aucun programme disponible.", {class:"muted"}));
    return box;
  }
  const project = ["target_total_area", "max_building_width", "max_building_depth", "ceiling_height"]
    .filter(key => program[key] != null).map(key => fields[key][0] + " " + valueLabel(program[key], key));
  box.append(node("p", project.join(" · ")));
  const list = node("ul");
  for (const room of program.rooms) {
    const name = plan?.rooms.find(r => r.id === room.id)?.name || roomTypes[room.type] || room.id;
    const text = Object.keys(fields).filter(key => room[key] != null)
      .map(key => fields[key][0] + " " + valueLabel(room[key], key));
    if (room.orientation_preference) text.push("Orientation " + room.orientation_preference);
    const item = node("li");
    item.append(node("strong", name + (name === room.id ? "" : ` (${room.id})`)));
    if (text.length) item.append(" · " + text.join(" · "));
    list.append(item);
  }
  for (const relation of program.relationships ?? []) {
    list.append(node("li", `${valueLabel(relation, "relationships.kind")} · ${relation.strength === "mandatory" ? "exigée" : "souhaitée"}`));
  }
  box.append(list);
  return box;
}

export function connectCompliance({api, showError}) {
  const selector = $("reg-profile"), panel = $("compliance-panel"), highlight = $("compliance-highlight");
  const findingsList = $("compliance-findings"), pdf = $("compliance-download"), message = $("compliance-status");
  const principal = $("compliance-principal"), evidence = $("compliance-evidence-form");
  let plan, result, filter, focus, stale = false, pending = false, revision = 0, downloading = false;
  const evidenceFields = new Map();
  for (const [key, label] of Object.entries(profiles)) selector.add(new Option(label, key));

  function requestOptions(source, includeEvidence = false) {
    if (selector.value === "NONE") return {};
    const context = {};
    const designation = $("reg-designation"), coast = $("reg-coast"), provenance = $("reg-coast-source");
    if (designation.value.trim()) context.applicability_reference = designation.value.trim();
    if (source === "generated" && !context.applicability_reference) {
      designation.focus();
      throw new Error("Indiquez la référence officielle de désignation de la zone d’habitat économique.");
    }
    if (coast.value) {
      if (!coast.validity.valid || !provenance.value.trim()) {
        (coast.validity.valid ? provenance : coast).focus();
        throw new Error("Indiquez une distance positive ou nulle et sa source, ou laissez la distance vide.");
      }
      context.coast_distance_km = { value:coast.valueAsNumber, provenance:provenance.value.trim() };
    }
    if (source === "generated") {
      const height = $("reg-ceiling"), mainRoom = $("reg-principal").value.trim();
      if (height.value) {
        if (!height.reportValidity()) throw new Error("Indiquez une hauteur libre positive.");
        context.requested_ceiling_height = height.valueAsNumber;
      }
      if (mainRoom) context.principal_space_id = mainRoom;
    } else if (includeEvidence) {
      if (principal.value) context.principal_space_id = principal.value;
      const items = [];
      for (const [id, {use, height, proof}] of evidenceFields) {
        if (!use.value && !height.value) continue;
        if (!proof.value.trim()) {
          proof.closest("details").open = true;
          proof.focus();
          throw new Error("Indiquez la source des preuves renseignées pour chaque espace.");
        }
        const data = {provenance:proof.value.trim()};
        if (use.value) data.use = use.value;
        if (height.value) {
          data.ceiling = "flat";
          data.ceiling_height = {value:height.valueAsNumber, provenance:data.provenance};
        }
        items.push([id, data]);
      }
      if (items.length) context.spaces = Object.fromEntries(items);
    }
    return {regulatory_profile:selector.value, regulatory_context:context};
  }

  function setupEvidence() {
    evidenceFields.clear();
    principal.replaceChildren(new Option("Pièce principale à confirmer", ""));
    $("compliance-spaces").replaceChildren(...spacesOf(plan).map(({id, label}) => {
      principal.add(new Option(label, id));
      const detail = node("details", undefined, {class:"compliance-space-proof"});
      const use = node("select"), height = node("input", undefined, {type:"number", min:0.01, step:"any"});
      const proof = node("input", undefined, {type:"text", maxlength:1000});
      use.add(new Option("Conserver l’usage extrait", ""));
      Object.entries(uses).forEach(([key, label]) => use.add(new Option(label, key)));
      const input = (label, control) => {
        const box = node("label", label);
        box.append(control);
        return box;
      };
      const row = node("div", undefined, {class:"reg-fields"});
      row.append(input("Usage vérifié", use), input("Hauteur libre mesurée (m)", height));
      detail.append(node("summary", label), row, input("Source des preuves", proof));
      evidenceFields.set(id, {use, height, proof});
      return detail;
    }));
    principal.value = result?.regulation?.principal_space_id || "";
  }

  function findings() {
    const report = result?.regulation;
    return report?.compliance?.findings ?? report?.missing_information ?? [];
  }

  function target(kind, id) {
    if (!plan || result?.outcome) return [];
    if (kind === "space" || kind === "room")
      return (spacesOf(plan).find(space => space.id === id)?.members ?? [])
        .map(id => ({kind:"room", id}));
    if (kind === "opening" && plan.openings.some(item => item.id === id)) return [{kind, id}];
    if (kind === "wall" && plan.walls.some(item => item.id === id)) return [{kind, id}];
    return [];
  }

  function label(kind, id) {
    if (kind === "space" || kind === "room") return spacesOf(plan).find(space => space.id === id)?.label ?? id;
    if (kind === "wall") return "Mur " + id;
    if (kind === "opening") return "Baie " + id;
    if (kind === "site") return "Parcelle";
    if (kind === "plan" || kind === "dwelling") return "Projet";
    return id;
  }

  function activeFindings() {
    return findings().filter(item => item.status === filter);
  }

  function findingTargets(item) {
    const refs = target(item.element_kind, item.element_id);
    if (item.rule_id !== "ECO-LIGHT" || !refs.length || !plan) return refs;
    const rooms = new Set(refs.map(ref => ref.id));
    const facades = new Set(plan.walls.filter(wall => wall.exterior).map(wall => wall.id));
    for (const opening of plan.openings) {
      if (opening.kind === "window" && facades.has(opening.wall_id)
          && opening.connected_room_ids.some(id => rooms.has(id))) {
        refs.push({kind:"opening", id:opening.id}, {kind:"wall", id:opening.wall_id});
      }
    }
    return refs;
  }

  function paint() {
    const groups = focus ? [focus] : activeFindings().flatMap(item =>
      findingTargets(item).map(ref => ({...ref, status:item.status})));
    const refs = panel.hidden || !highlight.checked || stale ? [] : groups.flat();
    const indexed = new Map(refs.map(item => [`${item.kind}:${item.id}`, item.status]));
    document.querySelectorAll("#plan-view [data-element-kind]").forEach(item => {
      const status = indexed.get(`${item.dataset.elementKind}:${item.dataset.elementId}`);
      if (status) item.dataset.compliance = status;
      else delete item.dataset.compliance;
    });
    $("compliance-view-link").hidden = !refs.length;
    document.dispatchEvent(new CustomEvent("compliance-highlight", {detail:refs}));
  }

  function locate(button, refs, status) {
    if (refs.length && !stale) {
      const locate = node("button", "Localiser", {type:"button", class:"secondary compliance-locate"});
      locate.addEventListener("click", () => {
        focus = refs.map(ref => ({...ref, status}));
        highlight.checked = true;
        paint();
        $("plan-view").scrollIntoView({block:"nearest"});
      });
      button.append(locate);
    }
  }

  function renderChecks() {
    const items = findings();
    $("compliance-checks").hidden = !items.length;
    const summary = $("compliance-filters");
    summary.replaceChildren(...Object.entries(statuses).map(([status, text]) => {
      const count = items.filter(item => item.status === status).length;
      const button = node("button", undefined, {type:"button", class:"compliance-filter",
        "data-status":status, "aria-pressed":String(status === filter)});
      button.append(node("strong", String(count)), node("span", text));
      button.addEventListener("click", () => {
        filter = status; focus = null;
        renderChecks();
        summary.querySelector(`[data-status="${status}"]`).focus();
      });
      return button;
    }));
    $("compliance-highlight-control").hidden = !items.some(item => target(item.element_kind, item.element_id).length)
      && !result?.regulation?.automatic_adjustments?.some(item => target("space", item.element_id).length);
    highlight.disabled = stale;
    const current = activeFindings();
    findingsList.replaceChildren(...current.map(item => {
      const li = node("li", undefined, {"data-status":item.status});
      const head = node("div", undefined, {class:"compliance-item-head"});
      head.append(node("strong", label(item.element_kind, item.element_id)));
      locate(head, findingTargets(item), item.status);
      li.append(head, node("p", item.explanation));
      if (item.unit || item.measured_value != null || item.required_value != null) {
        const pair = node("div", undefined, {class:"compliance-pair"});
        const sign = item.required_value == null ? "" : ({min:"≥ ", max:"≤ "}[item.comparison] || "");
        pair.append(reading("Mesuré", measure(item.measured_value, item.unit)),
          reading("Exigé", sign + measure(item.required_value, item.unit)));
        li.append(pair);
      }
      if (item.recommended_correction && item.status !== "COMPLIANT" && item.status !== "NOT_APPLICABLE")
        li.append(node("p", item.recommended_correction, {class:"compliance-action"}));
      const source = sourceLink(item.reference, item.rule_id);
      if (source) li.append(source);
      return li;
    }));
    if (items.length && !current.length)
      findingsList.append(node("li", "Aucun contrôle dans ce statut.", {class:"muted"}));
    paint();
  }

  function render() {
    const report = result?.regulation;
    const imported = plan?.source === "imported" && !result?.outcome;
    const showEvidence = imported && selector.value === ECONOMIC;
    panel.hidden = pending || (imported ? !showEvidence : report?.profile !== ECONOMIC);
    $("compliance-evidence").hidden = !showEvidence;
    $("compliance-meta").textContent = report?.profile === ECONOMIC
      ? `${profiles[ECONOMIC]} · Catalogue ${report.catalogue_version}` : profiles[ECONOMIC];
    message.textContent = stale ? "Contexte modifié. Réévaluez le plan pour actualiser le rapport."
      : showEvidence && !report ? "Réévaluez le plan calibré à partir des preuves du dossier." : "";
    message.hidden = !message.textContent;
    pdf.hidden = report?.profile !== ECONOMIC;
    pdf.disabled = stale || downloading;
    const outcome = $("compliance-outcome");
    outcome.hidden = !result?.outcome;
    outcome.replaceChildren();
    if (result?.outcome) {
      outcome.append(node("h3", "Proposition indisponible"), node("p", result.outcome));
      const alternatives = node("ul");
      alternatives.append(...(result.alternatives ?? []).map(text => node("li", text)));
      if (alternatives.children.length) outcome.append(alternatives);
    }
    const adjusted = $("compliance-adjustments"), changes = report?.automatic_adjustments ?? [];
    adjusted.hidden = !changes.length;
    adjusted.replaceChildren();
    if (changes.length) {
      adjusted.append(node("h3", "Corrections automatiques"));
      const list = node("ul", undefined, {class:"compliance-list"});
      for (const item of changes) {
        const row = node("li");
        const field = item.field.startsWith("openings.") ? "Dimension de baie"
          : item.field === "relationships.kind" ? "Relation entre les pièces" : fields[item.field]?.[0] ?? item.field;
        const head = node("div", undefined, {class:"compliance-item-head"});
        const room = item.field === "ceiling_height" ? "Projet" : label("space", item.element_id);
        head.append(node("strong", room + " · " + field));
        const opening = item.field.startsWith("openings.")
          ? plan?.openings.find(opening => opening.id === item.field.slice("openings.".length)) : null;
        const refs = opening ? [...target("opening", opening.id), ...target("wall", opening.wall_id)]
          : target("space", item.element_id);
        locate(head, refs, "COMPLIANT");
        const pair = node("div", undefined, {class:"compliance-pair"});
        pair.append(reading("Avant", valueLabel(item.original_value, item.field)),
          reading("Après", valueLabel(item.corrected_value, item.field)));
        row.append(head, pair, node("p", item.explanation));
        const source = sourceLink(item.reference, item.rule_id);
        if (source) row.append(source);
        list.append(row);
      }
      adjusted.append(list);
    }
    const programs = $("compliance-requirements");
    programs.hidden = !report?.original_requirements;
    $("compliance-programs").replaceChildren();
    if (!programs.hidden) $("compliance-programs").append(
      shortProgram(report.original_requirements, "Demande initiale", plan),
      shortProgram(report.corrected_requirements, "Programme corrigé", plan));
    const envelope = $("compliance-envelope"), bounds = report?.envelope;
    envelope.hidden = !bounds;
    if (bounds) envelope.textContent = `Emprise proposée ${measure(bounds.width, "m")} × ${measure(bounds.depth, "m")}`;
    const scope = report?.scope_limits ?? [];
    $("compliance-limits").hidden = !scope.length;
    $("compliance-scope").replaceChildren(...scope.map(text => node("li", text)));
    renderChecks();
  }

  function selectDefault() {
    const available = findings();
    filter = priority.find(status => available.some(item => item.status === status)) || "NON_COMPLIANT";
    focus = null;
    highlight.checked = false;
  }

  function setPlan(next, presentation = {}) {
    plan = next;
    pending = false;
    revision++;
    if (!presentation.retainCompliance) {
      result = presentation.regulation?.profile === ECONOMIC ? presentation : null;
      stale = false;
      if (result?.context) {
        try {
          stale = JSON.stringify(result.context) !== JSON.stringify(requestOptions("imported"));
        } catch {
          stale = true;
        }
      }
      setupEvidence();
      selectDefault();
    } else {
      for (const {id, label} of spacesOf(plan)) {
        const field = evidenceFields.get(id);
        const option = [...principal.options].find(option => option.value === id);
        if (field) field.use.closest("details").querySelector("summary").textContent = label;
        if (option) option.textContent = label;
      }
    }
    render();
  }

  function showFailure(error, description) {
    if (error?.regulation?.profile !== ECONOMIC) return;
    revision++;
    result = {regulation:error.regulation, outcome:error.message, alternatives:error.alternatives,
      description, source:"generated"};
    stale = pending = false;
    selectDefault();
    render();
  }

  function contextsChanged() {
    revision++;
    $("reg-context").hidden = selector.value !== ECONOMIC;
    if (plan?.source === "imported" && result?.source === "imported") stale = true;
    render();
  }

  selector.addEventListener("change", contextsChanged);
  for (const id of ["reg-designation", "reg-coast", "reg-coast-source"]) $(id).addEventListener("input", contextsChanged);
  evidence.addEventListener("input", contextsChanged);
  highlight.addEventListener("change", () => { focus = null; paint(); });
  document.addEventListener("plan-redrawn", paint);   // changement de rendu 2D : reposer les surlignages
  evidence.addEventListener("submit", async event => {
    event.preventDefault();
    if (pending || plan?.source !== "imported" || selector.value !== ECONOMIC) return;
    const button = $("compliance-reevaluate"), current = plan, request = ++revision;
    button.disabled = true;
    showError("");
    try {
      const response = await api("/api/plan/compliance", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({plan:current, ...requestOptions("imported", true)}),
      });
      if (revision !== request || plan !== current) return;
      result = {source:"imported", description:result?.source === "imported" ? result.description : "",
        regulation:response.regulation};
      stale = false;
      selectDefault();
      render();
    } catch (error) {
      if (revision === request) showError(error.message);
    } finally {
      button.disabled = false;
    }
  });
  pdf.addEventListener("click", async () => {
    if (!result || stale || pending || downloading) return;
    const {context, ...presentation} = result;
    const content = {...presentation, plan:result.outcome ? null : plan};
    downloading = pdf.disabled = true;
    showError("");
    try {
      const response = await fetch("/api/plan/compliance/report", {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(content),
      });
      if (!response.ok) throw new Error("Le rapport PDF n’a pas pu être créé.");
      const url = URL.createObjectURL(await response.blob());
      node("a", undefined, {href:url, download:"archigen-rapport-conformite.pdf"}).click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      showError(error.message);
    } finally {
      downloading = false;
      pdf.disabled = stale;
    }
  });
  return {
    requestOptions, setPlan, showFailure,
    setPending(value) {
      if (pending !== value) revision++;
      pending = value;
      panel.hidden = pending || (plan?.source === "imported" && !result?.outcome
        ? selector.value !== ECONOMIC : result?.regulation?.profile !== ECONOMIC);
      paint();
    },
  };
}
