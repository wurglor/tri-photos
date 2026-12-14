// Tri Photos — interface. Chaque écran est une fonction « vue_<nom> » qui remplit <main id="vue">.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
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
function enClair(s) { s = Math.round(s || 0); return s < 60 ? `${s} s` : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.floor(s / 3600)} h ${String(Math.round(s / 60) % 60).padStart(2, "0")}`; }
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
  maj: "M12 3v12M7 10l5 5 5-5M5 21h14",
  croix: "M6 6l12 12M18 6L6 18",
  passer: "M5 6l6 6-6 6M13 6l6 6-6 6",
};
const icone = (n, coul = "currentColor", t = 18) =>
  `<svg width="${t}" height="${t}" viewBox="0 0 24 24" fill="none" style="stroke:${coul}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONES[n]}"/></svg>`;

function vignette(m, extra = "", { coche = false, taille = false } = {}) {
  const style = m.mini ? `style="background-image:url('${mini(m.id)}')"` : "";
  const video = m.type === "video" ? `<span class="duree"><svg width="9" height="9" viewBox="0 0 24 24" fill="#fff" aria-hidden="true"><path d="${ICONES.play}"/></svg>${m.duree ? duree(m.duree) : "Vidéo"}</span>` : "";
  const sans = m.mini ? "" : " sans";
  const comp = m.compagnons || [];
  const badges = (comp.includes("live") ? `<span class="badge">LIVE</span>` : "") + (comp.includes("raw") ? `<span class="badge">RAW</span>` : "");
  const t = taille && m.taille ? `<span class="poids">${go(m.taille)}</span>` : "";
  const c = coche ? `<span class="coche" aria-hidden="true">${icone("ok", "#fff", 14)}</span>` : "";
  return `<button type="button" class="vig${sans} ${extra}" data-id="${m.id}" ${style} aria-label="${e(m.nom)}">${m.mini ? "" : e((m.nom || "").split(".").pop().toUpperCase())}${badges ? `<span class="badges">${badges}</span>` : ""}${video}${t}${c}</button>`;
}

// ------------------------------------------------------------------ sélection multiple (Photothèque, Nettoyer)
// Cliquer sur la coche d'une vignette la sélectionne ; dès qu'il y a une sélection, un clic sélectionne,
// Maj+clic sélectionne toute une plage. La barre du bas propose « Corbeille » ou « Garder ».
const SEL = { ids: new Set(), dernier: null, apres: null };
function selection(conteneur, apres) {
  SEL.ids.clear(); SEL.dernier = null; SEL.apres = apres;
  majSelection();
  conteneur.addEventListener("click", (ev) => {
    const b = ev.target.closest(".vig[data-id]");
    const tout = ev.target.closest("[data-tout]");
    if (tout) {
      const ids = [...conteneur.querySelectorAll(`[data-groupe="${tout.dataset.tout}"] .vig[data-id]`)].map((v) => +v.dataset.id);
      const ajouter = ids.some((i) => !SEL.ids.has(i));
      ids.forEach((i) => (ajouter ? SEL.ids.add(i) : SEL.ids.delete(i)));
      return majSelection(conteneur);
    }
    if (!b) return;
    const id = +b.dataset.id;
    if (!SEL.ids.size && !ev.target.closest(".coche") && !ev.ctrlKey && !ev.metaKey && !ev.shiftKey) return ouvrirFiche(id);
    ev.preventDefault();
    if (ev.shiftKey && SEL.dernier !== null) {
      const toutes = [...conteneur.querySelectorAll(".vig[data-id]")].map((v) => +v.dataset.id);
      const [a, z] = [toutes.indexOf(SEL.dernier), toutes.indexOf(id)].sort((x, y) => x - y);
      toutes.slice(a, z + 1).forEach((i) => SEL.ids.add(i));
    } else if (SEL.ids.has(id)) SEL.ids.delete(id);
    else SEL.ids.add(id);
    SEL.dernier = id;
    majSelection(conteneur);
  });
  conteneur.addEventListener("dblclick", (ev) => { const b = ev.target.closest(".vig[data-id]"); if (b && SEL.ids.size) ouvrirFiche(+b.dataset.id); });
}
function majSelection(conteneur = vue) {
  conteneur.querySelectorAll(".vig[data-id]").forEach((v) => v.classList.toggle("selectionnee", SEL.ids.has(+v.dataset.id)));
  // le rond d'un mois ou d'une journée devient bleu seulement quand toutes ses photos et vidéos sont cochées
  vue.querySelectorAll("[data-tout]").forEach((b) => {
    const groupe = b.closest(`[data-groupe="${b.dataset.tout}"]`);
    const vigs = SEL.ids.size && groupe ? [...groupe.querySelectorAll(".vig[data-id]")] : [];
    const complet = vigs.length > 0 && vigs.every((v) => SEL.ids.has(+v.dataset.id));
    b.classList.toggle("complet", complet);
    b.setAttribute("aria-pressed", complet);
  });
  const nTout = $("#n-tout");
  if (nTout) nTout.textContent = $$("#n-grille .vig[data-id]").every((v) => SEL.ids.has(+v.dataset.id)) && SEL.ids.size ? "Tout désélectionner" : "Tout sélectionner";
  vue.classList.toggle("en-selection", SEL.ids.size > 0);
  let barre = $("#barre-selection");
  if (!SEL.ids.size) { barre?.remove(); return; }
  if (!barre) {
    barre = document.createElement("div");
    barre.id = "barre-selection"; barre.className = "barre-selection";
    barre.innerHTML = `<b id="sel-n"></b><button class="lien" id="sel-aucun">Tout désélectionner</button><span style="flex:1"></span>
      <button class="btn" id="sel-garder" title="Ces fichiers ne seront plus proposés dans « Trier » ni « Nettoyer »">${icone("ok", "var(--vert-texte)", 16)} Garder</button>
      <button class="btn rouge" id="sel-corbeille">${icone("corbeille", "#fff", 16)} Mettre à la corbeille</button>`;
    document.body.appendChild(barre);
    $("#sel-aucun").onclick = () => { SEL.ids.clear(); majSelection(); };
    $("#sel-garder").onclick = async () => {
      const ids = [...SEL.ids]; await api("garder_plusieurs", { ids });
      toast(`${nb(ids.length)} fichier${ids.length > 1 ? "s" : ""} gardé${ids.length > 1 ? "s" : ""}.`);
      SEL.ids.clear(); majSelection(); await rafraichirEtat(); SEL.apres?.();
    };
    $("#sel-corbeille").onclick = async () => {
      const ids = [...SEL.ids]; const r = await api("corbeille_plusieurs", { ids });
      toast(`${nb(r.n)} fichier${r.n > 1 ? "s" : ""} dans la corbeille (récupérable${r.n > 1 ? "s" : ""} à tout moment).`);
      SEL.ids.clear(); majSelection(); await rafraichirEtat(); SEL.apres?.();
    };
  }
  $("#sel-n").textContent = `${nb(SEL.ids.size)} sélectionné${SEL.ids.size > 1 ? "s" : ""}`;
}
window.addEventListener("hashchange", () => { SEL.ids.clear(); $("#barre-selection")?.remove(); vue.classList.remove("en-selection", "ptq-vue"); });
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && SEL.ids.size && !$("#voile-fiche") && !$("#voile-confirmer")) { SEL.ids.clear(); majSelection(); } });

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
    $("#nb-nettoyer").textContent = S.resume.nettoyer ? nb(S.resume.nettoyer) : "";
    $("#pied").innerHTML = `Photothèque :<br>${e(S.etat.bibliotheque)}<br><button class="lien" id="ouvrir-biblio">Ouvrir le dossier</button><br>Version ${e(S.etat.version)}<br><button class="lien" id="chercher-maj">Rechercher une mise à jour</button><br><button class="lien" id="pied-rapport">Copier le rapport</button>`;
    $("#ouvrir-biblio").onclick = () => api("ouvrir_bibliotheque");
    $("#chercher-maj").onclick = () => ouvrirMaj(true);
    $("#pied-rapport").onclick = copierRapport;
  }
  majCarte();
  return S.etat;
}

// ------------------------------------------------------------------ mises à jour de l'appli
// La photothèque, le catalogue (tris, noms des personnes) et les réglages sont en dehors de l'appli :
// seule l'appli est remplacée, rien n'est perdu.
function majCarte() {
  const m = S.etat?.maj || {};
  const c = $("#maj-carte");
  if (!c) return;
  if (!m.disponible) { c.innerHTML = ""; return; }
  c.innerHTML = `<button class="carte-maj" id="carte-maj">${icone("maj", "#fff", 16)}<span><b>Nouvelle version ${e(m.nouvelle)}</b><small>${m.en_cours ? "Mise à jour en cours…" : "Mettre à jour"}</small></span></button>`;
  $("#carte-maj").onclick = () => ouvrirMaj();
}
async function ouvrirMaj(chercher = false) {
  $("#voile-maj")?.remove();
  const v = document.createElement("div");
  v.className = "voile"; v.id = "voile-maj";
  v.innerHTML = `<div class="boite" role="dialog" aria-labelledby="m-titre"><h2 id="m-titre">Recherche d'une mise à jour…</h2><div class="progres indef"><div></div></div></div>`;
  document.body.appendChild(v);
  let m = chercher ? await api("maj_verifier").catch(() => null) : await api("maj_etat").catch(() => null);
  if (!m) return v.remove();
  S.etat.maj = { disponible: m.disponible, nouvelle: m.nouvelle, en_cours: m.en_cours };
  majCarte();
  const boite = v.firstElementChild;
  const fermer = () => { clearInterval(S.suiviMaj); v.remove(); };
  const rassurer = `<div class="info-bleue">${icone("info", "var(--info-texte)", 18)}<span>Vos photos, votre photothèque, vos tris et les noms des personnes sont conservés : seule l'appli est remplacée.</span></div>`;
  if (!m.disponible) {
    const dev = m.version === "dev";
    const prep = !m.echec && m.preparation;
    boite.innerHTML = `<h2 id="m-titre">${m.echec && !dev ? "Vérification impossible" : prep ? `La version ${e(m.preparation)} arrive bientôt` : "Tri Photos est à jour"}</h2>
      <p class="muted" style="margin:0;line-height:1.5">${m.echec ? e(m.echec) : prep ? `Elle est encore en préparation pour votre ordinateur. Réessayez un peu plus tard (en général moins d'une heure). Vous avez la version ${e(m.version)}.` : `Vous avez la dernière version (${e(m.version)}).`}</p>
      <div style="display:flex;justify-content:flex-end"><button class="btn principal" id="m-ok">OK</button></div>`;
    $("#m-ok").onclick = fermer;
    return;
  }
  const notes = m.nouveautes ? `<div class="maj-notes">${e(m.nouveautes)}</div>` : "";
  const dessiner = () => {
    if (m.en_cours || m.redemarrage) {
      const pct = m.total ? Math.min(100, 100 * m.fait / m.total) : 0;
      const txt = m.redemarrage ? "Redémarrage… L'appli va se rouvrir toute seule dans quelques secondes."
        : m.phase === "Installation" ? "Installation de la nouvelle version…"
        : `Téléchargement… ${go(m.fait)} sur ${go(m.total)}`;
      boite.innerHTML = `<h2 id="m-titre">Mise à jour vers la version ${e(m.nouvelle)}</h2>
        <div class="progres${m.phase === "Téléchargement" ? "" : " indef"}"><div style="width:${m.phase === "Téléchargement" ? pct : 30}%"></div></div>
        <div class="message">${e(txt)}</div>${rassurer}`;
      return;
    }
    const auto = m.automatique;
    boite.innerHTML = `<h2 id="m-titre">Nouvelle version : Tri Photos ${e(m.nouvelle)}</h2>
      <p class="muted" style="margin:0">Vous avez la version ${e(m.version)}.${auto ? " Pendant la mise à jour, l'appli se ferme puis se rouvre toute seule (environ une minute)." : ""}</p>${notes}${rassurer}
      ${m.erreur ? `<div class="maj-erreur">La mise à jour n'a pas abouti : ${e(m.erreur)}<br>Rien n'a changé, vous pouvez réessayer.</div>` : ""}
      ${!auto && m.raison ? `<p class="muted" style="margin:0;line-height:1.5">${e(m.raison)}</p>` : ""}
      <div style="display:flex;justify-content:flex-end;gap:10px;flex-wrap:wrap">
        <button class="btn" id="m-plus-tard">Plus tard</button>
        ${auto ? `${m.erreur ? `<button class="btn" id="m-page">Télécharger à la main</button>` : ""}<button class="btn principal" id="m-go">${m.erreur ? "Réessayer" : "Mettre à jour"} (${go(m.taille)})</button>`
               : `<button class="btn principal" id="m-page">Télécharger la nouvelle version</button>`}
      </div>`;
    $("#m-plus-tard").onclick = fermer;
    $("#m-page") && ($("#m-page").onclick = () => api("maj_page"));
    $("#m-go") && ($("#m-go").onclick = async () => {
      $("#m-go").disabled = true;
      try { await api("maj_installer"); } catch { $("#m-go").disabled = false; return; }
      m = await api("maj_etat"); dessiner(); suivreMaj();
    });
  };
  const suivreMaj = () => {
    clearInterval(S.suiviMaj);
    S.suiviMaj = setInterval(async () => {
      try { m = await api("maj_etat"); } catch { return; }  // l'appli se ferme : plus de réponse
      dessiner();
      if (!m.en_cours && !m.redemarrage) clearInterval(S.suiviMaj);
    }, 500);
  };
  dessiner();
  if (m.en_cours) suivreMaj();
}

// suivi des tâches longues (analyse, rangement) avec la fenêtre de progression
const PHASES = {
  analyser: ["Recherche des photos et vidéos", "Lecture des exports Google Photos / Facebook", "Lecture des dates, lieux et visages", "Recherche des doublons", "Recherche des lieux", "Regroupement des visages"],
  ranger: ["Rangement dans la photothèque", "Rangement des Live Photos et RAW", "Mise de côté des doublons"],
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
      else if (t.tache === "analyser") afficherBilanAnalyse(t.bilan);
      else if (t.tache === "ranger") afficherBilan(t.bilan);
      if (t.tache !== "compter") route();
      else majComptes(true);
    }
  }, 700);
}
// temps restant : arrondi pour ne pas changer à chaque instant
function resteTexte(s) {
  if (s == null) return "";
  if (s < 60) return "Encore moins d'une minute";
  let m = s < 600 ? Math.round(s / 60) : Math.round(s / 300) * 5;
  if (m < 60) return `Encore environ ${m} min`;
  m = Math.round(s / 600) * 10;
  const h = Math.floor(m / 60), r = m % 60;
  return `Encore environ ${h} h${r ? " " + String(r).padStart(2, "0") : ""}`;
}
// rapport de diagnostic : copié pour être collé dans un message (rien n'est envoyé automatiquement)
async function copierRapport() {
  const { texte } = await api("rapport");
  try {
    await navigator.clipboard.writeText(texte);
    toast("Rapport copié : collez-le dans votre message (Ctrl+V ou ⌘V).");
  } catch {
    const v = document.createElement("div");
    v.className = "voile"; v.id = "voile-rapport";
    v.innerHTML = `<div class="boite large" role="dialog" aria-labelledby="r-titre"><h2 id="r-titre">Rapport</h2>
      <p class="muted" style="margin:0">Sélectionnez tout le texte (Ctrl+A ou ⌘A), copiez-le, puis collez-le dans votre message.</p>
      <textarea class="rapport" readonly>${e(texte)}</textarea>
      <div style="display:flex;justify-content:flex-end"><button class="btn principal" id="r-ok">Fermer</button></div></div>`;
    document.body.appendChild(v);
    $("textarea.rapport", v).select();
    $("#r-ok").onclick = () => v.remove();
  }
}
function afficherProgres(t) {
  let v = $("#voile-progres");
  if (!v) {
    v = document.createElement("div");
    v.className = "voile"; v.id = "voile-progres";
    v.innerHTML = `<div class="boite" role="dialog" aria-label="Progression"><h2 id="p-titre"></h2><div class="etapes" id="p-etapes"></div><div class="progres" id="p-barre"><div></div></div><div class="message" id="p-msg"></div>
      <div class="p-ligne"><span class="muted" id="p-nb"></span><span class="p-reste" id="p-reste"></span></div>
      <div class="alerte-ambre" id="p-alerte" hidden></div><div id="p-conseils"></div>
      <div class="p-ligne"><button class="lien discret" id="p-rapport">Un souci ? Copier le rapport</button><button class="btn petit" id="p-stop">Arrêter</button></div></div>`;
    document.body.appendChild(v);
    $("#p-stop").onclick = () => { api("arreter"); $("#p-stop").textContent = "Arrêt en cours…"; };
    $("#p-rapport").onclick = copierRapport;
  }
  $("#p-titre").textContent = t.tache === "ranger" ? "Rangement en cours…" : "Analyse en cours…";
  const ph = (PHASES[t.tache] || [t.phase]).filter((p) => p === t.phase || !p.startsWith("Lecture des exports") || t.phase === p);
  const i = ph.indexOf(t.phase);
  $("#p-etapes").innerHTML = ph.map((p, k) => `<div class="${k < i ? "ok" : k === i ? "encours" : ""}">${k < i ? "✓" : k === i ? "›" : "·"} ${e(p)}</div>`).join("");
  const barre = $("#p-barre");
  barre.classList.toggle("indef", !t.total);
  barre.firstElementChild.style.width = t.total ? (100 * t.fait / t.total) + "%" : "";
  $("#p-msg").textContent = t.message || "";
  $("#p-nb").textContent = t.total ? `${nb(t.fait)} / ${nb(t.total)}` : "";
  $("#p-reste").textContent = t.total ? resteTexte(t.reste) : "";
  const al = $("#p-alerte");
  al.hidden = !t.alerte;
  if (t.alerte) al.innerHTML = `${icone("info", "var(--c-ambre)", 18)}<span>${e(t.alerte)}</span>`;
  const cs = (t.conseils || []).join("|");
  if ($("#p-conseils").dataset.c !== cs) {
    $("#p-conseils").dataset.c = cs;
    $("#p-conseils").innerHTML = (t.conseils || []).map((c) => `<div class="info-bleue">${icone("info", "var(--info-texte)", 18)}<span>${e(c)}</span></div>`).join("");
  }
}
function fermerProgres() { $("#voile-progres")?.remove(); }

// bilan du rangement : chaque copie a été vérifiée ; les fichiers en échec sont listés (ils n'ont pas bougé)
function afficherBilan(b) {
  if (!b) return toast("C'est rangé ! Tout est dans la photothèque.");
  if (!b.echecs.length) return toast(`C'est rangé ! ${nb(b.ranges)} fichier${b.ranges > 1 ? "s" : ""} dans la photothèque${b.verifies ? `, ${nb(b.verifies)} copie${b.verifies > 1 ? "s" : ""} vérifiée${b.verifies > 1 ? "s" : ""}` : ""}.`);
  const v = document.createElement("div");
  v.className = "voile"; v.id = "voile-bilan";
  v.innerHTML = `<div class="boite large" role="dialog" aria-labelledby="b-titre">
    <h2 id="b-titre" style="font-size:20px">${nb(b.ranges)} fichier${b.ranges > 1 ? "s" : ""} rangé${b.ranges > 1 ? "s" : ""}, ${nb(b.echecs.length)} n'${b.echecs.length > 1 ? "ont" : "a"} pas pu l'être</h2>
    <div class="info-bleue">${icone("info", "var(--info-texte)", 18)}Rien n'est perdu : ces fichiers sont restés à leur place d'origine. Vérifiez le disque ou la clé USB, puis relancez « Rassembler ».</div>
    <div class="liste-echecs">${b.echecs.slice(0, 300).map((x) => `<div><b>${e(x.nom)}</b><span class="muted">${e(x.raison)}</span><small class="muted">${e(x.origine)}</small></div>`).join("")}</div>
    <div style="display:flex;justify-content:flex-end"><button class="btn principal" id="b-ok">J'ai compris</button></div></div>`;
  document.body.appendChild(v);
  $("#b-ok").onclick = () => v.remove();
}

// bilan de l'analyse : tout s'est bien passé (simple message) ou il y a quelque chose à savoir
function afficherBilanAnalyse(b) {
  if (!b || !(b.bloques?.length || b.muets?.length || b.nuage || b.icloud)) return toast("Analyse terminée.");
  const pl = (n, mot, s = "s") => `${nb(n)} ${mot}${n > 1 ? s : ""}`;
  const blocs = [];
  if (b.nuage) blocs.push(`<div class="bilan-point"><p><b>${pl(b.nuage, "photo")} ou vidéo${b.nuage > 1 ? "s" : ""} ${b.nuage > 1 ? "sont" : "est"} seulement dans le nuage</b> (${b.nuage_sources.map((x) => "« " + e(x) + " »").join(", ")}, par exemple OneDrive ou iCloud) : ${b.nuage > 1 ? "elles ne sont" : "elle n'est"} pas vraiment sur cet ordinateur. Pour ne pas tout télécharger (${go(b.nuage_octets)}), ${b.nuage > 1 ? "elles n'ont" : "elle n'a"} pas été analysée${b.nuage > 1 ? "s" : ""}.</p>
    <div><button class="btn petit" id="ba-nuage">Les télécharger et les analyser aussi</button></div></div>`);
  if (b.icloud) blocs.push(`<div class="bilan-point"><p><b>${pl(b.icloud, "fichier")} iCloud ${b.icloud > 1 ? "ne sont" : "n'est"} pas téléchargé${b.icloud > 1 ? "s" : ""}</b> sur ce Mac. Pour les inclure : dans le Finder, clic droit sur le dossier → « Télécharger maintenant », puis relancez l'analyse.</p></div>`);
  if (b.muets?.length) blocs.push(`<div class="bilan-point"><p><b>${b.muets.map((x) => "« " + e(x) + " »").join(", ")} ne répondai${b.muets.length > 1 ? "ent" : "t"} plus</b> (disque débranché, réseau coupé ?). Ce qui a déjà été lu est gardé ; vérifiez le branchement puis relancez l'analyse : elle reprendra là où elle en était.</p></div>`);
  if (b.bloques?.length) blocs.push(`<div class="bilan-point"><p><b>${pl(b.bloques.length, "fichier")} ${b.bloques.length > 1 ? "étaient" : "était"} trop long${b.bloques.length > 1 ? "s" : ""} à lire</b> et ${b.bloques.length > 1 ? "ont été laissés" : "a été laissé"} de côté pour ne pas bloquer l'analyse. ${b.bloques.length > 1 ? "Ils seront" : "Il sera"} quand même rangé${b.bloques.length > 1 ? "s" : ""} (sans aperçu) et réessayé${b.bloques.length > 1 ? "s" : ""} une fois à la prochaine analyse.</p>
    <div class="liste-echecs neutre">${b.bloques.slice(0, 50).map((x) => `<div><b>${e(x.nom)}</b><span class="muted">${e(x.raison)}${x.secondes ? " (" + enClair(x.secondes) + ")" : ""} · ${e(x.source)}</span></div>`).join("")}</div></div>`);
  const v = document.createElement("div");
  v.className = "voile"; v.id = "voile-bilan";
  v.innerHTML = `<div class="boite large" role="dialog" aria-labelledby="ba-titre">
    <h2 id="ba-titre" style="font-size:20px">Analyse terminée</h2>
    <div class="info-bleue">${icone("info", "var(--info-texte)", 18)}<span>Tri Photos a réglé ces soucis tout seul pour que l'analyse aille jusqu'au bout. Voici ce qu'il faut savoir :</span></div>
    ${blocs.join("")}
    <div class="p-ligne"><button class="lien discret" id="ba-rapport">Copier le rapport</button><button class="btn principal" id="ba-ok">J'ai compris</button></div></div>`;
  document.body.appendChild(v);
  $("#ba-ok").onclick = () => v.remove();
  $("#ba-rapport").onclick = copierRapport;
  $("#ba-nuage")?.addEventListener("click", async () => {
    v.remove();
    const reg = await api("reglages");
    await api("analyser", { sources: reg.sources || cochees(), options: { ...S.options, nuage: true } });
    afficherProgres({ tache: "analyser", phase: "" });
    suivre();
  });
}

// ------------------------------------------------------------------ navigation
async function route() {
  const nom = (location.hash.slice(1).split("?")[0]) || "rassembler";
  document.querySelectorAll("nav.menu a").forEach((a) => a.classList.toggle("actif", a.dataset.vue === nom));
  if (!S.etat.bibliotheque) return vue_accueil();
  const f = { rassembler: vue_rassembler, phototheque: vue_phototheque, rechercher: vue_rechercher, personnes: vue_personnes, lieux: vue_lieux, doublons: vue_doublons, trier: vue_trier, corbeille: vue_corbeille, nettoyer: vue_nettoyer }[nom] || vue_rassembler;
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
  const bouton = aRanger ? `Rassembler ${nb(aRanger)} fichier${aRanger > 1 ? "s" : ""}` : "Analyser";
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
          <span class="pastille" style="background:${s.genre === "disque" ? "var(--c-ambre-fond)" : "var(--c-bleu-fond)"}">${icone(s.genre === "disque" ? "disque" : "dossier", s.genre === "disque" ? "var(--c-ambre)" : "var(--c-bleu)")}</span>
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
        ${opt("reduites", "Repérer les copies réduites", "Photos et vidéos renvoyées par WhatsApp ou e-mail, même recompressées.")}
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
  vue.innerHTML = `<header class="entete"><div><h1>Photothèque</h1><p>${nb(S.resume.u)} photos et vidéos, des plus récentes aux plus anciennes. Glissez la barre à droite pour voyager dans le temps. Cochez des photos (ou une journée entière) pour les mettre à la corbeille d'un coup.</p></div></header><div id="liste"></div>`;
  if (!S.resume.u) { $("#liste").innerHTML = `<div class="vide"><b>Votre photothèque est vide</b>Allez dans « Rassembler » pour retrouver vos photos.</div>`; return; }
  vue.classList.add("ptq-vue");
  const liste = $("#liste");
  const jour = (iso) => { const d = new Date(iso); const j = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }); return j.charAt(0).toUpperCase() + j.slice(1); };
  const nomMois = (k) => { if (!k) return "Date inconnue"; const [a, mo] = k.split("-"); return `${MOIS[+mo - 1]} ${a}`; };
  const cle = (k) => k || "inconnue";
  let mois = [], total = 0, obs = null, loin = null;

  // 1. tous les mois de la photothèque, chacun avec une place réservée ; les photos sont chargées quand on s'en approche
  async function construire() {
    mois = await api("chronologie");
    total = mois.reduce((a, m) => a + m.n, 0) || 1;
    let cumul = 0;
    mois.forEach((m) => { m.debut = cumul; cumul += m.n; });
    const parLigne = Math.max(1, Math.floor((liste.clientWidth + 8) / 158));
    liste.innerHTML = mois.map((m) => {
      const k = cle(m.mois);
      const estime = 50 + Math.ceil(m.n / parLigne) * 188;
      return `<section data-groupe="${k}" data-mois="${k}" class="mois-bloc" style="min-height:${estime}px">
        <h2 class="mois-titre"><button class="tout" data-tout="${k}" aria-label="Sélectionner le mois">${icone("ok", "#fff", 12)}</button>${nomMois(m.mois)} <span>· ${nb(m.n)}${m.lieux.length ? " · " + e(m.lieux.join(" · ")) : ""}</span></h2>
        <div class="jours"></div></section>`;
    }).join("");
    obs?.disconnect(); loin?.disconnect();
    obs = new IntersectionObserver((entrees) => entrees.forEach((en) => { if (en.isIntersecting) chargerMois(en.target); }), { root: vue, rootMargin: "900px 0px" });
    // les mois partis loin de l'écran sont vidés (en gardant leur place) : la page reste légère, même avec 50 000 photos
    loin = new IntersectionObserver((entrees) => entrees.forEach((en) => { if (!en.isIntersecting) dechargerMois(en.target); }), { root: vue, rootMargin: "3500px 0px" });
    liste.querySelectorAll(".mois-bloc").forEach((s) => obs.observe(s));
    dessinerFrise();
  }

  async function chargerMois(sec) {
    if (sec.dataset.charge) return;
    sec.dataset.charge = "1";
    obs.unobserve(sec);
    const k = sec.dataset.mois;
    const items = await api("photos_mois", { mois: k === "inconnue" ? null : k });
    const jours = {};
    items.forEach((m) => ((jours[(m.date || "").slice(0, 10) || "sans-date"] ||= []).push(m)));
    // la section au-dessus de l'écran change de taille : on garde la même photo à l'écran
    const avant = sec.offsetHeight, auDessus = sec.getBoundingClientRect().bottom <= vue.getBoundingClientRect().top + 1;
    sec.style.minHeight = "";
    $(".jours", sec).innerHTML = Object.entries(jours).map(([d, g]) => {
      const l = [...new Set(g.map((m) => m.lieu).filter(Boolean))].slice(0, 2).join(" · ");
      const gk = d === "sans-date" ? `${k}-sans-date` : d;
      return `<div data-groupe="${gk}" class="jour"><h3 class="jour-titre"><button class="tout" data-tout="${gk}" aria-label="Sélectionner la journée">${icone("ok", "#fff", 11)}</button>${d === "sans-date" ? "Sans date" : jour(d)}${l ? ` <span>· ${e(l)}</span>` : ""}</h3>
        <div class="grille-photos">${g.map((m) => vignette(m, "", { coche: true })).join("")}</div></div>`;
    }).join("");
    if (auDessus) vue.scrollTop += sec.offsetHeight - avant;
    sec.dataset.charge = "2";
    loin.observe(sec);
    majSelection(liste);
  }

  function dechargerMois(sec) {
    if (sec.dataset.charge !== "2" || !sec.isConnected) return;
    loin.unobserve(sec);
    sec.style.minHeight = `${sec.offsetHeight}px`; // même hauteur : rien ne bouge à l'écran
    $(".jours", sec).innerHTML = "";
    delete sec.dataset.charge;
    obs.observe(sec); // rechargé quand on s'en approche
  }

  // 2. la frise : une règle faite de petits traits horizontaux ; chaque mois y prend une place proportionnelle
  //    à son nombre de photos ; autour du bouton bleu, les traits s'allongent et font un petit arrondi
  const frise = document.createElement("div");
  frise.className = "frise"; frise.setAttribute("aria-label", "Voyager dans le temps");
  frise.innerHTML = `<div class="frise-traits"></div><div class="frise-annees"></div><div class="frise-curseur"></div><div class="frise-bulle"></div><div class="frise-survol"></div>`;
  vue.appendChild(frise);
  const rail = () => frise.getBoundingClientRect();
  const PAS = 5, RAYON = 40, RAYON_SURVOL = 28; // un trait tous les 5 px ; l'arrondi s'étend sur ±40 px
  let traits = [], touches = new Set(), yCurseur = -999, ySurvol = -999;
  const aFraction = (f) => { // fraction (0 = plus récent, 1 = plus ancien) -> mois et position dans le mois
    const x = Math.min(Math.max(f, 0), 0.99999) * total;
    const i = Math.max(0, mois.findIndex((m) => x < m.debut + m.n));
    return { i, t: (x - mois[i].debut) / mois[i].n };
  };
  function dessinerFrise() {
    const h = rail().height;
    const debuts = new Set();
    let dernier = -99, html = "";
    mois.forEach((m, i) => {
      const an = m.mois ? m.mois.slice(0, 4) : "?";
      if (i && (mois[i - 1].mois || "").slice(0, 4) === an && m.mois) return;
      const y = (m.debut / total) * h;
      debuts.add(Math.round(y / PAS));
      if (y - dernier >= 20 && y < h - 8) { html += `<div class="frise-an" data-y="${y}" style="top:${y}px">${m.mois ? an : "Sans date"}</div>`; dernier = y; }
    });
    $(".frise-annees", frise).innerHTML = html;
    const n = Math.floor(h / PAS) + 1;
    $(".frise-traits", frise).innerHTML = Array.from({ length: n }, (_, k) => `<i${debuts.has(k) ? ' class="an"' : ""} style="top:${k * PAS}px"></i>`).join("");
    traits = [...frise.querySelectorAll(".frise-traits i")];
    touches = new Set();
    suivre();
  }
  // l'arrondi : les traits près du bouton s'allongent en cloche (et un plus petit, gris, sous la souris)
  const cloche = (d, r) => (d >= r ? 0 : (1 + Math.cos((Math.PI * d) / r)) / 2);
  function arrondi() {
    const nouveaux = new Set();
    for (const [y, r] of [[yCurseur, RAYON], [ySurvol, RAYON_SURVOL]]) {
      for (let k = Math.max(0, Math.floor((y - r) / PAS)); k <= Math.min(traits.length - 1, Math.ceil((y + r) / PAS)); k++) nouveaux.add(k);
    }
    nouveaux.forEach((k) => {
      const c = cloche(Math.abs(k * PAS - yCurseur), RAYON), s = cloche(Math.abs(k * PAS - ySurvol), RAYON_SURVOL) * 0.55;
      traits[k].style.setProperty("--g", Math.max(c, s).toFixed(3));
      traits[k].style.setProperty("--c", c.toFixed(3));
    });
    touches.forEach((k) => { if (!nouveaux.has(k)) { traits[k].style.removeProperty("--g"); traits[k].style.removeProperty("--c"); } });
    touches = nouveaux;
    // les années trop près du bouton s'effacent : la bulle les remplace
    frise.querySelectorAll(".frise-an").forEach((a) => a.classList.toggle("cache", Math.abs(+a.dataset.y - yCurseur) < 24));
  }
  // où en est-on ? (d'après ce qui est affiché en haut de l'écran)
  let glisse = false;
  function positionActuelle() {
    const secs = liste.querySelectorAll(".mois-bloc");
    if (!secs.length) return { f: 0, i: 0 };
    if (vue.scrollTop + vue.clientHeight >= vue.scrollHeight - 2) return { f: 1, i: mois.length - 1 };
    const ligne = vue.getBoundingClientRect().top + 90;
    for (let i = 0; i < secs.length; i++) {
      const r = secs[i].getBoundingClientRect();
      if (r.bottom > ligne) {
        const t = Math.min(1, Math.max(0, (ligne - r.top) / r.height));
        return { f: (mois[i].debut + t * mois[i].n) / total, i };
      }
    }
    return { f: 1, i: mois.length - 1 };
  }
  function placer(f, i) {
    yCurseur = f * rail().height;
    $(".frise-curseur", frise).style.top = `${yCurseur}px`;
    const b = $(".frise-bulle", frise);
    b.style.top = `${yCurseur}px`;
    b.textContent = nomMois(mois[i]?.mois);
    const s = $(".frise-survol", frise);
    if (Math.abs(ySurvol - yCurseur) < 34) { s.style.display = "none"; }
    arrondi();
  }
  function suivre() { if (!glisse && mois.length) { const p = positionActuelle(); placer(p.f, p.i); } }
  function aller(f) {
    const { i, t } = aFraction(f);
    const sec = liste.querySelectorAll(".mois-bloc")[i];
    if (!sec) return;
    vue.scrollTop += sec.getBoundingClientRect().top - vue.getBoundingClientRect().top + t * sec.offsetHeight - 40;
    placer(f, i);
  }
  // écouteurs posés sur la fenêtre et sur <main> : retirés dès qu'on quitte la photothèque
  const fin = new AbortController();
  const encore = () => { if (frise.isConnected) return true; fin.abort(); obs?.disconnect(); loin?.disconnect(); return false; };
  let rafScroll = 0;
  vue.addEventListener("scroll", () => { if (encore() && !rafScroll) rafScroll = requestAnimationFrame(() => { rafScroll = 0; suivre(); }); }, { signal: fin.signal });
  const fraction = (ev) => Math.min(Math.max((ev.clientY - rail().top) / rail().height, 0), 1);
  frise.addEventListener("pointerdown", (ev) => { ev.preventDefault(); glisse = true; frise.classList.add("glisse"); frise.setPointerCapture(ev.pointerId); ySurvol = -999; $(".frise-survol", frise).style.display = "none"; aller(fraction(ev)); });
  frise.addEventListener("pointermove", (ev) => {
    const f = fraction(ev), s = $(".frise-survol", frise);
    if (glisse) { s.style.display = "none"; aller(f); return; }
    ySurvol = f * rail().height;
    // près du bouton bleu, la bulle bleue suffit
    const pres = Math.abs(ySurvol - yCurseur) < 34;
    s.style.display = pres ? "none" : "block"; s.style.top = `${ySurvol}px`; s.textContent = nomMois(mois[aFraction(f).i]?.mois);
    arrondi();
  });
  frise.addEventListener("pointerleave", () => { if (glisse) return; $(".frise-survol", frise).style.display = "none"; ySurvol = -999; arrondi(); });
  const lacher = () => { glisse = false; frise.classList.remove("glisse"); suivre(); };
  frise.addEventListener("pointerup", lacher);
  frise.addEventListener("pointercancel", lacher);
  window.addEventListener("resize", () => { if (encore()) dessinerFrise(); }, { signal: fin.signal });

  // après « Corbeille » ou « Garder » : on reconstruit en restant au même endroit
  selection(liste, async () => { const f = positionActuelle().f; await construire(); aller(f); });
  await construire();
}

