// Tri Photos — interface. Chaque écran est une fonction « vue_<nom> » qui remplit <main id="vue">.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const vue = $("#vue");
const MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"];
const T = encodeURIComponent(window.JETON);

// ------------------------------------------------------------------ outils
async function api(nom, args = {}) {
  const r = await fetch("/api/" + nom, { method: "POST", headers: { "Content-Type": "application/json", "X-Jeton": window.JETON }, body: JSON.stringify(args) });
  const j = await r.json();
  if (!j.ok) { toast(j.erreur || "Erreur"); throw new Error(j.erreur); }
  return j.r;
}
const e = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nb = (n) => (n || 0).toLocaleString("fr-FR");
const go = (o) => (o >= 1e9 ? (o / 1e9).toFixed(1).replace(".", ",") + " Go" : o >= 1e6 ? Math.round(o / 1e6) + " Mo" : Math.max(1, Math.round((o || 0) / 1e3)) + " Ko");
const mini = (id) => `/mini/${id}?t=${T}`;
const visage = (id) => `/visage/${id}?t=${T}`;
function duree(s) { s = Math.round(s || 0); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
function dateLongue(iso) {
  if (!iso) return "Date inconnue";
  const d = new Date(iso);
  const j = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return j.charAt(0).toUpperCase() + j.slice(1) + ", " + d.getHours() + " h " + String(d.getMinutes()).padStart(2, "0");
}
function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 4000);
}
function params() {
  const [, q = ""] = location.hash.split("?");
  return Object.fromEntries(new URLSearchParams(q));
}
const ICONES = {
  dossier: "M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z",
  disque: "M3 6h18v12H3zM7 14h.01M11 14h6",
  quand: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  ou: "M12 21s7-6 7-12a7 7 0 10-14 0c0 6 7 12 7 12z",
  qui: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c1.5-4 4.5-6 8-6s6.5 2 8 6",
  copie: "M8 8h12v12H8zM4 16V4h12",
  ok: "M5 12l5 5L20 7",
  play: "M6 4l14 8-14 8z",
  corbeille: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6",
  annuler: "M9 14L4 9l5-5M4 9h10a6 6 0 010 12h-3",
  gauche: "M15 6l-6 6 6 6",
  droite: "M9 6l6 6-6 6",
  info: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 8v5M12 16h.01",
};
const icone = (n, coul = "currentColor", t = 18) =>
  `<svg width="${t}" height="${t}" viewBox="0 0 24 24" fill="none" stroke="${coul}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONES[n]}"/></svg>`;

function vignette(m, extra = "") {
  const style = m.mini ? `style="background-image:url('${mini(m.id)}')"` : "";
  const video = m.type === "video" ? `<span class="duree"><svg width="9" height="9" viewBox="0 0 24 24" fill="#fff" aria-hidden="true"><path d="${ICONES.play}"/></svg>${m.duree ? duree(m.duree) : "Vidéo"}</span>` : "";
  const sans = m.mini ? "" : " sans";
  return `<button type="button" class="vig${sans} ${extra}" data-id="${m.id}" ${style} aria-label="${e(m.nom)}">${m.mini ? "" : e((m.nom || "").split(".").pop().toUpperCase())}${video}</button>`;
}

// ------------------------------------------------------------------ état global
const S = { etat: null, resume: null, sources: [], options: { meilleur: true, reduites: true, copier: true, rafales: false, visages: true }, suivi: null };

async function rafraichirEtat() {
  S.etat = await api("etat");
  if (S.etat.bibliotheque) {
    S.resume = await api("resume");
    $("#nb-photos").textContent = S.resume.u ? nb(S.resume.u) : "";
    $("#nb-personnes").textContent = S.resume.personnes || "";
    $("#nb-lieux").textContent = S.resume.lieux || "";
    $("#nb-doublons").textContent = S.resume.d ? nb(S.resume.d) : "";
    $("#nb-trier").textContent = S.resume.a_trier ? nb(S.resume.a_trier) : "";
    $("#nb-corbeille").textContent = S.resume.corbeille ? nb(S.resume.corbeille) : "";
    $("#pied").innerHTML = `Photothèque :<br>${e(S.etat.bibliotheque)}<br><button class="lien" id="ouvrir-biblio">Ouvrir le dossier</button><br>Version ${e(S.etat.version)}`;
    $("#ouvrir-biblio").onclick = () => api("ouvrir_bibliotheque");
  }
  return S.etat;
}

// suivi des tâches longues (analyse, rangement) avec la fenêtre de progression
const PHASES = {
  analyser: ["Recherche des photos et vidéos", "Lecture des dates, lieux et visages", "Recherche des doublons", "Recherche des lieux (Internet)", "Regroupement des visages"],
  ranger: ["Rangement dans la photothèque", "Mise de côté des doublons"],
};
function suivre() {
  clearInterval(S.suivi);
  S.suivi = setInterval(async () => {
    const et = await api("etat");
    const t = et.tache || {};
    S.etat = et;
    if (t.tache === "compter") {
      S.etat.comptes = et.comptes;
      majComptes();
    } else if (t.en_cours) {
      afficherProgres(t);
    }
    if (!t.en_cours) {
      clearInterval(S.suivi);
      fermerProgres();
      await rafraichirEtat();
      if (t.erreur) toast("Erreur : " + t.erreur);
      else if (t.tache === "analyser") toast("Analyse terminée.");
      else if (t.tache === "ranger") toast("C'est rangé ! Tout est dans la photothèque.");
      if (t.tache !== "compter") route();
      else majComptes(true);
    }
  }, 700);
}
function afficherProgres(t) {
  let v = $("#voile-progres");
  if (!v) {
    v = document.createElement("div");
    v.className = "voile"; v.id = "voile-progres";
    v.innerHTML = `<div class="boite" role="dialog" aria-label="Progression"><h2 id="p-titre"></h2><div class="etapes" id="p-etapes"></div><div class="progres" id="p-barre"><div></div></div><div class="message" id="p-msg"></div><div style="display:flex;justify-content:space-between;align-items:center"><span class="muted" id="p-nb"></span><button class="btn petit" id="p-stop">Arrêter</button></div></div>`;
    document.body.appendChild(v);
    $("#p-stop").onclick = () => { api("arreter"); $("#p-stop").textContent = "Arrêt en cours…"; };
  }
  $("#p-titre").textContent = t.tache === "ranger" ? "Rangement en cours…" : "Analyse en cours…";
  const ph = PHASES[t.tache] || [t.phase];
  const i = ph.indexOf(t.phase);
  $("#p-etapes").innerHTML = ph.map((p, k) => `<div class="${k < i ? "ok" : k === i ? "encours" : ""}">${k < i ? "✓" : k === i ? "›" : "·"} ${e(p)}</div>`).join("");
  const barre = $("#p-barre");
  barre.classList.toggle("indef", !t.total);
  barre.firstElementChild.style.width = t.total ? (100 * t.fait / t.total) + "%" : "";
  $("#p-msg").textContent = t.message || "";
  $("#p-nb").textContent = t.total ? `${nb(t.fait)} / ${nb(t.total)}` : "";
}
function fermerProgres() { $("#voile-progres")?.remove(); }

