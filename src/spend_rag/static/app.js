"use strict";
const $ = (id) => document.getElementById(id);
const fmt = (n) => new Intl.NumberFormat("it-IT").format(n);
const state = {
  id: null,
  info: null,
  offset: 0,
  limit: 25,
  q: "",
  generation: 0,
};
const filters = { l1: "l1_id", l2: "l2_id", l3: "l3_id", entity: "entity_id" };
const labels = {
  original: "L4 originale",
  taxonomy: "tassonomia proposta",
  entities: "prodotto / alias",
  supplier: "fornitore",
  identifiers: "identificativo",
};
function el(tag, text, className) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (className) n.className = className;
  return n;
}
function rowLabel(item) {
  const row = /#row=(\d+)/.exec(item.source_ref || "");
  return row
    ? `Riga sorgente ${row[1]}`
    : item.line_id.startsWith("source-")
      ? "Riga importata"
      : `Riga ${item.line_id}`;
}
async function get(url) {
  const r = await fetch(url);
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(
      typeof e.detail === "string"
        ? e.detail
        : `Servizio non disponibile (${r.status})`,
    );
  }
  return r.json();
}
function params() {
  const p = new URLSearchParams({ q: state.q });
  for (const [key, value] of Object.entries(filters))
    if ($(key).value) p.set(value, $(key).value);
  return p;
}
function fillSelect(key, rows, lookup) {
  const select = $(key),
    selected = select.value;
  const first = select.options[0].cloneNode(true);
  select.replaceChildren(first);
  const options = rows
    .map((row) => ({
      id: row.id || "__unassigned__",
      label: row.id ? lookup.get(row.id)?.label || row.id : "Da classificare",
      count: row.count,
    }))
    .sort((a, b) => a.label.localeCompare(b.label, "it"));
  for (const opt of options)
    select.add(new Option(`${opt.label} (${fmt(opt.count)})`, opt.id));
  if (selected && !options.some((o) => o.id === selected))
    select.add(
      new Option(
        `${lookup.get(selected)?.label || "Da classificare"} (0)`,
        selected,
      ),
    );
  select.value = selected;
}
function showDetail(item) {
  const box = $("detail-content");
  box.replaceChildren(
    el("p", `Ordine ${item.order_id} · ${rowLabel(item)}`),
    el("h3", "L4 · Testo originale"),
    el("p", item.description, "description"),
  );
  box.append(
    el("h3", "Provenienza"),
    el("p", item.source_ref || "Non disponibile"),
    el("p", item.supplier || "Fornitore non indicato"),
  );
  if (item.category_links) {
    box.append(el("h3", "Percorsi proposti"));
    for (const node of item.category_links)
      box.append(
        el(
          "p",
          `L${node.level} · ${node.label} — ${node.description || ""}${node.relation === "candidate" ? " (percorso alternativo)" : ""}`,
        ),
      );
    box.append(el("h3", "Evidenze delle attività"));
    const nodes = new Map(item.category_links.map((n) => [n.id, n]));
    for (const path of item.candidate_paths || []) {
      box.append(
        el(
          "p",
          `${nodes.get(path.l2_id)?.label || path.l2_id}: ${path.terms.join(", ")}`,
        ),
      );
      for (const child of path.children)
        box.append(
          el(
            "p",
            `${nodes.get(child.l3_id)?.label || child.l3_id}: ${child.terms.join(", ")}`,
          ),
        );
    }
    if (item.review) box.append(el("p", `Revisione: ${item.review.reason}`));
    else if (!item.candidate_paths?.length)
      box.append(
        el("p", "Nessun termine sufficiente per proporre un’attività."),
      );
  }
  if (item.entities?.length) {
    box.append(el("h3", "Prodotti e tecnologie menzionati"));
    for (const ent of item.entities)
      box.append(
        el(
          "p",
          `${ent.label} · evidenza: “${ent.evidence.alias}” · ${ent.evidence.relation === "literal_mention" ? "menzione nel testo originale" : ent.evidence.relation === "technical_reference" ? "riferimento tecnico contestuale, da verificare" : "famiglia della variante menzionata"}`,
        ),
      );
  }
  $("detail").showModal();
}
function card(item, possible = false) {
  const box = el("article", undefined, "card");
  const head = el("div", undefined, "card-head");
  head.append(
    el("strong", `Ordine ${item.order_id} · ${rowLabel(item)}`),
    el("span", item.supplier || "Fornitore non indicato"),
  );
  box.append(head, el("p", item.description, "description"));
  const tags = el("div", undefined, "tags");
  for (const ent of item.entities || [])
    tags.append(
      el(
        "span",
        ent.label +
          (ent.evidence.relation === "technical_reference"
            ? " · riferimento tecnico"
            : ""),
        "tag",
      ),
    );
  for (const node of (item.category_links || []).filter((n) => n.level > 1))
    tags.append(el("span", `L${node.level} · ${node.label}`, "tag activity"));
  if (!possible && !(item.category_links || []).some((n) => n.level === 2))
    tags.append(el("span", "L2/L3 da classificare", "tag muted"));
  box.append(tags);
  const foot = el("div", undefined, "card-foot");
  const match = (item.match_fields || []).map((k) => labels[k]).join(", ");
  foot.append(
    el(
      "span",
      possible
        ? "Candidato semantico · da verificare"
        : `${item.assignment?.status === "approved" ? "Revisionata" : "Proposta"}${match ? ` · Match: ${match}` : ""}`,
    ),
  );
  const button = el("button", "Apri dettaglio", "text-button");
  button.type = "button";
  button.addEventListener("click", () => showDetail(item));
  foot.append(button);
  box.append(foot);
  return box;
}
async function search() {
  const generation = ++state.generation;
  $("status").className = "";
  $("status").textContent = "Ricerca in corso…";
  $("possible-items").replaceChildren();
  $("semantic-status").textContent = "";
  $("possible").disabled = true;
  $("prev").disabled = $("next").disabled = true;
  const p = params();
  p.set("offset", state.offset);
  p.set("limit", state.limit);
  history.replaceState(null, "", `?${p}`);
  try {
    const data = await get(`/catalogues/${state.id}/search?${p}`);
    if (generation !== state.generation) return;
    const nodes = new Map(state.info.nodes.map((n) => [n.id, n]));
    for (const key of ["l1", "l2", "l3"])
      fillSelect(key, data.facets[key], nodes);
    fillSelect(
      "entity",
      data.facets.entities,
      new Map(state.info.entities.map((e) => [e.id, e])),
    );
    $("result-title").textContent = `${fmt(data.total)} righe corrispondenti`;
    $("page-info").textContent = data.total
      ? `${fmt(state.offset + 1)}–${fmt(Math.min(state.offset + state.limit, data.total))} di ${fmt(data.total)}`
      : "";
    $("status").textContent = data.coverage_note;
    $("items").replaceChildren(...data.items.map((item) => card(item)));
    if (!data.total)
      $("items").append(
        el(
          "p",
          "Nessuna corrispondenza. Prova un alias, modifica i filtri o consulta i candidati semantici.",
          "empty",
        ),
      );
    $("suggestions").replaceChildren();
    for (const suggestion of data.suggestions) {
      const b = el(
        "button",
        `Cerca “${suggestion.query}”`,
        "secondary suggestion",
      );
      b.addEventListener("click", () => {
        $("query").value = state.q = suggestion.query;
        state.offset = 0;
        search();
      });
      $("suggestions").append(b);
    }
    $("prev").disabled = state.offset === 0;
    $("next").disabled = state.offset + state.limit >= data.total;
    $("possible").disabled = !state.q.trim();
  } catch (error) {
    if (generation !== state.generation) return;
    $("status").textContent = error.message;
    $("status").className = "error";
    $("items").replaceChildren();
    $("result-title").textContent = "Ricerca non disponibile";
  }
}
$("search-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!state.id) return;
  state.q = $("query").value.trim();
  state.offset = 0;
  search();
});
for (const key of Object.keys(filters))
  $(key).addEventListener("change", () => {
    if (key === "l1") $("l2").value = $("l3").value = "";
    if (key === "l2") $("l3").value = "";
    state.offset = 0;
    search();
  });