// ------------------------------------------------------------------ Rechercher
async function vue_rechercher() {
  const p = params();
  const filtres = { personne: p.personne ? +p.personne : null, lieu: p.lieu || null, annee: p.annee || null, mois: null, type: null };
  vue.innerHTML = `
    <label class="barre"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" style="stroke:var(--accent)" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>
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
const ORIGINE_DATE = { fichier: "date du fichier, peut-être inexacte", nom: "d'après le nom du fichier", export: "d'après l'export Google Photos / Facebook" };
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
    ${fait("quand", "var(--c-vert)", "var(--c-vert-fond)", "Quand", e(dateLongue(m.date)) + (ORIGINE_DATE[m.date_src] ? ` <span class="muted">(${ORIGINE_DATE[m.date_src]})</span>` : ""))}
    ${fait("ou", "var(--c-ambre)", "var(--c-ambre-fond)", "Où", m.lieu ? e(m.lieu) : m.lat != null ? `${m.lat.toFixed(4)}, ${m.lon.toFixed(4)}` : `<span class="muted">Pas de position GPS</span>`)}
    ${fait("qui", "var(--c-bleu)", "var(--c-bleu-fond)", "Qui", qui)}
    ${fait("dossier", "var(--c-gris)", "var(--c-gris-fond)", "Rangée dans", m.rangee ? "Photothèque › " + e((m.range_dans || "").split(/[\\/]/).join(" › ")) : `<span class="muted">Pas encore rangée (cliquez sur « Rassembler »)</span>`)}
    ${fait("copie", "var(--c-rouge)", "var(--c-rouge-fond)", "Venait de", venait)}
    ${m.compagnons.map((c) => c.raison === "live"
      ? `<div class="compagnon"><span class="badge">LIVE</span><span style="flex:1">Live Photo : la petite vidéo prise avec la photo</span><button class="btn petit" data-live="${c.id}">${icone("play", "currentColor", 12)} Lire</button></div>`
      : `<div class="compagnon"><span class="badge">RAW</span><span style="flex:1;overflow-wrap:anywhere">Fichier RAW : ${e(c.nom)} · ${go(c.taille)}<br><small class="muted">Rangé à côté de la photo, il la suit partout (corbeille comprise).</small></span></div>`).join("")}
    ${m.appareil ? `<div class="muted" style="font-size:12px">Appareil : ${e(m.appareil)}</div>` : ""}
    <div class="boutons"><button class="btn principal" id="f-ouvrir">Ouvrir</button><button class="btn" id="f-dossier">Afficher dans le dossier</button></div>
    ${m.lat != null ? `<button class="lien" id="f-carte" style="text-align:left">Voir sur la carte</button>` : ""}`;
  el.querySelectorAll("[data-live]").forEach((b) => (b.onclick = () => {
    $(".apercu", el).outerHTML = `<video class="apercu" id="f-live" src="/video/${b.dataset.live}?t=${T}" autoplay controls playsinline style="background:#000"></video>`;
    $("#f-live", el).onerror = () => { b.textContent = "Ouvrir la vidéo"; b.onclick = () => api("ouvrir", { id: +b.dataset.live, montrer: false }); $("#f-live", el).outerHTML = `<div class="apercu" style="background-image:url('${mini(id)}')"></div>`; toast("Cette vidéo s'ouvre dans votre lecteur vidéo."); };
  }));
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
    ${d.rafales.length ? `<section class="carte"><div style="display:flex;justify-content:space-between;align-items:center;gap:12px"><h2>Rafales à trier</h2><button class="btn petit" id="plus-nettes">${icone("ok", "currentColor", 14)} Garder la plus nette de chaque rafale</button></div><p class="muted" style="margin:4px 0 12px">Cliquez sur la meilleure photo de chaque série : les autres seront mises de côté. La plus nette est signalée.</p>
      ${d.rafales.map((g) => `<div class="groupe" style="margin-bottom:14px">${g.map((m) => `<div><button type="button" class="vig${m.plus_nette ? " nette" : ""}" data-rafale="${m.rafale}" data-id="${m.id}" style="background-image:url('${mini(m.id)}');border:0;height:100px" aria-label="Garder ${e(m.nom)}">${m.plus_nette ? `<span class="badges"><span class="badge vert">PLUS NETTE</span></span>` : ""}</button><small class="muted">${e(m.nom)}</small></div>`).join("")}</div>`).join("")}</section>` : ""}
    ${d.groupes.length ? d.groupes.map((g) => `<section class="carte"><div class="groupe">${carteDbl(g.garde, true)}${g.doublons.map((m) => carteDbl(m, false)).join("")}</div></section>`).join("")
      : `<div class="vide"><b>Aucun doublon</b>Les doublons apparaîtront ici après une analyse.</div>`}`;
  $("#vider")?.addEventListener("click", async () => {
    if (!(await confirmerDefinitif({ titre: `Supprimer définitivement ${nb(d.mis_de_cote)} doublons ?`,
      texte: `Les doublons du dossier « Doublons » (${go(d.octets_cote)}) vont être effacés. Les meilleures versions restent dans la photothèque. <strong>Après, vous ne pourrez plus jamais les récupérer.</strong>`, secondes: 10 }))) return;
    const r = await api("vider_doublons"); toast(`${nb(r.supprimes)} doublons supprimés.`); await rafraichirEtat(); vue_doublons();
  });
  $("#plus-nettes")?.addEventListener("click", async () => { const r = await api("garder_plus_nettes"); toast(`${nb(r.rafales)} rafale${r.rafales > 1 ? "s" : ""} triée${r.rafales > 1 ? "s" : ""} : la plus nette est gardée.`); await rafraichirEtat(); vue_doublons(); });
  vue.querySelectorAll("[data-rafale]").forEach((b) => (b.onclick = async () => { await api("garder_rafale", { rafale: +b.dataset.rafale, id: +b.dataset.id }); toast("Meilleure photo gardée."); await rafraichirEtat(); vue_doublons(); }));
  vue.querySelectorAll(".groupe .vig:not([data-rafale])").forEach((b) => (b.onclick = () => ouvrirFiche(+b.dataset.id)));
}

// ------------------------------------------------------------------ Nettoyer
const COCHEES_PAR_DEFAUT = { floues: true, sombres: true, courtes: true };
const ICONES_NETTOYER = { floues: "info", sombres: "info", captures: "copie", whatsapp: "copie", courtes: "play", lourds: "disque" };
async function vue_nettoyer(cle) {
  const sections = await api("a_nettoyer");
  const total = sections.filter((x) => x.cle !== "lourds").reduce((a, x) => a + x.n, 0);
  cle = cle || params().s || (sections.find((x) => x.n && x.cle !== "lourds") || sections[0]).cle;
  const sec = sections.find((x) => x.cle === cle) || sections[0];
  vue.innerHTML = `<header class="entete"><div><h1>Nettoyer</h1><p>Tri Photos a repéré ${nb(total)} fichier${total > 1 ? "s" : ""} que vous voudrez sûrement supprimer. Tout passe par la corbeille : vous pourrez les récupérer.</p></div></header>
    <nav class="onglets" aria-label="Catégories">${sections.map((x) => `<button class="onglet${x.cle === sec.cle ? " actif" : ""}" data-s="${x.cle}">${icone(ICONES_NETTOYER[x.cle], "currentColor", 15)}${e(x.titre)}<span>${x.cle === "lourds" ? go(x.octets) : nb(x.n)}</span></button>`).join("")}</nav>
    <section class="carte" style="display:flex;flex-direction:column;gap:12px">
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap"><div style="flex:1;min-width:220px"><h2>${e(sec.titre)}</h2><p class="muted" style="margin:4px 0 0">${e(sec.texte)}${sec.n > sec.items.length ? ` Voici les ${nb(sec.items.length)} premiers.` : ""}</p></div>
        ${sec.items.length ? `<button class="btn petit" id="n-tout">Tout sélectionner</button>` : ""}</div>
      <div id="n-grille" data-groupe="n">${sec.items.length ? `<div class="grille-photos">${sec.items.map((m) => vignette(m, "", { coche: true, taille: sec.cle === "lourds" })).join("")}</div>`
        : `<div class="vide" style="padding:40px 10px"><b>Rien à nettoyer ici</b>Tout est propre dans cette catégorie.</div>`}</div>
    </section>`;
  vue.querySelectorAll("[data-s]").forEach((b) => (b.onclick = () => vue_nettoyer(b.dataset.s)));
  selection($("#n-grille"), () => vue_nettoyer(sec.cle));
  if (COCHEES_PAR_DEFAUT[sec.cle]) { sec.items.forEach((m) => SEL.ids.add(m.id)); majSelection($("#n-grille")); }
  $("#n-tout")?.addEventListener("click", () => {
    const ids = sec.items.map((m) => m.id); const tous = ids.every((i) => SEL.ids.has(i));
    ids.forEach((i) => (tous ? SEL.ids.delete(i) : SEL.ids.add(i))); majSelection($("#n-grille"));
  });
}

// ------------------------------------------------------------------ confirmation avec compte à rebours
// Pour toute suppression définitive : le bouton rouge ne s'active qu'à la fin du compte à rebours.
function confirmerDefinitif({ titre, texte, secondes = 10 }) {
  return new Promise((fin) => {
    const v = document.createElement("div");
    v.className = "voile"; v.id = "voile-confirmer";
    const C = 2 * Math.PI * 15;
    v.innerHTML = `<div class="boite confirmer" role="alertdialog" aria-labelledby="c-titre">
      <div class="danger-icone"><svg width="28" height="28" viewBox="0 0 24 24" fill="none" style="stroke:var(--rouge-vif)" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 3l10 18H2zM12 10v5M12 18h.01"/></svg></div>
      <h2 id="c-titre">${e(titre)}</h2>
      <p class="c-texte">${texte}</p>
      <p class="muted" style="margin:0;font-size:13px">Prenez quelques secondes pour y réfléchir : le bouton s'active à la fin du compte à rebours.</p>
      <div class="c-boutons"><button class="btn principal" id="c-non">Annuler</button>
        <button class="btn-definitif" id="c-oui" disabled><svg width="30" height="30" viewBox="0 0 36 36" aria-hidden="true" id="c-anneau"><circle cx="18" cy="18" r="15" fill="none" style="stroke:var(--rouge-bord)" stroke-width="4"/><circle id="c-arc" cx="18" cy="18" r="15" fill="none" style="stroke:var(--rouge-vif)" stroke-width="4" stroke-linecap="round" transform="rotate(-90 18 18)" stroke-dasharray="${C} ${C}"/><text id="c-n" x="18" y="23" text-anchor="middle" font-size="14" font-weight="700" style="fill:var(--rouge)">${secondes}</text></svg>Supprimer définitivement</button></div></div>`;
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

// ------------------------------------------------------------------ Trier (tri manuel Garder / Supprimer / Passer)
// Une photo à la fois : ← Supprimer, → Garder, ↓ Passer (on hésite : la photo revient plus tard), Ctrl+Z Annuler.
const TR = { items: [], i: 0, histo: [], filtre: "", total: 0, tous: 0, faits: 0, passes: new Set() };

async function chargerTri() {
  const f = TR.filtre;
  const args = f === "video" || f === "photo" ? { type: f } : f ? { mois: f } : {};
  args.passes = [...TR.passes];  // les photos passées reviennent en dernier
  const r = await api("a_trier", args);
  Object.assign(TR, { items: r.items, i: 0, total: r.total, tous: r.tous, faits: r.faits });
}

async function vue_trier() {
  const mois = await api("mois_a_trier");
  await chargerTri();
  const bouton = (id, classe, ic, texte, touche) =>
    `<div class="tri-action ${classe}"><button class="rond" id="${id}" aria-label="${texte}">${ic}</button><span>${texte}</span>${touche ? `<kbd>${touche}</kbd>` : ""}</div>`;
  vue.innerHTML = `
  <header class="tri-entete">
    <h1>Trier</h1>
    <select id="t-filtre" aria-label="Quoi trier">
      <option value="">Tout (${nb(mois.reduce((a, m) => a + m.reste, 0))} à trier)</option>
      <option value="photo">Photos uniquement</option><option value="video">Vidéos uniquement</option>
      ${mois.filter((m) => m.mois && m.reste).map((m) => { const [a, mo] = m.mois.split("-"); return `<option value="${m.mois}">${MOIS[+mo - 1]} ${a} (${m.reste})</option>`; }).join("")}
    </select>
    <div class="tri-progres"><div class="progres"><div id="t-barre"></div></div><span id="t-compte"></span></div>
    <a href="#corbeille" class="tri-corbeille" title="Voir la corbeille">${icone("corbeille", "currentColor", 15)}<span id="t-nbcorb">${nb(S.resume.corbeille)}</span></a>
  </header>
  <section class="tri-scene" id="t-vis" aria-label="Photo à trier"></section>
  <div class="tri-infos" id="t-infos"></div>
  <section class="tri-actions" aria-label="Décision">
    ${bouton("t-sup", "sup", icone("croix", "var(--c-rouge)", 30), "Supprimer", "←")}
    ${bouton("t-ann", "petit", icone("annuler", "var(--texte-3)", 20), "Annuler", "")}
    ${bouton("t-pas", "petit", icone("passer", "var(--texte-3)", 20), "Passer", "↓")}
    ${bouton("t-gar", "gar", icone("ok", "var(--vert-vif)", 30), "Garder", "→")}
  </section>`;
  $("#t-filtre").value = TR.filtre;
  $("#t-filtre").onchange = async () => { TR.filtre = $("#t-filtre").value; TR.histo = []; TR.passes.clear(); await chargerTri(); afficherTri(); };
  $("#t-sup").onclick = () => decider("supprimer");
  $("#t-gar").onclick = () => decider("garder");
  $("#t-pas").onclick = passerTri;
  $("#t-ann").onclick = annulerTri;
  afficherTri();
}

function afficherTri() {
  const vis = $("#t-vis");
  if (!vis) return;
  const m = TR.items[TR.i];
  $("#t-barre").style.width = (100 * TR.faits / (TR.tous || 1)) + "%";
  const reste = Math.max(0, TR.total - TR.i);
  $("#t-compte").innerHTML = `<b>${nb(TR.faits)}</b> sur ${nb(TR.tous)} · encore ${nb(reste)}`;
  $("#t-ann").disabled = !TR.histo.length;
  $("#t-sup").disabled = $("#t-gar").disabled = !m;
  $("#t-pas").disabled = !m || reste < 2;  // rien à passer s'il ne reste qu'une photo
  if (!m) {
    vis.innerHTML = `<div class="tri-fini">${icone("ok", "var(--vert-vif)", 44)}<b>Tout est trié !</b><span class="muted">Il ne reste rien à trier${TR.filtre ? " dans cette sélection" : ""}.</span>
      <a href="#corbeille" class="btn">Voir la corbeille</a></div>`;
    $("#t-infos").innerHTML = "";
    return;
  }
  vis.innerHTML = m.type === "video"
    ? `<video id="t-media" class="tri-media" src="/video/${m.id}?t=${T}" controls autoplay playsinline poster="${m.mini ? mini(m.id) : ""}"></video>`
    : `<img id="t-media" class="tri-media" src="/image/${m.id}?t=${T}" alt="${e(m.nom)}" draggable="false">`;
  const date = m.date ? dateLongue(m.date) : "Date inconnue";
  const autres = [m.lieu, m.personnes.join(", ")].filter(Boolean).map(e);
  $("#t-infos").innerHTML = `<b>${e(date)}</b>${autres.map((x) => ` · ${x}`).join("")}<span class="muted"> · ${e(m.nom)} · ${go(m.taille)}</span>`
    + (TR.passes.has(m.id) ? ` <span class="tri-deja">passée tout à l'heure</span>` : "")
    + (m.type === "video" ? ` · <button class="lien" id="t-vitesse">Vitesse ×2</button>` : "");
  const el = $("#t-media");
  if (m.type === "video") {
    el.onerror = () => { el.outerHTML = `<div class="tri-media video-ko" style="background-image:url('${mini(m.id)}')"><button class="btn" id="t-lecteur">Ouvrir dans le lecteur vidéo</button></div>`; $("#t-lecteur").onclick = () => api("ouvrir", { id: m.id, montrer: false }); };
    $("#t-vitesse").onclick = () => { const v = $("#t-media"); if (v?.tagName === "VIDEO") { v.playbackRate = v.playbackRate === 2 ? 1 : 2; $("#t-vitesse").textContent = v.playbackRate === 2 ? "Vitesse normale" : "Vitesse ×2"; } };
  } else {
    el.onerror = () => { el.outerHTML = `<div class="tri-media video-ko" style="background-image:url('${mini(m.id)}')"></div>`; };
  }
  // préchargement des 3 photos suivantes : l'affichage est immédiat
  TR.items.slice(TR.i + 1, TR.i + 4).forEach((x) => { if (x.type === "photo") new Image().src = `/image/${x.id}?t=${T}`; });
}

