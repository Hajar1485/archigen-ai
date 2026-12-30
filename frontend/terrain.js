// Étapes 1 à 3 : type de logement, dessin du terrain, classement des limites.
const N = 20, cells = new Set(), types = {};
let paint = null, sent = null;
const box = document.createElement("div");
box.className = "terrain";
box.innerHTML = `<h3>Terrain <small>(facultatif)</small></h3>
<label for="t-type">Type de logement</label>
<select id="t-type"><option value="maison_quartier_populaire">Maison en quartier populaire</option><option value="appartement">Appartement</option><option value="villa">Villa</option></select>
<div id="t-apt" class="terrain-options" hidden><label for="t-entry">Côté de la porte d’entrée (palier / escalier)</label>
<select id="t-entry"><option value="">À choisir</option><option value="N">Nord (haut)</option><option value="S">Sud (bas)</option><option value="E">Est (droite)</option><option value="O">Ouest (gauche)</option></select>
<div class="terrain-checks"><label><input type="checkbox" id="t-balcony" checked> Balcon côté Surface</label><label><input type="checkbox" id="t-wc" checked> WC séparé</label></div></div>
<label>Dessin du terrain <small>(1 case = 1 m × 1 m, nord en haut)</small></label>
<p class="muted">Glissez pour ajouter ou retirer des cases, puis cliquez chaque côté du contour pour le classer.</p>
<svg id="t-svg" viewBox="-.3 -.3 20.6 20.6" role="img" aria-label="Grille de dessin du terrain"></svg>
<ul class="terrain-legend"><li><span class="terrain-key key-surface"></span><b>Surface</b> : façade ouverte, souvent sur la rue</li>
<li><span class="terrain-key key-neighbor"></span><b>Voisinage</b> : mur mitoyen, sans fenêtre</li>
<li><span class="terrain-key key-todo"></span>À définir</li></ul>
<p id="t-sum" class="muted" role="status"></p><button id="t-reset" type="button" class="secondary">Réinitialiser le terrain</button>`;
(document.getElementById("terrain-slot") ?? document.getElementById("nl-text").parentElement).prepend(box);
const $ = (id) => box.querySelector("#" + id), svg = $("t-svg");
const make = (tag, a) => { const n = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in a) n.setAttribute(k, a[k]); return n; };