$("reset").addEventListener("click", () => {
  if (!state.id) return;
  for (const key of Object.keys(filters)) $(key).value = "";
  $("query").value = state.q = "";
  state.offset = 0;
  search();
});
$("prev").addEventListener("click", () => {
  state.offset = Math.max(0, state.offset - state.limit);
  search();
});
$("next").addEventListener("click", () => {
  state.offset += state.limit;
  search();
});
$("close-detail").addEventListener("click", () => $("detail").close());
$("possible").addEventListener("click", async () => {
  const generation = state.generation;
  $("possible").disabled = true;
  $("semantic-status").textContent = "Ricerca semantica in corso…";
  try {
    const data = await get(`/catalogues/${state.id}/possible?${params()}`);
    if (generation !== state.generation) return;
    $("possible-items").replaceChildren(
      ...data.items.map((item) => card(item, true)),
    );
    $("semantic-status").textContent =
      `${data.items.length} candidati aggiuntivi. La similarità non è una probabilità di correttezza.`;
  } catch (error) {
    if (generation === state.generation)
      $("semantic-status").textContent = error.message;
  } finally {
    if (generation === state.generation) $("possible").disabled = false;
  }
});
(async () => {
  try {
    const list = await get("/catalogues");
    if (!list.length) {
      $("result-title").textContent = "Il catalogo non è ancora disponibile";
      $("status").textContent =
        "Importa il corpus e genera una versione del catalogo con il comando build-catalogue.";
      return;
    }
    state.id = list[0].id;
    state.info = await get(`/catalogues/${state.id}`);
    for (const [value, label] of [
      [state.info.counts.rows, "righe nel catalogo"],
      [
        state.info.nodes.filter((n) => n.level === 2).length,
        "famiglie proposte",
      ],
      [state.info.entities.length, "prodotti e tecnologie"],
    ]) {
      const box = el("div", undefined, "metric");
      box.append(el("strong", fmt(value)), el("span", label));
      $("metrics").append(box);
    }
    $("version").textContent =
      `${state.id} · Versione proposta · Dati locali · L4 originale`;
    const p = new URLSearchParams(location.search);
    $("query").value = state.q = p.get("q") || "";
    for (const [key, value] of Object.entries(filters))
      if (p.get(value)) {
        $(key).add(new Option(p.get(value), p.get(value)));
        $(key).value = p.get(value);
      }
    state.offset = Math.max(0, Number.parseInt(p.get("offset"), 10) || 0);
    await search();
  } catch (error) {
    $("result-title").textContent = "Catalogo non disponibile";
    $("status").textContent = error.message;
    $("status").className = "error";
  }
})();