let triOccupe = false;
async function decider(action) {
  const m = TR.items[TR.i];
  if (!m || triOccupe) return;
  triOccupe = true;
  const media = $("#t-media");
  if (media?.tagName === "VIDEO") media.pause();
  appuye(action === "garder" ? "#t-gar" : "#t-sup");
  await animerSortie(action === "garder" ? 1 : -1);
  try {
    await api(action, { id: m.id });
    TR.histo.push({ id: m.id, action, i: TR.i });
    TR.passes.delete(m.id);
    TR.faits += action === "garder" ? 1 : 0;
    if (action === "supprimer") { TR.tous--; S.resume.corbeille++; $("#t-nbcorb").textContent = nb(S.resume.corbeille); $("#nb-corbeille").textContent = nb(S.resume.corbeille); }
    TR.i++;
    if (TR.i >= TR.items.length && TR.total > TR.items.length) { await chargerTri(); }
    $("#nb-trier").textContent = nb(Math.max(0, (S.resume.a_trier = (S.resume.a_trier || 1) - 1)));
  } finally { triOccupe = false; afficherTri(); }
}

// on hésite : la photo passe en fin de file et reviendra plus tard (rien n'est décidé)
async function passerTri() {
  const m = TR.items[TR.i];
  if (!m || triOccupe || TR.total - TR.i < 2) return;
  triOccupe = true;
  const media = $("#t-media");
  if (media?.tagName === "VIDEO") media.pause();
  appuye("#t-pas");
  await animerSortie(0);
  TR.passes.add(m.id);
  const partiel = TR.items.length < TR.total;  // la liste chargée n'est qu'un morceau de ce qui reste
  TR.items.splice(TR.i, 1);
  if (!partiel) TR.items.push(m);  // elle revient après toutes les autres
  else if (TR.i >= TR.items.length) await chargerTri();  // le serveur la renverra en dernier
  TR.histo.push({ id: m.id, action: "passer", item: m });
  triOccupe = false;
  afficherTri();
}