// ------------------------------------------------------------------ navigation
async function route() {
  const nom = (location.hash.slice(1).split("?")[0]) || "rassembler";
  document.querySelectorAll("nav.menu a").forEach((a) => a.classList.toggle("actif", a.dataset.vue === nom));
  if (!S.etat.bibliotheque) return vue_accueil();
  const f = { rassembler: vue_rassembler, phototheque: vue_phototheque, rechercher: vue_rechercher, personnes: vue_personnes, lieux: vue_lieux, doublons: vue_doublons, trier: vue_trier, corbeille: vue_corbeille }[nom] || vue_rassembler;
  vue.scrollTop = 0;
  await f();
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ accueil (premier lancement)
async function vue_accueil() {
  const p = await api("bibliotheque_proposee");
  vue.innerHTML = `<div class="accueil">
    <h1>Bienvenue dans Tri Photos</h1>
    <p class="muted" style="font-size:15px;line-height:1.5;margin:0">Tri Photos va rassembler toutes vos photos et vidéos éparpillées dans <b>une seule photothèque</b>, triée par date, par lieu et par personne, sans aucun doublon.<br>Choisissez d'abord où créer cette photothèque (idéalement sur un disque avec assez de place).</p>
    <label for="biblio"><b>Dossier de la photothèque</b></label>
    <div style="display:flex;gap:8px"><input id="biblio" value="${e(p.chemin)}"><button class="btn" id="parcourir">Parcourir…</button></div>
    <button class="btn principal" id="valider">Créer ma photothèque</button></div>`;
  $("#parcourir").onclick = async () => { const r = await api("choisir_dossier"); if (r.chemin) $("#biblio").value = r.chemin; };
  $("#valider").onclick = async () => { await api("definir_bibliotheque", { chemin: $("#biblio").value }); await rafraichirEtat(); location.hash = "#rassembler"; route(); };
}

// ------------------------------------------------------------------ Rassembler
async function chargerSources() {
  if (S.sources.length) return;
  const reg = await api("reglages");
  const sugg = await api("sources_suggerees");
  const avant = reg.sources || [];
  const vus = new Set(avant.map((s) => s.chemin));
  S.sources = [...avant.map((s) => ({ ...s, coche: true })), ...sugg.filter((s) => !vus.has(s.chemin)).map((s) => ({ ...s, coche: !avant.length }))];
  if (reg.options) Object.assign(S.options, reg.options);
}
const cochees = () => S.sources.filter((s) => s.coche).map(({ nom, chemin }) => ({ nom, chemin }));

function majComptes(fini) {
  const c = S.etat.comptes || {};
  S.sources.forEach((s, i) => {
    const el = $(`#compte-${i}`);
    if (el) el.textContent = c[s.chemin] !== undefined ? nb(c[s.chemin]) : "…";
  });
  const st = $("#etat-analyse");
  if (st && fini) st.textContent = "Recherche terminée";
}

async function vue_rassembler() {
  await chargerSources();
  const r = S.resume || {};
  const analyse = r.n > 0;
  const aRanger = r.a_ranger || 0;
  const bouton = aRanger ? `Rassembler ${nb(aRanger)} fichiers` : "Analyser";
  const ex = r.exemple;
  const opt = (cle, titre, desc) => `<label class="option"><input type="checkbox" data-opt="${cle}" ${S.options[cle] ? "checked" : ""}><span><b>${titre}</b><small>${desc}</small></span></label>`;
  vue.innerHTML = `
  <header class="entete">
    <div><h1>Rassembler mes photos et vidéos</h1>
    <p>Tri Photos fouille tous vos dossiers, disques et clés USB, puis regroupe tout dans une seule photothèque, sans aucun doublon.</p></div>
    <div style="display:flex;flex-direction:column;align-items:flex-end;gap:6px">
      <button class="btn principal" id="action">${bouton}</button>
      ${aRanger ? `<button class="lien" id="reanalyser">Analyser à nouveau</button>` : ""}
    </div>
  </header>
  <div class="grille2">
    <section class="carte" aria-label="Emplacements">
      <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:8px"><h2>Où chercher</h2><span id="etat-analyse" style="font-size:12px;color:var(--vert);font-weight:600">${analyse ? "Analyse terminée" : ""}</span></div>
      <div id="sources">${S.sources.map((s, i) => `
        <label class="source"><input type="checkbox" data-src="${i}" ${s.coche ? "checked" : ""}>
          <span class="pastille" style="background:${s.genre === "disque" ? "#FEF3C7" : "#DBEAFE"}">${icone(s.genre === "disque" ? "disque" : "dossier", s.genre === "disque" ? "#B45309" : "#1D4ED8")}</span>
          <span class="txt"><b>${e(s.nom)}</b><small>${e(s.chemin)}</small></span>
          <span class="compte" id="compte-${i}">…</span>
          ${s.perso ? `<button class="retirer" data-retirer="${i}" aria-label="Retirer">×</button>` : ""}
        </label>`).join("")}</div>
      <button class="btn pointille" id="ajouter" style="margin-top:10px">+ Ajouter un disque ou un dossier</button>
    </section>
    <div class="colonne">
      ${analyse ? `<section class="bilan" aria-label="Résultat">
        <div><div class="n">${nb(r.n)}</div><div class="l">fichiers trouvés</div></div>
        <div><div class="n" style="color:#FCA5A5">${nb(r.d)}</div><div class="l">doublons</div></div>
        <div><div class="n" style="color:#86EFAC">${nb(r.u)}</div><div class="l">fichiers uniques</div></div>
        <div class="bas">${icone("ok", "#86EFAC", 16)} ${go(r.octets)} libérés · ${nb(r.photos)} photo${r.photos > 1 ? "s" : ""} · ${nb(r.videos)} vidéo${r.videos > 1 ? "s" : ""}${r.a1 ? ` · de ${r.a1} à ${r.a2}` : ""}</div>
      </section>` : `<section class="bilan vide"><b style="color:#fff;font-size:16px">Prêt à analyser</b><br>Cochez les emplacements à fouiller puis cliquez sur « Analyser ». Rien n'est déplacé à cette étape : vous verrez d'abord le bilan.</section>`}
      <section class="carte" aria-label="Options">
        <h2 style="margin-bottom:6px">Doublons et options</h2>
        ${opt("meilleur", "Garder la meilleure version", "La plus grande, avec date et GPS.")}
        ${opt("reduites", "Repérer les copies réduites", "Photos renvoyées par WhatsApp ou e-mail.")}
        ${opt("copier", "Ne rien effacer", S.options.copier ? "Vos fichiers d'origine restent en place, tout est copié." : "Les fichiers sont déplacés ; les doublons vont dans « Doublons ».")}
        ${opt("rafales", "Regrouper les rafales", "Vous choisissez la meilleure de chaque série.")}
        ${opt("visages", "Reconnaître les visages", "Sur cet ordinateur uniquement, rien n'est envoyé.")}
      </section>
      ${ex ? `<section class="carte exemple" aria-label="Exemple de doublons">
        <div class="garde">${vignette(ex.garde).replace("<button", "<div").replace("</button>", "</div>")}<b style="color:var(--vert)">Gardée · ${ex.garde.largeur || "?"}×${ex.garde.hauteur || "?"}</b><small>${e(ex.garde.source)}</small></div>
        ${ex.doublons.slice(0, 2).map((d) => `<div class="double">${vignette(d).replace("<button", "<div").replace("</button>", "</div>")}<b style="color:var(--rouge)">Doublon · ${d.raison === "reduite" ? "réduite " + (d.largeur || "") + "×" + (d.hauteur || "") : "identique"}</b><small>${e(d.source)}</small></div>`).join("")}
      </section>` : ""}
    </div>
  </div>`;
  majComptes();
  vue.querySelectorAll("[data-src]").forEach((c) => (c.onchange = () => { S.sources[c.dataset.src].coche = c.checked; }));
  vue.querySelectorAll("[data-opt]").forEach((c) => (c.onchange = () => { S.options[c.dataset.opt] = c.checked; if (c.dataset.opt === "copier") vue_rassembler(); }));
  vue.querySelectorAll("[data-retirer]").forEach((b) => (b.onclick = (ev) => { ev.preventDefault(); S.sources.splice(+b.dataset.retirer, 1); vue_rassembler(); }));
  $("#ajouter").onclick = async () => {
    let r = await api("choisir_dossier");
    let chemin = r.chemin;
    if (!chemin && r.manuel) chemin = prompt("Chemin du dossier ou du disque à ajouter :");
    if (!chemin) return;
    const s = await api("ajouter_source", { chemin });
    S.sources.push({ ...s, coche: true, perso: true });
    await vue_rassembler();
    compterSources();
  };
  $("#action").onclick = async () => {
    if (!cochees().length) return toast("Cochez au moins un emplacement.");
    if (aRanger) {
      if (!S.options.copier && !confirm(`Les fichiers vont être DÉPLACÉS dans la photothèque et les doublons mis de côté dans « Doublons ». Continuer ?`)) return;
      await api("ranger", { options: S.options });
    } else {
      await api("analyser", { sources: cochees(), options: S.options });
    }
    afficherProgres({ tache: aRanger ? "ranger" : "analyser", phase: "" });
    suivre();
  };
  $("#reanalyser")?.addEventListener("click", async () => {
    await api("analyser", { sources: cochees(), options: S.options });
    afficherProgres({ tache: "analyser", phase: "" });
    suivre();
  });
  if (!Object.keys(S.etat.comptes || {}).length) compterSources();
}
async function compterSources() {
  const ch = S.sources.map((s) => s.chemin);
  const r = await api("compter", { sources: ch });
  if (r.ok) suivre();
}

// ------------------------------------------------------------------ Photothèque
async function vue_phototheque() {
  let page = 0, items = [];
  vue.innerHTML = `<header class="entete"><div><h1>Photothèque</h1><p>${nb(S.resume.u)} photos et vidéos, des plus récentes aux plus anciennes.</p></div></header><div id="liste"></div><div style="text-align:center"><button class="btn" id="plus" hidden>Voir plus</button></div>`;
  if (!S.resume.u) { $("#liste").innerHTML = `<div class="vide"><b>Votre photothèque est vide</b>Allez dans « Rassembler » pour retrouver vos photos.</div>`; return; }
  async function charger() {
    const r = await api("photos", { page, par_page: 240 });
    items = items.concat(r.items);
    const groupes = {};
    items.forEach((m) => { const k = (m.date || "").slice(0, 7); (groupes[k] = groupes[k] || []).push(m); });
    $("#liste").innerHTML = Object.entries(groupes).map(([k, g]) => {
      const [a, mo] = k.split("-");
      const lieux = [...new Set(g.map((m) => m.lieu).filter(Boolean))].slice(0, 3).join(" · ");
      return `<h2 class="mois-titre">${MOIS[+mo - 1] || ""} ${a} <span>· ${g.length}${lieux ? " · " + e(lieux) : ""}</span></h2><div class="grille-photos" style="margin-top:10px">${g.map((m) => vignette(m)).join("")}</div>`;
    }).join("");
    $("#plus").hidden = items.length >= r.total;
    $("#liste").onclick = (ev) => { const b = ev.target.closest(".vig"); if (b) ouvrirFiche(+b.dataset.id); };
  }
  $("#plus").onclick = () => { page++; charger(); };
  await charger();
}

// ------------------------------------------------------------------ Rechercher
async function vue_rechercher() {
  const p = params();
  const filtres = { personne: p.personne ? +p.personne : null, lieu: p.lieu || null, annee: p.annee || null, mois: null, type: null };
  vue.innerHTML = `
    <label class="barre"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>
      <input id="q" placeholder="Ex. : Léa à Marseille en 2024, vidéos de juillet…" aria-label="Rechercher" value="${e(p.q || "")}"><span class="muted" id="total"></span></label>
    <div class="puces" id="puces"></div>
    <div class="recherche"><section class="resultats"><div class="grille-photos" id="res"></div><div style="text-align:center;margin-top:12px"><button class="btn" id="plus" hidden>Voir plus</button></div></section>
    <aside class="carte fiche" id="fiche"><div class="vide" style="padding:30px 10px"><b>Cliquez sur une photo</b>pour savoir quand, où et avec qui elle a été prise, et où elle est rangée.</div></aside></div>`;
  let page = 0, items = [], minuteur;
  async function chercher(reset = true) {
    if (reset) { page = 0; items = []; }
    const r = await api("photos", { q: $("#q").value, ...filtres, page, par_page: 120 });
    items = items.concat(r.items);
    $("#total").textContent = nb(r.total) + " résultat" + (r.total > 1 ? "s" : "");
    $("#puces").innerHTML = r.puces.map((c) => `<button class="puce p-${c.cle}" data-cle="${c.cle}">${e(c.texte)}${c.cle !== "mot" ? "  ×" : ""}</button>`).join("");
    $("#res").innerHTML = items.length ? items.map((m) => vignette(m)).join("") : `<div class="vide" style="grid-column:1/-1"><b>Aucun résultat</b>Essayez un prénom, une ville, une année ou un mois.</div>`;
    $("#plus").hidden = items.length >= r.total;
    if (reset && items.length) ficheDans($("#fiche"), items[0].id);
  }
  $("#q").oninput = () => { clearTimeout(minuteur); minuteur = setTimeout(() => { Object.keys(filtres).forEach((k) => (filtres[k] = null)); chercher(); }, 300); };
  $("#puces").onclick = (ev) => {
    const b = ev.target.closest(".puce"); if (!b) return;
    const k = b.dataset.cle;
    if (k === "mot") return;
    filtres[k] = null;
    $("#q").value = ""; // la recherche texte est remplacée par les filtres restants
    chercher();
  };
  $("#res").onclick = (ev) => { const b = ev.target.closest(".vig"); if (b) ficheDans($("#fiche"), +b.dataset.id); };
  $("#plus").onclick = () => { page++; chercher(false); };
  await chercher();
}

// ------------------------------------------------------------------ fiche d'une photo
function fait(ic, coul, fond, k, v) {
  return `<div class="fait"><span class="pastille" style="background:${fond}">${icone(ic, coul, 15)}</span><span style="flex:1;min-width:0;display:flex;flex-direction:column"><span class="k">${k}</span><span class="v">${v}</span></span></div>`;
}
async function ficheDans(el, id) {
  document.querySelectorAll(".vig.choisie").forEach((v) => v.classList.remove("choisie"));
  document.querySelector(`.vig[data-id="${id}"]`)?.classList.add("choisie");
  const m = await api("fiche", { id });
  const qui = m.personnes.length
    ? m.personnes.map((p) => p.nom ? `<a href="#rechercher?personne=${p.id}">${e(p.nom)}</a>` : `<a href="#personnes">Inconnu (à nommer)</a>`).join(", ")
    : m.type === "video" ? "Non analysé pour les vidéos" : "Personne reconnue";
  const venait = `${e(m.source || "")}<br><span class="muted">${e(m.origine)}</span>` +
    (m.copies.length ? `<br><b>${m.copies.length} copie${m.copies.length > 1 ? "s" : ""} retirée${m.copies.length > 1 ? "s" : ""}</b> : ${m.copies.map((c) => e(c.source || c.origine)).join(", ")}` : "");
  el.innerHTML = `
    <div class="apercu" style="background-image:url('${m.miniature ? mini(m.id) : ""}')"></div>
    <div style="font-size:15px;font-weight:600;overflow-wrap:anywhere">${e(m.nom)} <span class="muted" style="font-weight:400;font-size:13px">· ${go(m.taille)}${m.largeur ? " · " + m.largeur + "×" + m.hauteur : ""}${m.type === "video" && m.duree ? " · " + duree(m.duree) : ""}</span></div>
    ${fait("quand", "#15803D", "#DCFCE7", "Quand", e(dateLongue(m.date)) + (m.date_src === "fichier" ? ` <span class="muted">(date du fichier)</span>` : ""))}
    ${fait("ou", "#B45309", "#FEF3C7", "Où", m.lieu ? e(m.lieu) : m.lat != null ? `${m.lat.toFixed(4)}, ${m.lon.toFixed(4)}` : `<span class="muted">Pas de position GPS</span>`)}
    ${fait("qui", "#1D4ED8", "#DBEAFE", "Qui", qui)}
    ${fait("dossier", "#374151", "#F3F4F6", "Rangée dans", m.rangee ? "Photothèque › " + e((m.range_dans || "").split(/[\\/]/).join(" › ")) : `<span class="muted">Pas encore rangée (cliquez sur « Rassembler »)</span>`)}
    ${fait("copie", "#B91C1C", "#FEE2E2", "Venait de", venait)}
    ${m.appareil ? `<div class="muted" style="font-size:12px">Appareil : ${e(m.appareil)}</div>` : ""}
    <div class="boutons"><button class="btn principal" id="f-ouvrir">Ouvrir</button><button class="btn" id="f-dossier">Afficher dans le dossier</button></div>
    ${m.lat != null ? `<button class="lien" id="f-carte" style="text-align:left">Voir sur la carte</button>` : ""}`;
  $("#f-ouvrir", el).onclick = () => api("ouvrir", { id, montrer: false });
  $("#f-dossier", el).onclick = () => api("ouvrir", { id, montrer: true });
  $("#f-carte", el)?.addEventListener("click", () => { fermerFiche(); location.hash = `#lieux?lat=${m.lat}&lon=${m.lon}`; });
}
function ouvrirFiche(id) {
  const v = document.createElement("div");
  v.className = "voile"; v.id = "voile-fiche";
  v.innerHTML = `<div class="boite" style="width:440px;max-height:calc(100% - 40px);overflow:auto" role="dialog" aria-label="Fiche"><div style="display:flex;justify-content:flex-end"><button class="btn petit" id="fermer">Fermer</button></div><div class="fiche" id="fiche-modale" style="width:auto;position:static"></div></div>`;
  document.body.appendChild(v);
  v.onclick = (ev) => { if (ev.target === v) fermerFiche(); };
  $("#fermer").onclick = fermerFiche;
  ficheDans($("#fiche-modale"), id);
}
function fermerFiche() { $("#voile-fiche")?.remove(); }
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") fermerFiche(); });

// ------------------------------------------------------------------ Personnes
async function vue_personnes() {
  const ps = await api("personnes");
  const sansNom = ps.filter((p) => !p.nom);
  const avecNom = ps.filter((p) => p.nom);
  vue.innerHTML = `<header class="entete"><div><h1>Personnes</h1><p>${avecNom.length} personne${avecNom.length > 1 ? "s" : ""} nommée${avecNom.length > 1 ? "s" : ""}${sansNom.length ? ` · ${sansNom.length} visage${sansNom.length > 1 ? "s" : ""} à nommer` : ""}. Chaque personne nommée a aussi son dossier dans « Photothèque › Personnes ».</p></div></header>
    ${!ps.length ? `<div class="vide"><b>Aucun visage pour l'instant</b>Lancez une analyse dans « Rassembler » avec l'option « Reconnaître les visages ».</div>` : ""}
    ${avecNom.length ? `<section class="personnes">${avecNom.map((p) => `<button type="button" class="personne" data-id="${p.id}"><span class="avatar" style="background-image:url('${visage(p.couverture)}')"></span><b>${e(p.nom)}</b><small>${nb(p.nb)} photos</small></button>`).join("")}</section>` : ""}
    ${sansNom.length ? `<section class="qui"><div style="flex:1"><b>Qui est-ce ?</b> Donnez un nom à ces visages. Si deux visages sont la même personne, donnez-leur le même nom : ils seront réunis.</div></section>
      <section class="a-nommer">${sansNom.map((p) => `<div class="carte"><button type="button" class="avatar" data-voir="${p.id}" style="background-image:url('${visage(p.couverture)}');border:0" aria-label="Voir ses photos"></button>
        <div style="flex:1;min-width:0;display:flex;flex-direction:column;gap:6px"><input placeholder="Nom (${nb(p.nb)} photos)" data-nommer="${p.id}" list="noms" aria-label="Nom"><button class="lien" style="text-align:left;font-size:12px;color:var(--texte-3)" data-pas="${p.id}">Ce n'est pas un visage</button></div></div>`).join("")}</section>
      <datalist id="noms">${avecNom.map((p) => `<option value="${e(p.nom)}">`).join("")}</datalist>` : ""}`;
  vue.querySelectorAll(".personne").forEach((b) => (b.onclick = () => (location.hash = "#rechercher?personne=" + b.dataset.id)));
  vue.querySelectorAll("[data-voir]").forEach((b) => (b.onclick = () => (location.hash = "#rechercher?personne=" + b.dataset.voir)));
  vue.querySelectorAll("[data-nommer]").forEach((i) => (i.onkeydown = async (ev) => {
    if (ev.key !== "Enter" || !i.value.trim()) return;
    await api("nommer", { id: +i.dataset.nommer, nom: i.value });
    toast(`C'est noté : ${i.value.trim()}`);
    await rafraichirEtat(); vue_personnes();
  }));
  vue.querySelectorAll("[data-nommer]").forEach((i) => (i.onchange = () => i.onkeydown({ key: "Enter" })));
  vue.querySelectorAll("[data-pas]").forEach((b) => (b.onclick = async () => { await api("pas_une_personne", { id: +b.dataset.pas }); vue_personnes(); }));
}

// ------------------------------------------------------------------ Lieux
async function vue_lieux() {
  const ls = await api("lieux");
  const p = params();
  vue.innerHTML = `<header class="entete"><div><h1>Lieux</h1><p>${ls.length} lieu${ls.length > 1 ? "x" : ""} trouvé${ls.length > 1 ? "s" : ""} grâce au GPS des photos. Cliquez sur un lieu pour voir ses photos.</p></div></header>
    <div id="carte"></div>
    <section class="liste-lieux">${ls.map((l) => `<button type="button" data-lieu="${e(l.ville || l.pays || l.lieu)}"><span class="vig" style="background-image:url('${mini(l.id)}')"></span><span style="flex:1;min-width:0"><b>${e(l.lieu)}</b><br><span class="muted">${nb(l.n)} photos · ${moisCourt(l.debut)}${l.fin !== l.debut ? " – " + moisCourt(l.fin) : ""}</span></span></button>`).join("")}</section>`;
  vue.querySelectorAll("[data-lieu]").forEach((b) => (b.onclick = () => (location.hash = "#rechercher?lieu=" + encodeURIComponent(b.dataset.lieu))));
  if (!window.L) return;
  const carte = L.map("carte", { worldCopyJump: true }).setView([46.6, 2.4], 5);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: "© OpenStreetMap" }).addTo(carte);
  const pts = [];
  ls.forEach((l) => {
    if (l.lat == null) return;
    pts.push([l.lat, l.lon]);
    L.marker([l.lat, l.lon], { icon: L.divIcon({ className: "", html: `<span class="bulle-carte">${e(l.ville || l.lieu)} · ${nb(l.n)}</span>`, iconSize: [0, 0] }) })
      .addTo(carte).on("click", () => (location.hash = "#rechercher?lieu=" + encodeURIComponent(l.ville || l.pays || l.lieu)));
  });
  if (p.lat) carte.setView([+p.lat, +p.lon], 13);
  else if (pts.length) carte.fitBounds(pts, { padding: [40, 40], maxZoom: 10 });
}
function moisCourt(k) { if (!k) return ""; const [a, m] = k.split("-"); return MOIS[+m - 1].slice(0, 4).toLowerCase() + ". " + a; }