// Côtés droits du contour (repère : y vers le nord)
function sides() {
  const lines = {};
  for (const c of cells) {
    const [x, y] = c.split(",").map(Number);
    for (const [dx, dy, o, line, s] of [[-1,0,"v",x,y], [1,0,"v",x+1,y], [0,-1,"h",y,x], [0,1,"h",y+1,x]])
      if (!cells.has(`${x+dx},${y+dy}`)) (lines[`${o},${line},${dx+dy}`] ??= []).push(s);
  }
  const out = [];
  for (const [key, list] of Object.entries(lines)) {
    const [o, line] = key.split(","), p = +line;
    list.sort((a, b) => a - b);
    let start = list[0];
    list.forEach((s, i) => {
      if (list[i+1] === s+1) return;
      const g = o === "v" ? { x1: p, y1: start, x2: p, y2: s+1 } : { x1: start, y1: p, x2: s+1, y2: p };
      out.push({ ...g, id: `${key},${start},${s+1}` }); start = list[i+1];
    });
  }
  return out;
}
function draw() {
  svg.replaceChildren();
  for (let x = 0; x < N; x++) for (let y = 0; y < N; y++) {
    const r = make("rect", { x, y: N-1-y, width: 1, height: 1, stroke: "#c5ccd8", "stroke-width": .04, fill: cells.has(`${x},${y}`) ? "#cfe3c4" : "#fff" });
    r.dataset.c = `${x},${y}`; svg.append(r);
  }
  const all = sides();
  for (const s of all) {
    const l = make("line", { x1: s.x1, y1: N-s.y1, x2: s.x2, y2: N-s.y2, "stroke-width": .45, "stroke-linecap": "round", stroke: { Surface: "#1f6feb", Voisinage: "#b4532a" }[types[s.id]] || "#888" });
    l.dataset.s = s.id; svg.append(l);
  }
  const xs = [...cells].map((c) => +c.split(",")[0]), ys = [...cells].map((c) => +c.split(",")[1]);
  const count = (t) => all.filter((s) => types[s.id] === t).length;
  $("t-sum").textContent = cells.size ? `${$("t-type").selectedOptions[0].text} · ${Math.max(...xs)-Math.min(...xs)+1} × ${Math.max(...ys)-Math.min(...ys)+1} m · ${cells.size} m² · Surface : ${count("Surface")} · Voisinage : ${count("Voisinage")} · À définir : ${all.filter((s) => !types[s.id]).length}` : "Dessinez le terrain.";
}
const set = (c) => { paint ? cells.add(c) : cells.delete(c); draw(); };
svg.onpointerdown = (e) => {
  const { c, s } = e.target.dataset;
  if (s) { types[s] = types[s] === "Surface" ? "Voisinage" : "Surface"; draw(); }
  else if (c) { paint = !cells.has(c); svg.releasePointerCapture(e.pointerId); set(c); }
};
svg.onpointermove = (e) => { const c = document.elementFromPoint(e.clientX, e.clientY)?.dataset?.c; if (paint !== null && c) set(c); };
addEventListener("pointerup", () => {
  if (paint) {  // remplit l'intérieur d'un contour fermé
    const out = new Set(), todo = [[-1, -1]];
    while (todo.length) {
      const [x, y] = todo.pop(), k = `${x},${y}`;
      if (x < -1 || y < -1 || x > N || y > N || out.has(k) || cells.has(k)) continue;
      out.add(k);
      todo.push([x+1, y], [x-1, y], [x, y+1], [x, y-1]);
    }
    for (let x = 0; x < N; x++)
      for (let y = 0; y < N; y++)
        if (!out.has(`${x},${y}`)) cells.add(`${x},${y}`);
    draw();
  }
  paint = null;
});
$("t-type").onchange = () => { $("t-apt").hidden = $("t-type").value !== "appartement"; draw(); };
$("t-type").onchange();
$("t-reset").onclick = () => { cells.clear(); for (const k in types) delete types[k]; draw(); };
const siteData = () => ({ entry: $("t-entry").value, balcony: $("t-balcony").checked, wc: $("t-wc").checked, housing_type: $("t-type").value, cells: [...cells].map((c) => c.split(",").map(Number)), boundaries: sides().map((s) => ({ ...s, type: types[s.id] })) });
// Sans dessin : génération habituelle.
window.archigenSite = () => {
  if (!cells.size) return null;
  const site = siteData();
  if (site.boundaries.some((b) => !b.type)) throw new Error("Classez toutes les limites du terrain (Surface ou Voisinage).");
  return site;
};
window.archigenOutline = (site) => {
  const view = document.querySelector("#plan-view svg");
  if (!view) return;
  const xs = site.cells.map((c) => c[0]), ys = site.cells.map((c) => c[1]), ox = Math.min(...xs), oy = Math.min(...ys);
  const w = Math.max(...xs) + 1 - ox, h = Math.max(...ys) + 1 - oy;
  // Agrandit le cadre pour montrer tout le terrain, sans rogner les cotes, le nord et l'échelle du plan d'architecte.
  const [vx, vy, vw, vh] = (view.getAttribute("viewBox") || `-1 ${-h-1} ${w+2} ${h+2}`).split(/[ ,]+/).map(Number);
  const x0 = Math.min(vx, -1), y0 = Math.min(vy, -h-1), x1 = Math.max(vx + vw, w+1), y1 = Math.max(vy + vh, 1);
  view.setAttribute("viewBox", `${x0} ${y0} ${x1-x0} ${y1-y0}`);
  view.querySelectorAll("[data-site-outline]").forEach((line) => line.remove());
  for (const b of site.boundaries) view.append(make("line", { x1: b.x1-ox, y1: -(b.y1-oy), x2: b.x2-ox, y2: -(b.y2-oy), stroke: b.type === "Surface" ? "#1f6feb" : "#b4532a", "stroke-width": .15, "stroke-dasharray": ".4 .2", "data-site-outline": b.type }));
};
draw();
