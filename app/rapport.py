"""Le rapport à copier : tout ce qu'il faut pour comprendre à distance pourquoi une analyse ou un rangement
a été lent ou s'est bloqué (ordinateur, photothèque, dernières tâches étape par étape, fichiers lents,
journal). Pas de chemins complets : seulement les noms des emplacements et des fichiers."""
import json
import shutil
from datetime import datetime
from pathlib import Path

from .gardien import duree, fin_du_journal, genre_disque, ordinateur
from .rassembler import DERNIERES

NOMS_TACHES = {"analyser": "Dernière analyse", "ranger": "Dernier rangement"}
NOMS_OPTIONS = {"meilleur": "meilleure version", "reduites": "copies réduites", "copier": "ne rien effacer",
                "rafales": "rafales", "visages": "visages", "nuage": "fichiers du nuage"}


def nb(n):
    return f"{int(n or 0):,}".replace(",", " ")


def go(o):
    return f"{(o or 0) / 1e9:.1f} Go".replace(".", ",")


def virgule(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def _quand(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return iso or "?"


def _tache(s, L):
    L.append(f"{NOMS_TACHES.get(s.get('tache'), s.get('tache'))} : le {_quand(s.get('debut'))}, "
             f"{s.get('fin', '?')} en {duree(s.get('secondes'))}")
    if s.get("options"):
        L.append("  Options : " + ", ".join(NOMS_OPTIONS.get(k, k) for k, v in s["options"].items() if v))
    if s.get("sources"):
        L.append("  Emplacements : " + " ; ".join(
            f"« {k} »" + (f" (disque {v['genre']})" if v.get("genre") else "")
            + (f" {nb(v['trouves'])} fichiers" if v.get("trouves") is not None else "")
            for k, v in s["sources"].items()))
    if s.get("trouves") is not None:
        L.append(f"  Trouvés {nb(s['trouves'])} · déjà analysés {nb(s.get('deja'))} · à lire {nb(s.get('a_lire'))}"
                 + (f" · restés dans le nuage {nb(s['nuage'])}" if s.get("nuage") else ""))
    if s.get("phases"):
        L.append("  Étapes : " + " · ".join(f"{n} {duree(d)}" + (f" ({nb(t)})" if t else "")
                                            for n, d, t in s["phases"]))
    lec = s.get("lecture")
    if lec:
        n = sum(v[0] for v in lec["par_source"].values())
        lecture = next((d for p, d, _ in s.get("phases", []) if p.startswith("Lecture des dates")), 0)
        if n and lecture:
            L.append(f"  Lecture : {nb(n)} fichiers en {duree(lecture)}, soit {virgule(n / max(1, lecture))} par seconde")
        if lec["par_type"]:
            L.append("    par type (temps moyen) : " + ", ".join(
                f"{k or '?'} {nb(v[0])} ({virgule(v[1] / max(1, v[0]), 2)} s)" for k, v in list(lec["par_type"].items())[:8]))
        if len(lec["par_source"]) > 1:
            L.append("    par emplacement : " + ", ".join(
                f"« {k} » {nb(v[0])} ({virgule(v[1] / max(1, v[0]), 2)} s)" for k, v in lec["par_source"].items()))
        if lec["plus_lents"]:
            L.append("    les plus lents : " + ", ".join(f"{nom} {virgule(sec)} s" for sec, nom, _ in lec["plus_lents"][:6]))
        if lec.get("fils_bloques"):
            L.append(f"    fils de lecture restés bloqués : {lec['fils_bloques']}")
    b = s.get("bilan") or {}
    if b.get("bloques"):
        L.append(f"  Laissés de côté : {nb(len(b['bloques']))} — " + ", ".join(
            f"{x['nom']} ({x['raison']}" + (f", {duree(x['secondes'])}" if x.get("secondes") else "") + ")"
            for x in b["bloques"][:10]))
    if b.get("muets"):
        L.append("  Ne répondaient plus : " + ", ".join(f"« {x} »" for x in b["muets"]))
    if b.get("nuage"):
        L.append(f"  Restés dans le nuage (pas analysés) : {nb(b['nuage'])} ({go(b.get('nuage_octets'))})")
    if b.get("icloud"):
        L.append(f"  Fichiers iCloud pas téléchargés : {nb(b['icloud'])}")
    if "ranges" in b:
        L.append(f"  Rangés {nb(b['ranges'])} · copies vérifiées {nb(b.get('verifies'))} · échecs {nb(len(b.get('echecs', [])))}")
        for x in b.get("echecs", [])[:10]:
            L.append(f"    {x['nom']} : {x['raison']}")


def rapport(api):
    o = ordinateur()
    L = [f"Rapport Tri Photos — {datetime.now():%d/%m/%Y %H:%M}",
         f"Version {o['version']} · {o['systeme']} · {o['puce']} · {o['coeurs']} cœurs"
         + (f" · {round(o['memoire'] / 2 ** 30)} Go de mémoire" if o.get("memoire") else ""), ""]
    cat = api.cat
    if cat:
        try:
            du = shutil.disk_usage(cat.bibliotheque)
            g = genre_disque(cat.bibliotheque)
            L.append(f"Photothèque : {go(du.free)} libres sur {go(du.total)}" + (f" (disque {g})" if g else ""))
        except OSError:
            L.append("Photothèque : disque introuvable")
        r = cat.un("""SELECT COUNT(*) n, SUM(statut='garde') g, SUM(statut='nouveau') a, SUM(statut='doublon') d,
                      SUM(statut='corbeille') c, SUM(probleme IS NOT NULL AND statut IN ('nouveau','garde')) p,
                      SUM(miniature=0 AND statut IN ('nouveau','garde')) sans FROM medias""")
        L.append(f"Catalogue : {nb(r['n'])} fichiers — {nb(r['g'])} rangés, {nb(r['a'])} à ranger, {nb(r['d'])} doublons, "
                 f"{nb(r['c'])} à la corbeille, {nb(r['p'])} pas lisibles, {nb(r['sans'])} sans aperçu")
        L.append(f"Visages : {nb(cat.un('SELECT COUNT(*) n FROM visages')['n'])}, "
                 f"personnes : {nb(cat.un('SELECT COUNT(*) n FROM personnes')['n'])}")
    else:
        L.append("Pas encore de photothèque.")
    m = api.moteur
    if m and m.etat.get("en_cours") and m.etat.get("tache") != "compter":
        e = m.etat
        reste = m.estimer()
        L += ["", f"En cours : {e.get('tache')} — {e.get('phase')}"
              + (f", {nb(e.get('fait'))} / {nb(e.get('total'))}" if e.get("total") else "")
              + (f", encore environ {duree(reste)}" if reste else "")]
        if e.get("alerte"):
            L.append(f"  Alerte : {e['alerte']}")
        for c in e.get("conseils") or []:
            L.append(f"  Conseil : {c}")
        if m.suivi:
            L.append("  Étapes : " + " · ".join(f"{n} {duree(d)}" for n, d, _ in m.suivi["phases"][:-1])
                     + f" · {m.suivi['phases'][-1][0]} (en cours)" if m.suivi["phases"] else "")
    try:
        dernieres = json.loads(DERNIERES.read_text(encoding="utf-8")) if DERNIERES.exists() else {}
    except Exception:
        dernieres = {}
    for cle in ("analyser", "ranger"):
        if cle in dernieres:
            L.append("")
            _tache(dernieres[cle], L)
    L += ["", "Journal (dernières lignes) :"] + ["  " + x for x in fin_du_journal(40)]
    texte = "\n".join(L)
    return texte.replace(str(Path.home()), "~")  # pas le nom de l'utilisateur