// ------------------------------------------------------------------ Doublons
async function vue_doublons() {
  const d = await api("doublons");
  const carteDbl = (m, garde) => `<div>${vignette(m)}<b style="color:${garde ? "var(--vert)" : "var(--rouge)"}">${garde ? "Gardée" : m.raison === "reduite" ? "Copie réduite" : m.raison === "rafale" ? "Rafale" : "Identique"}${m.largeur ? " · " + m.largeur + "×" + m.hauteur : ""}</b><small class="muted" style="overflow-wrap:anywhere">${e(m.origine)}</small></div>`;
  vue.innerHTML = `<header class="entete"><div><h1>Doublons</h1><p>${nb(d.total)} doublons repérés (${go(d.octets)}). Pour chaque photo, seule la meilleure version est rangée dans la photothèque.</p></div>
      <div style="display:flex;gap:8px">${d.mis_de_cote ? `<button class="btn danger" id="vider">Supprimer les ${nb(d.mis_de_cote)} doublons mis de côté (${go(d.octets_cote)})</button>` : ""}</div></header>
    ${d.rafales.length ? `<section class="carte"><h2>Rafales à trier</h2><p class="muted" style="margin:4px 0 12px">Cliquez sur la meilleure photo de chaque série : les autres seront mises de côté.</p>
      ${d.rafales.map((g) => `<div class="groupe" style="margin-bottom:14px">${g.map((m) => `<div><button type="button" class="vig" data-rafale="${m.rafale}" data-id="${m.id}" style="background-image:url('${mini(m.id)}');border:0;height:100px" aria-label="Garder ${e(m.nom)}"></button><small class="muted">${e(m.nom)}</small></div>`).join("")}</div>`).join("")}</section>` : ""}
    ${d.groupes.length ? d.groupes.map((g) => `<section class="carte"><div class="groupe">${carteDbl(g.garde, true)}${g.doublons.map((m) => carteDbl(m, false)).join("")}</div></section>`).join("")
      : `<div class="vide"><b>Aucun doublon</b>Les doublons apparaîtront ici après une analyse.</div>`}`;
  $("#vider")?.addEventListener("click", async () => {
    if (!(await confirmerDefinitif({ titre: `Supprimer définitivement ${nb(d.mis_de_cote)} doublons ?`,
      texte: `Les doublons du dossier « Doublons » (${go(d.octets_cote)}) vont être effacés. Les meilleures versions restent dans la photothèque. <strong>Après, vous ne pourrez plus jamais les récupérer.</strong>`, secondes: 10 }))) return;
    const r = await api("vider_doublons"); toast(`${nb(r.supprimes)} doublons supprimés.`); await rafraichirEtat(); vue_doublons();
  });
  vue.querySelectorAll("[data-rafale]").forEach((b) => (b.onclick = async () => { await api("garder_rafale", { rafale: +b.dataset.rafale, id: +b.dataset.id }); toast("Meilleure photo gardée."); await rafraichirEtat(); vue_doublons(); }));
  vue.querySelectorAll(".groupe .vig:not([data-rafale])").forEach((b) => (b.onclick = () => ouvrirFiche(+b.dataset.id)));
}