async function annulerTri() {
  const h = TR.histo.pop();
  if (!h || triOccupe) return;
  if (h.action === "passer") {  // on revient sur la photo passée
    TR.passes.delete(h.id);
    const idx = TR.items.findIndex((x) => x.id === h.id);
    if (idx >= 0) TR.items.splice(idx, 1);
    TR.items.splice(TR.i, 0, h.item);
    afficherTri();
    return;
  }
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

// petit retour visuel quand on choisit au clavier
function appuye(sel) {
  const b = $(sel);
  if (!b) return;
  b.classList.add("appuye");
  setTimeout(() => b.classList.remove("appuye"), 180);
}

// la photo s'en va doucement : à gauche (supprimer), à droite (garder), vers le bas (passer)
function animerSortie(sens) {
  return new Promise((ok) => {
    const el = $("#t-media");
    if (!el) return ok();
    el.style.transition = "transform .16s ease-in, opacity .16s ease-in";
    el.style.transform = sens ? `translateX(${sens * 60}px)` : "translateY(30px) scale(.97)";
    el.style.opacity = "0";
    setTimeout(ok, 160);
  });
}

// raccourcis clavier de l'écran Trier
document.addEventListener("keydown", (ev) => {
  if (!location.hash.startsWith("#trier") || $("#voile-confirmer") || $("#voile-maj") || ev.target.matches("input, select, textarea")) return;
  if (ev.key === "ArrowLeft") { ev.preventDefault(); decider("supprimer"); }
  else if (ev.key === "ArrowRight") { ev.preventDefault(); decider("garder"); }
  else if (ev.key === "ArrowDown") { ev.preventDefault(); passerTri(); }
  else if ((ev.key === "z" && (ev.ctrlKey || ev.metaKey)) || ev.key === "Backspace") { ev.preventDefault(); annulerTri(); }
  else if (ev.key === " ") { const v = $("#t-media"); if (v?.tagName === "VIDEO") { ev.preventDefault(); v.paused ? v.play() : v.pause(); } }
});

// ------------------------------------------------------------------ Corbeille
async function vue_corbeille() {
  const c = await api("corbeille");
  const quoi = [c.photos ? `${nb(c.photos)} photo${c.photos > 1 ? "s" : ""}` : "", c.videos ? `${nb(c.videos)} vidéo${c.videos > 1 ? "s" : ""}` : ""].filter(Boolean).join(" et ");
  vue.innerHTML = `<header class="entete"><div><h1>Corbeille</h1><p>${c.items.length ? `${quoi} · ${go(c.octets)}` : "La corbeille est vide."}</p></div>
    ${c.items.length ? `<div style="display:flex;gap:10px"><button class="btn" id="tout-recup">Tout récupérer</button><button class="btn rouge" id="vider-corb">Vider la corbeille</button></div>` : ""}</header>
    <div class="info-bleue">${icone("info", "var(--info-texte)", 18)}Les photos restent ici tant que vous ne videz pas la corbeille. Vous pouvez les récupérer à tout moment.</div>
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
      texte: `${quoi} (${go(c.octets)}) ${c.items.length > 1 ? "vont être effacées" : "va être effacée"} de votre ordinateur. <strong>Après, vous ne pourrez plus jamais ${c.items.length > 1 ? "les" : "la"} récupérer.</strong>`, secondes: 5 }))) return;
    const r = await api("supprimer_definitivement"); maj(`${nb(r.n)} fichiers supprimés définitivement, ${go(r.octets)} libérés.`);
  });
}

// ------------------------------------------------------------------ démarrage
(async () => {
  await rafraichirEtat();
  await route();
  if (S.etat.tache?.en_cours) { afficherProgres(S.etat.tache); suivre(); }
  if (S.etat.vient_de_maj) {
    toast(`Tri Photos a été mis à jour (${S.etat.vient_de_maj} → ${S.etat.version}). Tout est là, rien n'a été perdu.`);
    api("maj_vu").catch(() => {});
  }
  const signe = async () => { // signe de vie (et nouvelle version disponible ?)
    try { const et = await api("etat"); S.etat.maj = et.maj; majCarte(); } catch {}
  };
  setTimeout(signe, 6000);
  setInterval(signe, 20000);
})();