// ------------------------------------------------------------------ confirmation avec compte à rebours
// Pour toute suppression définitive : le bouton rouge ne s'active qu'à la fin du compte à rebours.
function confirmerDefinitif({ titre, texte, secondes = 10 }) {
  return new Promise((fin) => {
    const v = document.createElement("div");
    v.className = "voile"; v.id = "voile-confirmer";
    const C = 2 * Math.PI * 15;
    v.innerHTML = `<div class="boite confirmer" role="alertdialog" aria-labelledby="c-titre">
      <div class="danger-icone"><svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#DC2626" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 3l10 18H2zM12 10v5M12 18h.01"/></svg></div>
      <h2 id="c-titre">${e(titre)}</h2>
      <p class="c-texte">${texte}</p>
      <p class="muted" style="margin:0;font-size:13px">Prenez quelques secondes pour y réfléchir : le bouton s'active à la fin du compte à rebours.</p>
      <div class="c-boutons"><button class="btn principal" id="c-non">Annuler</button>
        <button class="btn-definitif" id="c-oui" disabled><svg width="30" height="30" viewBox="0 0 36 36" aria-hidden="true" id="c-anneau"><circle cx="18" cy="18" r="15" fill="none" stroke="#FECACA" stroke-width="4"/><circle id="c-arc" cx="18" cy="18" r="15" fill="none" stroke="#DC2626" stroke-width="4" stroke-linecap="round" transform="rotate(-90 18 18)" stroke-dasharray="${C} ${C}"/><text id="c-n" x="18" y="23" text-anchor="middle" font-size="14" font-weight="700" fill="#B91C1C">${secondes}</text></svg>Supprimer définitivement</button></div></div>`;
    document.body.appendChild(v);
    $("#c-non").focus();
    let n = secondes;
    const t = setInterval(() => {
      n--;
      $("#c-n").textContent = n;
      $("#c-arc").setAttribute("stroke-dasharray", `${(C * n) / secondes} ${C}`);
      if (n <= 0) { clearInterval(t); $("#c-anneau").remove(); $("#c-oui").disabled = false; }
    }, 1000);
    const fermer = (rep) => { clearInterval(t); v.remove(); document.removeEventListener("keydown", echap, true); fin(rep); };
    const echap = (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); fermer(false); } };
    document.addEventListener("keydown", echap, true);
    $("#c-non").onclick = () => fermer(false);
    $("#c-oui").onclick = () => fermer(true);
  });
}

// ------------------------------------------------------------------ Trier (tri manuel Garder / Supprimer)
const TR = { items: [], i: 0, histo: [], filtre: "", total: 0, tous: 0, faits: 0 };

async function chargerTri() {
  const f = TR.filtre;
  const args = f === "video" || f === "photo" ? { type: f } : f ? { mois: f } : {};
  const r = await api("a_trier", args);
  Object.assign(TR, { items: r.items, i: 0, total: r.total, tous: r.tous, faits: r.faits });
}

async function vue_trier() {
  const mois = await api("mois_a_trier");
  await chargerTri();
  vue.innerHTML = `
  <header class="tri-entete">
    <h1>Trier</h1>
    <select id="t-filtre" aria-label="Quoi trier">
      <option value="">Tout (${nb(mois.reduce((a, m) => a + m.reste, 0))} à trier)</option>
      <option value="photo">Photos uniquement</option><option value="video">Vidéos uniquement</option>
      ${mois.filter((m) => m.reste).map((m) => { const [a, mo] = m.mois.split("-"); return `<option value="${m.mois}">${MOIS[+mo - 1]} ${a} (${m.reste})</option>`; }).join("")}
    </select>
    <div class="tri-progres"><div class="progres"><div id="t-barre"></div></div><span id="t-compte"></span></div>
    <a href="#corbeille" class="tri-corbeille">${icone("corbeille", "currentColor", 16)}Corbeille · <span id="t-nbcorb">${nb(S.resume.corbeille)}</span></a>
  </header>
  <section class="visionneuse" id="t-vis" aria-label="Photo à trier"></section>
  <section class="tri-suivantes" id="t-suiv" aria-label="Ensuite"></section>
  <section class="tri-boutons" aria-label="Décision">
    <button class="tri-supprimer" id="t-sup">${icone("corbeille", "#fff", 24)}Supprimer<kbd>←</kbd></button>
    <button class="tri-annuler" id="t-ann" disabled>${icone("annuler", "currentColor", 20)}Annuler</button>
    <button class="tri-garder" id="t-gar">${icone("ok", "#fff", 24)}Garder<kbd>→</kbd></button>
  </section>`;
  $("#t-filtre").value = TR.filtre;
  $("#t-filtre").onchange = async () => { TR.filtre = $("#t-filtre").value; TR.histo = []; await chargerTri(); afficherTri(); };
  $("#t-sup").onclick = () => decider("supprimer");
  $("#t-gar").onclick = () => decider("garder");
  $("#t-ann").onclick = annulerTri;
  afficherTri();
}

function afficherTri() {
  const vis = $("#t-vis");
  if (!vis) return;
  const m = TR.items[TR.i];
  const fait = TR.faits, tous = TR.tous || 1;
  $("#t-barre").style.width = (100 * fait / tous) + "%";
  $("#t-compte").innerHTML = `<b>${nb(fait)}</b> / ${nb(TR.tous)} · encore ${nb(Math.max(0, TR.total - TR.i))}`;
  $("#t-ann").disabled = !TR.histo.length;
  $("#t-sup").disabled = $("#t-gar").disabled = !m;
  if (!m) {
    vis.innerHTML = `<div class="tri-fini">${icone("ok", "#86EFAC", 48)}<b>Tout est trié !</b><span>Il ne reste rien à trier ${TR.filtre ? "dans cette sélection" : ""}.</span>
      <a href="#corbeille" class="btn">Voir la corbeille</a></div>`;
    $("#t-suiv").innerHTML = "";
    return;
  }
  const media = m.type === "video"
    ? `<video id="t-media" class="tri-media" src="/video/${m.id}?t=${T}" controls autoplay playsinline poster="${m.mini ? mini(m.id) : ""}"></video>`
    : `<img id="t-media" class="tri-media" src="/image/${m.id}?t=${T}" alt="${e(m.nom)}" draggable="false">`;
  const puces = [dateLongue(m.date), m.lieu, m.personnes.join(", ")].filter(Boolean).map((x) => `<span>${e(x)}</span>`).join("");
  vis.innerHTML = `${media}
    <div class="tri-indice g">${icone("gauche", "currentColor", 28)}Glisser</div><div class="tri-indice d">${icone("droite", "currentColor", 28)}Glisser</div>
    <div class="tri-tampon sup">SUPPRIMER</div><div class="tri-tampon gar">GARDER</div>
    <div class="tri-infos">${puces}<span class="vide-flex"></span><em>${e(m.nom)} · ${go(m.taille)}${m.type === "video" ? ` · <button class="lien vitesse" id="t-vitesse">Vitesse ×2</button>` : ""}</em></div>`;
  const el = $("#t-media");
  if (m.type === "video") {
    el.onerror = () => { el.outerHTML = `<div class="tri-media video-ko" style="background-image:url('${mini(m.id)}')"><button class="btn" id="t-lecteur">Ouvrir dans le lecteur vidéo</button></div>`; $("#t-lecteur").onclick = () => api("ouvrir", { id: m.id, montrer: false }); };
    $("#t-vitesse").onclick = () => { const v = $("#t-media"); if (v?.tagName === "VIDEO") { v.playbackRate = v.playbackRate === 2 ? 1 : 2; $("#t-vitesse").textContent = v.playbackRate === 2 ? "Vitesse normale" : "Vitesse ×2"; } };
  } else {
    el.onerror = () => { el.outerHTML = `<div class="tri-media video-ko" style="background-image:url('${mini(m.id)}')"></div>`; };
  }
  glisser(vis);
  // photos suivantes + préchargement
  const suiv = TR.items.slice(TR.i + 1, TR.i + 11);
  $("#t-suiv").innerHTML = `<span class="muted">Ensuite</span>` + suiv.map((x) => `<div class="vig" style="background-image:url('${mini(x.id)}')">${x.type === "video" ? `<span class="duree">${duree(x.duree)}</span>` : ""}</div>`).join("");
  suiv.slice(0, 2).forEach((x) => { if (x.type === "photo") new Image().src = `/image/${x.id}?t=${T}`; });
}

let triOccupe = false;
async function decider(action, deja) {
  const m = TR.items[TR.i];
  if (!m || triOccupe) return;
  triOccupe = true;
  const media = $("#t-media");
  if (media?.tagName === "VIDEO") media.pause();
  if (!deja) await animerSortie(action === "garder" ? 1 : -1);
  try {
    await api(action, { id: m.id });
    TR.histo.push({ id: m.id, action, i: TR.i });
    TR.faits += action === "garder" ? 1 : 0;
    if (action === "supprimer") { TR.tous--; S.resume.corbeille++; $("#t-nbcorb").textContent = nb(S.resume.corbeille); $("#nb-corbeille").textContent = nb(S.resume.corbeille); }
    TR.i++;
    if (TR.i >= TR.items.length && TR.total > TR.items.length) { await chargerTri(); }
    $("#nb-trier").textContent = nb(Math.max(0, (S.resume.a_trier = (S.resume.a_trier || 1) - 1)));
  } finally { triOccupe = false; afficherTri(); }
}

async function annulerTri() {
  const h = TR.histo.pop();
  if (!h) return;
  await api("annuler", { id: h.id });
  if (h.action === "supprimer") { TR.tous++; S.resume.corbeille--; $("#nb-corbeille").textContent = S.resume.corbeille ? nb(S.resume.corbeille) : ""; $("#t-nbcorb").textContent = nb(S.resume.corbeille); }
  else TR.faits--;
  S.resume.a_trier++;
  $("#nb-trier").textContent = nb(S.resume.a_trier);
  // on remet le fichier juste devant
  const idx = TR.items.findIndex((x) => x.id === h.id);
  if (idx >= 0 && idx < TR.i) TR.i = idx; else await chargerTri();
  afficherTri();
  toast("Décision annulée.");
}

function animerSortie(sens) {
  return new Promise((ok) => {
    const el = $("#t-media");
    if (!el) return ok();
    $(`.tri-tampon.${sens > 0 ? "gar" : "sup"}`)?.classList.add("visible");
    el.style.transition = "transform .22s ease-in, opacity .22s ease-in";
    el.style.transform = `translateX(${sens * 120}%) rotate(${sens * 12}deg)`;
    el.style.opacity = "0";
    setTimeout(ok, 220);
  });
}

// glisser la photo à gauche (supprimer) ou à droite (garder)
function glisser(vis) {
  const el = $("#t-media");
  if (!el || el.tagName === "VIDEO") return; // sur une vidéo, la souris sert aux commandes de lecture
  let x0 = null, dx = 0;
  el.onpointerdown = (ev) => { x0 = ev.clientX; dx = 0; el.setPointerCapture(ev.pointerId); el.style.transition = "none"; };
  el.onpointermove = (ev) => {
    if (x0 === null) return;
    dx = ev.clientX - x0;
    el.style.transform = `translateX(${dx}px) rotate(${dx / 30}deg)`;
    $(".tri-tampon.gar").style.opacity = Math.max(0, Math.min(1, dx / 120));
    $(".tri-tampon.sup").style.opacity = Math.max(0, Math.min(1, -dx / 120));
  };
  el.onpointerup = async () => {
    if (x0 === null) return;
    x0 = null;
    if (Math.abs(dx) > 120) {
      el.style.transition = "transform .18s ease-in, opacity .18s";
      el.style.transform = `translateX(${Math.sign(dx) * 120}%) rotate(${Math.sign(dx) * 12}deg)`;
      el.style.opacity = "0";
      setTimeout(() => decider(dx > 0 ? "garder" : "supprimer", true), 180);
    } else {
      el.style.transition = "transform .2s";
      el.style.transform = "";
      document.querySelectorAll(".tri-tampon").forEach((t) => (t.style.opacity = ""));
    }
  };
}

// raccourcis clavier de l'écran Trier
document.addEventListener("keydown", (ev) => {
  if (!location.hash.startsWith("#trier") || $("#voile-confirmer") || ev.target.matches("input, select, textarea")) return;
  if (ev.key === "ArrowLeft") { ev.preventDefault(); decider("supprimer"); }
  else if (ev.key === "ArrowRight") { ev.preventDefault(); decider("garder"); }
  else if ((ev.key === "z" && (ev.ctrlKey || ev.metaKey)) || ev.key === "Backspace") { ev.preventDefault(); annulerTri(); }
  else if (ev.key === " ") { const v = $("#t-media"); if (v?.tagName === "VIDEO") { ev.preventDefault(); v.paused ? v.play() : v.pause(); } }
});

// ------------------------------------------------------------------ Corbeille
async function vue_corbeille() {
  const c = await api("corbeille");
  const quoi = [c.photos ? `${nb(c.photos)} photo${c.photos > 1 ? "s" : ""}` : "", c.videos ? `${nb(c.videos)} vidéo${c.videos > 1 ? "s" : ""}` : ""].filter(Boolean).join(" et ");
  vue.innerHTML = `<header class="entete"><div><h1>Corbeille</h1><p>${c.items.length ? `${quoi} · ${go(c.octets)}` : "La corbeille est vide."}</p></div>
    ${c.items.length ? `<div style="display:flex;gap:10px"><button class="btn" id="tout-recup">Tout récupérer</button><button class="btn rouge" id="vider-corb">Vider la corbeille</button></div>` : ""}</header>
    <div class="info-bleue">${icone("info", "#1D4ED8", 18)}Les photos restent ici tant que vous ne videz pas la corbeille. Vous pouvez les récupérer à tout moment.</div>
    ${c.items.length ? `<section class="grille-corbeille">${c.items.map((m) => `
      <div class="carte-corb" data-id="${m.id}">
        ${vignette(m)}
        <span class="muted" style="font-size:11px">${e(dateLongue(m.date).split(",")[0].replace(/^\w+ /, ""))}</span>
        <div style="display:flex;gap:4px"><button class="recup" data-recup="${m.id}">Récupérer</button>
        <button class="suppr" data-suppr="${m.id}" aria-label="Supprimer définitivement">${icone("corbeille", "currentColor", 14)}</button></div>
      </div>`).join("")}</section>`
      : `<div class="vide"><b>Rien dans la corbeille</b>Les photos que vous supprimez dans « Trier » arrivent ici.</div>`}`;
  const maj = async (msg) => { toast(msg); await rafraichirEtat(); vue_corbeille(); };
  vue.querySelectorAll("[data-recup]").forEach((b) => (b.onclick = async () => { await api("recuperer", { ids: [+b.dataset.recup] }); maj("Récupérée : elle est de retour à sa place."); }));
  vue.querySelectorAll("[data-suppr]").forEach((b) => (b.onclick = async () => {
    if (!(await confirmerDefinitif({ titre: "Supprimer définitivement ce fichier ?", texte: "Il va être effacé de votre ordinateur. <strong>Après, vous ne pourrez plus jamais le récupérer.</strong>", secondes: 5 }))) return;
    await api("supprimer_definitivement", { ids: [+b.dataset.suppr] }); maj("Supprimé définitivement.");
  }));
  vue.querySelectorAll(".carte-corb .vig").forEach((b) => (b.onclick = () => ouvrirFiche(+b.dataset.id)));
  $("#tout-recup")?.addEventListener("click", async () => { const r = await api("recuperer"); maj(`${nb(r.n)} fichiers récupérés.`); });
  $("#vider-corb")?.addEventListener("click", async () => {
    if (!(await confirmerDefinitif({ titre: `Supprimer définitivement ${nb(c.items.length)} fichier${c.items.length > 1 ? "s" : ""} ?`,
      texte: `${quoi} (${go(c.octets)}) vont être effacées de votre ordinateur. <strong>Après, vous ne pourrez plus jamais les récupérer.</strong>`, secondes: 10 }))) return;
    const r = await api("supprimer_definitivement"); maj(`${nb(r.n)} fichiers supprimés définitivement, ${go(r.octets)} libérés.`);
  });
}

// ------------------------------------------------------------------ démarrage
(async () => {
  await rafraichirEtat();
  await route();
  if (S.etat.tache?.en_cours) { afficherProgres(S.etat.tache); suivre(); }
  setInterval(() => api("etat").catch(() => {}), 20000); // signe de vie
})();
