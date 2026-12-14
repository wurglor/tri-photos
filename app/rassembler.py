"""Le moteur : fouiller les emplacements, analyser, repérer les doublons,
puis ranger tout dans la photothèque."""
import csv
import hashlib
import heapq
import io
import json
import os
import shutil
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import analyse
from .config import DATA_DIR, DOSSIERS_IGNORES, MOIS, RAW_EXT
from .gardien import (ESSAIS_MAX, LENT, LIMITE, SILENCE, SILENCE_RECHERCHE, Allure, Bloque, Ouvriers,
                      dans_le_nuage, duree, eveil, genre_disque, icloud_absent, lister_sous_garde, noter, sous_garde)
from .exports import Exports
from .lieux import Geocodeur

SEUIL_REDUITE = 4    # distance dhash max pour « même photo, autre taille »
SEUIL_RAFALE = 12    # distance dhash max pour « photos presque identiques »
SEUIL_VIDEO_MOY, SEUIL_VIDEO_MAX = 6, 10  # vidéos : distance moyenne / maximale des 3 images
TAILLE_MIN_PHOTO = 320  # en dessous : icônes, stickers… ignorés
MARGE_DISQUE = 500 * 1024 * 1024  # toujours laisser au moins 500 Mo libres
NB_TRAVAILLEURS = max(2, min(8, os.cpu_count() or 4))  # fichiers analysés en même temps
DERNIERES = DATA_DIR / "dernieres-taches.json"  # résumé des dernières analyse et rangement (rapport)


# ------------------------------------------------------------------ outils
def nettoyer(nom):
    for c in '<>:"/\\|?*':
        nom = nom.replace(c, "-")
    return nom.strip(" .") or "Sans nom"


def distance(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def lister(racine: Path, exclure: Path, stop, jsons=None, pouls=False, icloud=None):
    """Parcourt un emplacement et renvoie les photos/vidéos trouvées
    (et range les fichiers .json dans la liste « jsons » si elle est donnée : exports Google / Facebook).
    pouls : donne aussi None à chaque dossier visité (signe que ça avance, pour `lister_sous_garde`).
    icloud : liste où noter les fichiers iCloud restés en ligne (« .IMG_1.HEIC.icloud »)."""
    racine = Path(racine)
    for dossier, sous, fichiers in os.walk(racine, onerror=lambda e: None):
        if stop():
            return
        if pouls:
            yield None
        d = Path(dossier)
        if exclure and (d == exclure or exclure in d.parents):
            sous[:] = []
            continue
        garder = []
        for s in sous:
            sl = s.lower()
            if s.startswith(".") or sl in DOSSIERS_IGNORES:
                continue
            if sl.endswith(".photoslibrary"):
                garder.append(s)  # bibliothèque Photos du Mac : seuls les originaux
                continue
            garder.append(s)
        sous[:] = garder
        dans_biblio_mac = any(x.lower().endswith(".photoslibrary") for x in d.parts)
        if dans_biblio_mac and not any(x.lower() in ("originals", "masters") for x in d.parts):
            continue
        for f in fichiers:
            if f.startswith(".") or f.startswith("._"):
                if icloud is not None and f.endswith(".icloud"):
                    vrai = icloud_absent(f)
                    if vrai and analyse.type_de(Path(vrai)):
                        icloud.append(d / vrai)
                continue
            p = d / f
            if analyse.type_de(p):
                yield p
            elif jsons is not None and f.lower().endswith(".json"):
                jsons.append(p)


QUALITE_DATE = {"exif": 3, "video": 3, "export": 2, "nom": 1}  # date sûre > date du nom > date du fichier


def meilleur(groupe):
    """La meilleure version : plus de pixels, puis date et GPS présents, puis fichier le plus lourd."""
    return max(groupe, key=lambda m: ((m["largeur"] or 0) * (m["hauteur"] or 0),
                                      QUALITE_DATE.get(m["date_src"], 0),
                                      m["lat"] is not None, m["taille"] or 0, -(m["id"])))


# ------------------------------------------------------------------ le moteur
class Moteur:
    def __init__(self, cat):
        self.cat = cat
        self.etat = {"en_cours": False, "phase": "", "fait": 0, "total": 0, "message": "", "erreur": None}
        self.comptes = {}
        self.arret = threading.Event()
        self.geo = Geocodeur()
        self._visages = None
        self.allure = Allure()
        self._allure_lock = threading.Lock()
        self.suivi = None  # ce qui se passe pendant la tâche en cours (durées, fichiers lents…), pour le rapport

    # -- tâches en arrière-plan ------------------------------------------------
    def lancer(self, nom, fn, *args):
        if self.etat["en_cours"] and self.etat.get("tache") == "compter" and nom != "compter":
            self.arret.set()  # le comptage (simple aperçu) laisse la place à l'analyse ou au rangement
            limite = time.monotonic() + 5
            while self.etat["en_cours"] and time.monotonic() < limite:
                time.sleep(0.05)
        if self.etat["en_cours"]:
            return False
        self.arret.clear()
        self.etat.update(en_cours=True, tache=nom, phase="", fait=0, total=0, message="", erreur=None,
                         alerte=None, conseils=[], bilan=None, poids_fait=0, poids_total=0)
        t0 = time.monotonic()
        self.suivi = {"tache": nom, "debut": datetime.now().isoformat(timespec="seconds"), "phases": [],
                      "_t": t0} if nom != "compter" else None

        def travail():
            if self.suivi:
                noter(f"Début : {nom}")
            fin = "terminée"
            try:
                with eveil():  # pas de mise en veille de l'ordinateur pendant le travail
                    fn(*args)
                if self.arret.is_set():
                    fin = "arrêtée"
            except Exception as e:  # on remonte l'erreur à l'écran
                import traceback
                traceback.print_exc()
                self.etat["erreur"] = str(e)
                fin = f"erreur : {e}"
            finally:
                try:
                    self.geo.sauver()
                    if self.suivi:
                        self._fin_suivi(fin, time.monotonic() - t0)
                finally:
                    self.etat.update(en_cours=False, alerte=None)
        threading.Thread(target=travail, daemon=True).start()
        return True

    def phase(self, nom, total=0):
        s = self.suivi
        if s is not None:
            t = time.monotonic()
            if s["phases"]:
                s["phases"][-1][1] = round(t - s["_t"], 1)
            s["phases"].append([nom, 0, total])
            s["_t"] = t
        self.etat.update(phase=nom, fait=0, total=total, message="", alerte=None, poids_fait=0, poids_total=0)

    def _fin_suivi(self, fin, secondes):
        """Garde le résumé de la tâche (pour le rapport à copier) et l'écrit dans le journal."""
        s = self.suivi
        if s["phases"]:
            s["phases"][-1][1] = round(time.monotonic() - s["_t"], 1)
            if s["phases"][-1][2] == 0:
                s["phases"][-1][2] = self.etat.get("total") or 0
        s.pop("_t", None)
        s.update(fin=fin, secondes=round(secondes), bilan=self.etat.get("bilan"))
        noter(f"Fin : {s['tache']} {fin} en {duree(secondes)} — "
              + " ; ".join(f"{n} {duree(d)}" for n, d, _ in s["phases"]))
        try:
            d = json.loads(DERNIERES.read_text(encoding="utf-8")) if DERNIERES.exists() else {}
        except Exception:
            d = {}
        d[s["tache"]] = s
        try:
            DERNIERES.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        except OSError:
            pass

    def estimer(self):
        """Temps restant (en secondes) de l'étape en cours, ou None si on ne sait pas encore."""
        e = self.etat
        if not e.get("en_cours"):
            return None
        with self._allure_lock:
            if e.get("poids_total"):  # rangement : selon le poids des fichiers (une vidéo est plus longue)
                return self.allure.estimer((e.get("tache"), e.get("phase"), 1), e.get("poids_fait", 0), e["poids_total"])
            return self.allure.estimer((e.get("tache"), e.get("phase")), e.get("fait", 0), e.get("total", 0))

    def visages(self):
        if self._visages is None:
            from .visages import Visages
            self._visages = Visages()
        return self._visages

    def _chercher(self, chemin, nom, stop, jsons=None, icloud=None):
        """Les photos et vidéos d'un emplacement. Si l'emplacement cesse de répondre (disque débranché,
        réseau coupé), on s'arrête là pour lui (Bloque) au lieu d'attendre sans fin."""
        def alerte(muet):
            self.etat["alerte"] = (f"« {nom} » ne répond plus depuis {duree(muet)}… S'il ne répond pas d'ici "
                                   f"{duree(max(1, SILENCE_RECHERCHE - muet))}, on passe à la suite.") if muet else None
        yield from lister_sous_garde(lister, Path(chemin), self.cat.bibliotheque, stop, jsons, icloud=icloud,
                                     alerte=alerte, arret=stop)

    # -- 1. compter rapidement ce que contient chaque emplacement ---------------
    def compter(self, sources):
        self.phase("Recherche des photos et vidéos", len(sources))
        for s in sources:
            if self.arret.is_set():
                break
            n = 0
            self.etat["message"] = s
            try:
                for _ in self._chercher(s, s, self.arret.is_set):
                    n += 1
                    if n % 200 == 0:
                        self.comptes[s] = n
            except Bloque:
                noter(f"Comptage : « {s} » ne répond plus")
            self.comptes[s] = n
            self.etat["fait"] += 1
            self.etat["alerte"] = None

    # -- 2. analyser : dates, lieux, visages, doublons (sans rien déplacer) -----
    def analyser(self, sources, options):
        cat = self.cat
        stop = self.arret.is_set
        noms = {s["chemin"]: s.get("nom") or s["chemin"] for s in sources}
        bilan = {"bloques": [], "nuage": 0, "nuage_octets": 0, "nuage_sources": [], "icloud": 0, "muets": []}
        self.etat["bilan"] = bilan
        suivi = self.suivi if self.suivi is not None else {}
        suivi["sources"] = {noms[s]: {"genre": genre_disque(s)} for s in noms}
        suivi["options"] = options

        self.phase("Recherche des photos et vidéos")
        trouves, jsons, icloud = [], [], []
        for s, nom in noms.items():
            avant = len(trouves)
            try:
                for p in self._chercher(s, nom, stop, jsons, icloud):
                    trouves.append((p, nom))
                    if len(trouves) % 100 == 0:
                        self.etat["message"] = f"{len(trouves)} fichiers trouvés"
            except Bloque:
                bilan["muets"].append(nom)
                noter(f"Recherche : « {nom} » ne répond plus, laissé de côté pour cette fois")
            self.etat["alerte"] = None
            suivi["sources"][nom]["trouves"] = len(trouves) - avant
        bilan["icloud"] = len(icloud)
        if stop():
            return

        # exports Google Photos / Facebook / Instagram : dates et lieux rangés dans des .json
        exports = Exports()
        if jsons:
            self.phase("Lecture des exports Google Photos / Facebook", len(jsons))
            for j in jsons:
                if stop():
                    return
                self.etat["fait"] += 1
                exports.ajouter(j)

        # ce qui est déjà au catalogue n'est pas relu ; les fichiers restés dans le nuage sont laissés de côté
        self.phase("Lecture des dates, lieux et visages", len(trouves))
        self.etat["message"] = "Vérification des fichiers déjà analysés…"
        avec_visages = options.get("visages", True)
        avec_nuage = options.get("nuage", False)
        a_faire = []  # (fichier à lire, origine dans le catalogue, source, limite en secondes)
        connus = cat.connus()
        deja = 0
        for p, source in trouves:
            if stop():
                return
            self.etat["fait"] += 1
            try:
                st = p.stat()
            except OSError:
                continue
            c = connus.get(str(p))
            meme = c and c[0] == st.st_size and abs(c[1] - st.st_mtime) < 2 and c[2] >= analyse.ANALYSE_V
            if meme and (not c[3] or (c[4] or 0) >= ESSAIS_MAX):
                deja += 1  # déjà analysé lors d'un passage précédent (ou laissé de côté trop souvent)
                continue
            if not avec_nuage and dans_le_nuage(st):
                bilan["nuage"] += 1
                bilan["nuage_octets"] += st.st_size
                if source not in bilan["nuage_sources"]:
                    bilan["nuage_sources"].append(source)
                continue
            essais = (c[4] or 0) if meme and c[3] else 0  # déjà laissé de côté une fois : plus de temps
            a_faire.append((p, str(p), source, LIMITE * (1 + essais)))
        # fichiers déjà déplacés dans la photothèque par une ancienne version : on relit la copie rangée
        for m in cat.q("""SELECT origine, chemin, source FROM medias WHERE chemin IS NOT NULL
                          AND IFNULL(analyse_v,0) < ? AND statut IN ('nouveau','garde','compagnon')""", (analyse.ANALYSE_V,)):
            if m["origine"] not in connus or not Path(m["origine"]).exists():
                if Path(m["chemin"]).exists():
                    a_faire.append((Path(m["chemin"]), m["origine"], m["source"], LIMITE))
        suivi.update(trouves=len(trouves), deja=deja, a_lire=len(a_faire), nuage=bilan["nuage"])
        self.etat.update(fait=0, total=len(a_faire), message="", deja=deja)
        if avec_visages and a_faire:
            self.visages()  # télécharge les modèles une seule fois, avant le travail en parallèle
        self._lire(a_faire, exports, avec_visages, bilan, suivi)
        if stop():
            return

        self.doublons(options, stop)
        if stop():
            return

        # lieux des fichiers analysés par une ancienne version (instantané : liste des villes intégrée)
        a_localiser = cat.q("SELECT id, lat, lon FROM medias WHERE lat IS NOT NULL AND lieu IS NULL AND statut NOT IN ('supprime')")
        self.phase("Recherche des lieux", len(a_localiser))
        lignes = []
        for m in a_localiser:
            self.etat["fait"] += 1
            r = self.geo.lieu(m["lat"], m["lon"])
            if r:
                lignes.append((r["lieu"], r["ville"], r["pays"], m["id"]))
        cat.exm("UPDATE medias SET lieu=?, ville=?, pays=? WHERE id=?", lignes)
        self.geo.sauver()

        if avec_visages:
            self.phase("Regroupement des visages")
            from .visages import regrouper
            regrouper(cat, self.etat, stop)
        cat.statistiques()

    def _lire(self, a_faire, exports, avec_visages, bilan, suivi):
        """Lit les fichiers en parallèle (un par cœur), sous surveillance : un fichier trop long est laissé
        de côté au bout de sa limite (noté quand même, pour être rangé) et l'analyse continue."""
        cat = self.cat
        stop = self.arret.is_set
        local = threading.local()
        muettes = set()  # emplacements qui ne répondent plus : leurs fichiers restants attendront

        def travail(x):
            p, origine, source = x[0], x[1], x[2]
            if source in muettes:
                return "muet"
            info, img = analyse.analyser(p, exports.trouver(Path(origine)))
            if info["type"] == "photo" and img is not None and max(img.size) < TAILLE_MIN_PHOTO \
                    and max(info.get("largeur") or 0, info.get("hauteur") or 0) < TAILLE_MIN_PHOTO:
                return None  # icône, sticker, image de site web…
            mini, visages = None, []
            if img is not None:
                v = img.copy()
                v.thumbnail((480, 480), Image.BILINEAR)
                b = io.BytesIO()
                v.save(b, "JPEG", quality=82)
                mini = b.getvalue()
                if avec_visages and info["type"] == "photo":
                    if not hasattr(local, "v"):
                        from .visages import Visages
                        local.v = Visages()
                    try:
                        for boite, score, emb, vis in local.v.trouver(img):
                            b = io.BytesIO()
                            vis.save(b, "JPEG", quality=85)
                            visages.append((boite, score, emb, b.getvalue()))
                    except Exception as e:
                        print("visages :", e, file=sys.stderr)
            return info, mini, visages

        n = NB_TRAVAILLEURS
        ouv = Ouvriers(n, travail)
        suite = iter(a_faire)
        envoyes = regles = 0
        fin_envoi = False
        arret_t = None
        valide_t = time.monotonic()
        d_affilee = defaultdict(int)                  # source -> fichiers bloqués d'affilée
        par_source = defaultdict(lambda: [0, 0.0])    # source -> [fichiers, secondes]
        par_type = defaultdict(lambda: [0, 0.0])      # extension -> [fichiers, secondes]
        plus_lents = []                               # (secondes, nom, source) : les 10 plus lents
        conseils = self.etat["conseils"]
        try:
            while True:
                if stop() and arret_t is None:  # « Arrêter » : on ne commence plus rien
                    arret_t = time.monotonic()
                    regles += ouv.vider()
                    fin_envoi = True
                while not fin_envoi and envoyes - regles < n * 3:  # quelques fichiers d'avance (mémoire)
                    x = next(suite, None)
                    if x is None:
                        fin_envoi = True
                        break
                    ouv.envoyer(x)
                    envoyes += 1
                if fin_envoi and regles >= envoyes:
                    break
                res = ouv.resultat(0.3)
                if res:
                    regles += 1
                    x, r, err, secondes = res
                    p, origine, source = x[0], x[1], x[2]
                    self.etat["fait"] += 1
                    self.etat["message"] = p.name
                    if r == "muet":
                        continue
                    d_affilee[source] = 0
                    ps, pt = par_source[source], par_type[p.suffix.lower()]
                    ps[0] += 1
                    ps[1] += secondes
                    pt[0] += 1
                    pt[1] += secondes
                    heapq.heappush(plus_lents, (round(secondes, 1), p.name, source))
                    if len(plus_lents) > 10:
                        heapq.heappop(plus_lents)
                    if ps[0] % 25 == 0:
                        self._conseil_lenteur(source, par_source, suivi, conseils)
                    if err is not None:
                        noter(f"Lecture impossible : {p.name} ({source}) : {err!r}")
                        self._probleme(x, "illisible", bilan)
                        continue
                    if r is None:
                        continue
                    info, mini, visages = r
                    info.update(origine=origine, source=source, statut="nouveau", chemin=None, meilleur_id=None,
                                raison=None, probleme=None, essais=None)
                    if info.get("lat") is not None:
                        info.update(self.geo.lieu(info["lat"], info["lon"]) or {})
                    cat.enregistrer_analyse(info, mini, visages)

                # surveillance des fichiers en cours de lecture
                attente = []
                for k, x, s in ouv.en_cours():
                    if arret_t is not None and time.monotonic() - arret_t > 3:
                        if ouv.abandonner(k):  # arrêt demandé : on n'attend pas les fichiers lents
                            regles += 1
                    elif s > x[3]:
                        if ouv.abandonner(k):
                            regles += 1
                            self.etat["fait"] += 1
                            noter(f"Fichier trop long à lire, laissé de côté après {duree(s)} : {x[0].name} ({x[2]})")
                            self._probleme(x, "trop long à lire", bilan, s)
                            d_affilee[x[2]] += 1
                            if d_affilee[x[2]] >= 3 and x[2] not in muettes:
                                muettes.add(x[2])
                                if x[2] not in bilan["muets"]:
                                    bilan["muets"].append(x[2])
                                noter(f"« {x[2]} » ne répond plus : ses fichiers restants attendront la prochaine analyse")
                    elif s > LENT:
                        attente.append((s, x))
                if muettes:
                    self.etat["alerte"] = (f"« {', '.join(sorted(muettes))} » ne répond plus : ses fichiers restants "
                                           f"seront lus à la prochaine analyse.")
                elif attente:
                    s, x = max(attente, key=lambda a: a[0])
                    self.etat["alerte"] = (f"« {x[0].name} » est long à lire ({duree(s)})… S'il ne se débloque pas, il "
                                           f"sera laissé de côté dans {duree(max(1, x[3] - s))} (il sera quand même rangé).")
                else:
                    self.etat["alerte"] = None
                if time.monotonic() - valide_t > 2:
                    cat.valider()
                    valide_t = time.monotonic()
        finally:
            ouv.vider()
            ouv.fermer()
            cat.valider()
            self.etat["alerte"] = None
            suivi["lecture"] = {
                "par_source": {k: [v[0], round(v[1], 1)] for k, v in par_source.items()},
                "par_type": {k: [v[0], round(v[1], 1)] for k, v in sorted(par_type.items(), key=lambda a: -a[1][0])},
                "plus_lents": sorted(plus_lents, reverse=True),
                "fils_bloques": ouv.bloques,
            }

    def _probleme(self, x, raison, bilan, secondes=None):
        """Un fichier qu'on n'a pas pu lire : noté quand même au catalogue (date du nom ou du fichier),
        pour être rangé comme les autres, sans aperçu ; il sera réessayé une fois à la prochaine analyse."""
        p, origine, source = x[0], x[1], x[2]
        try:  # même ça peut bloquer si le disque ne répond plus : on ne l'attend pas
            st = sous_garde(p.stat, silence=10)
        except (Bloque, OSError):
            return
        d = analyse.date_du_nom(p.name)
        date, src = (d, "nom") if d else (datetime.fromtimestamp(st.st_mtime), "fichier")
        self.cat.enregistrer_probleme({
            "origine": origine, "source": source, "nom": p.name, "type": analyse.type_de(p), "taille": st.st_size,
            "mtime": st.st_mtime, "date": date.isoformat(timespec="seconds"), "date_src": src, "statut": "nouveau",
            "categorie": analyse.categorie(p), "analyse_v": analyse.ANALYSE_V, "probleme": raison})
        if len(bilan["bloques"]) < 200:
            bilan["bloques"].append({"nom": p.name, "source": source, "raison": raison,
                                     "secondes": round(secondes) if secondes else None})

    def _conseil_lenteur(self, source, par_source, suivi, conseils):
        """Un emplacement beaucoup plus lent que la normale (disque réseau, vieille clé USB, nuage…) : on le dit."""
        n, s = par_source[source]
        moy = s / n
        autres = [v[1] / v[0] for k, v in par_source.items() if k != source and v[0] >= 25]
        seuil = max(3.0, 4 * min(autres)) if autres else 3.0
        if moy <= seuil or any(source in c for c in conseils):
            return
        genre = (suivi.get("sources", {}).get(source) or {}).get("genre")
        quoi = {"réseau": "c'est un disque réseau", "amovible": "c'est un disque ou une clé USB"}.get(genre)
        conseils.append(f"Les fichiers de « {source} » sont lents à lire ({f'{moy:.1f}'.replace('.', ',')} s chacun"
                        f"{', ' + quoi if quoi else ''}). Copier d'abord ces photos sur l'ordinateur, ou brancher "
                        f"le disque directement sur l'ordinateur plutôt que par un câble rallonge ou un hub, "
                        f"irait beaucoup plus vite.")
        noter(f"Conseil : « {source} » lent ({moy:.1f} s par fichier)")

    def doublons(self, options, stop):
        """Marque les doublons exacts, les copies réduites et les rafales."""
        with self.cat.lot():
            self._doublons(options, stop)

    def _doublons(self, options, stop):
        cat = self.cat
        self.phase("Recherche des doublons")
        tous = cat.q("SELECT * FROM medias WHERE (statut != 'doublon' OR meilleur_id IS NULL) AND statut NOT IN ('corbeille','supprime')")
        # a) même taille -> empreinte exacte (sha1) seulement si nécessaire
        par_taille = defaultdict(list)
        for m in tous:
            par_taille[m["taille"]].append(m)
        a_hacher = [m for g in par_taille.values() if len(g) > 1 for m in g if not m["sha1"]]
        self.etat["total"] = len(a_hacher)
        self.etat["poids_total"] = sum(m["taille"] or 0 for m in a_hacher)
        for m in a_hacher:
            if stop():
                return
            self.etat["fait"] += 1
            self.etat["message"] = m["nom"]
            chemin = Path(m["chemin"] or m["origine"])
            suivi = {}

            def alerte(muet, nom=m["nom"]):
                self.etat["alerte"] = (f"« {nom} » ne se lit plus depuis {duree(muet)}… S'il ne repart pas d'ici "
                                       f"{duree(max(1, SILENCE - muet))}, on passe au suivant.") if muet else None
            try:  # un fichier qui ne se lit plus (disque débranché…) est passé au bout de SILENCE secondes
                m["sha1"] = sous_garde(lambda: analyse.sha1(chemin, suivi), suivi, alerte=alerte)
                cat.maj(m["id"], sha1=m["sha1"])
            except Bloque:
                noter(f"Empreinte impossible (plus de réponse) : {m['nom']} ({m['source']})")
            except Exception:
                pass
            self.etat["poids_fait"] += m["taille"] or 0

        garder_meilleur = options.get("meilleur", True)
        choisir = meilleur if garder_meilleur else (lambda g: min(g, key=lambda m: m["id"]))
        doublon_de = {}

        def marquer(groupe, raison):
            vivants = [m for m in groupe if m["id"] not in doublon_de]
            if len(vivants) < 2:
                return
            # une version déjà rangée dans la photothèque reste la référence
            deja = [m for m in vivants if m["chemin"]]
            ref = choisir(deja) if deja else choisir(vivants)
            for m in vivants:
                if m is not ref:
                    doublon_de[m["id"]] = (ref["id"], raison)

        par_sha = defaultdict(list)
        for m in tous:
            if m["sha1"]:
                par_sha[m["sha1"]].append(m)
        for g in par_sha.values():
            marquer(g, "identique")

        # compagnons : la petite vidéo d'une Live Photo, ou le RAW pris en même temps qu'un JPEG.
        # Ils suivent leur photo (rangés à côté, corbeille ensemble) et n'apparaissent pas à part.
        compagnons = {}
        par_nom = defaultdict(list)
        for m in tous:
            if m["id"] not in doublon_de:
                o = Path(m["origine"])
                par_nom[(str(o.parent).lower(), o.stem.lower())].append(m)
        for g in par_nom.values():
            if len(g) < 2:
                continue
            principales = [m for m in g if m["type"] == "photo" and Path(m["origine"]).suffix.lower() not in RAW_EXT]
            if not principales:
                continue
            ref = meilleur(principales)
            for m in g:
                if m in principales or not _meme_moment(m, ref):
                    continue
                if m["type"] == "video" and (m["duree"] or 99) <= 6:
                    compagnons[m["id"]] = (ref["id"], "live")
                elif m["type"] == "photo":
                    compagnons[m["id"]] = (ref["id"], "raw")

        photos = [m for m in tous if m["type"] == "photo" and m["dhash"] and m["id"] not in doublon_de
                  and m["id"] not in compagnons]
        if options.get("reduites", True):
            # principe des tiroirs : deux empreintes à ≤ 4 bits ont au moins un des 5 morceaux identique
            seaux = defaultdict(list)
            for m in photos:
                h = int(m["dhash"], 16)
                for k in range(5):
                    seaux[(k, (h >> (k * 13)) & 0x1FFF)].append(m)
            union = {m["id"]: m["id"] for m in photos}

            def racine(i):
                while union[i] != i:
                    union[i] = union[union[i]]
                    i = union[i]
                return i
            for g in seaux.values():
                if len(g) < 2 or len(g) > 400:
                    continue
                for i in range(len(g)):
                    for j in range(i + 1, len(g)):
                        a, b = g[i], g[j]
                        if distance(a["dhash"], b["dhash"]) <= SEUIL_REDUITE and _meme_cadrage(a, b) \
                                and not _prises_differentes(a, b):
                            union[racine(a["id"])] = racine(b["id"])
            groupes = defaultdict(list)
            for m in photos:
                groupes[racine(m["id"])].append(m)
            for g in groupes.values():
                marquer(g, "reduite")

        # vidéos recompressées (WhatsApp, réduites…) : même durée, mêmes images à 20, 50 et 80 %
        if options.get("reduites", True):
            videos = sorted((m for m in tous if m["type"] == "video" and m["vhash"] and m["duree"]
                             and m["id"] not in doublon_de and m["id"] not in compagnons), key=lambda m: m["duree"])
            union = {m["id"]: m["id"] for m in videos}

            def racine_v(i):
                while union[i] != i:
                    union[i] = union[union[i]]
                    i = union[i]
                return i
            for i, a in enumerate(videos):
                for b in videos[i + 1:]:
                    if b["duree"] - a["duree"] > max(1.0, 0.02 * a["duree"]):
                        break
                    if _meme_cadrage(a, b) and _meme_video(a["vhash"], b["vhash"]):
                        union[racine_v(a["id"])] = racine_v(b["id"])
            groupes = defaultdict(list)
            for m in videos:
                groupes[racine_v(m["id"])].append(m)
            for g in groupes.values():
                marquer(g, "reduite")

        # rafales : photos prises à moins de 3 s d'écart et presque identiques
        cat.ex("UPDATE medias SET rafale=NULL")
        if options.get("rafales", False):
            restantes = sorted((m for m in photos if m["id"] not in doublon_de), key=lambda m: m["date"] or "")
            num, prec = 0, None
            for m in restantes:
                if prec and m["date_src"] == "exif" and prec["date_src"] == "exif" and \
                        abs((datetime.fromisoformat(m["date"]) - datetime.fromisoformat(prec["date"])).total_seconds()) <= 3 \
                        and distance(m["dhash"], prec["dhash"]) <= SEUIL_RAFALE:
                    if not prec.get("_rafale"):
                        num += 1
                        prec["_rafale"] = num
                        cat.maj(prec["id"], rafale=num)
                    m["_rafale"] = prec["_rafale"]
                    cat.maj(m["id"], rafale=num)
                prec = m

        # enregistrement
        lignes = []
        for m in tous:
            if m["id"] in doublon_de:
                ref, raison = doublon_de[m["id"]]
                lignes.append(("doublon", ref, raison, None, m["id"]))
            elif m["id"] in compagnons:
                ref, genre = compagnons[m["id"]]
                lignes.append(("compagnon", None, genre, ref, m["id"]))
            elif m["statut"] != "garde" or m["meilleur_id"] or m["compagnon_de"]:
                lignes.append(("garde" if m["chemin"] else "nouveau", None, None, None, m["id"]))
        cat.exm("UPDATE medias SET statut=?, meilleur_id=?, raison=?, compagnon_de=? WHERE id=?", lignes)
        cat.ex("DELETE FROM visages WHERE media_id IN (SELECT id FROM medias WHERE statut IN ('doublon','compagnon'))")

    # -- 3. ranger dans la photothèque -------------------------------------------
    def dossier_cible(self, m):
        d = datetime.fromisoformat(m["date"])
        mois = f"{d.month:02d} {MOIS[d.month - 1]}"
        if m["lieu"]:
            mois += f" - {nettoyer(m['lieu'])}"
        return self.cat.bibliotheque / f"{d.year}" / mois

    def ranger(self, options):
        with self.cat.lot():
            self._ranger(options)

    def _ranger(self, options):
        cat = self.cat
        deplacer = not options.get("copier", True)
        a_ranger = cat.q("SELECT * FROM medias WHERE statut='nouveau' ORDER BY date")
        compagnons = cat.q("SELECT * FROM medias WHERE statut='compagnon' AND chemin IS NULL")
        dbl = cat.q("SELECT * FROM medias WHERE statut='doublon' AND chemin IS NULL") if deplacer else []
        bilan = {"ranges": 0, "verifies": 0, "echecs": []}
        self.etat["bilan"] = bilan

        # 1) assez de place ? (un déplacement sur le même disque ne prend pas de place)
        bib = cat.bibliotheque
        bib.mkdir(parents=True, exist_ok=True)
        besoin = sum(m["taille"] or 0 for m in a_ranger + compagnons + dbl
                     if not (deplacer and _meme_disque(Path(m["origine"]), bib)))
        libre = shutil.disk_usage(bib).free
        if besoin + MARGE_DISQUE > libre:
            raise RuntimeError(
                f"Pas assez de place sur le disque de la photothèque : il faut {_go(besoin)} (plus 500 Mo de marge), "
                f"il reste {_go(libre)}. Libérez de la place, décochez « Ne rien effacer » pour déplacer "
                f"au lieu de copier, ou choisissez une photothèque sur un disque plus grand.")

        def un(m, cible):
            src = Path(m["origine"])
            if shutil.disk_usage(bib).free < MARGE_DISQUE // 2:
                raise RuntimeError("Le disque de la photothèque est presque plein : rangement arrêté. "
                                   "Rien n'a été perdu ; libérez de la place puis relancez.")
            suivi = {}

            def alerte(muet):
                self.etat["alerte"] = (f"« {m['nom']} » ne se copie plus depuis {duree(muet)}… S'il ne repart pas "
                                       f"d'ici {duree(max(1, SILENCE - muet))}, il sera laissé à sa place (rien n'est "
                                       f"perdu) et on passe au suivant.") if muet else None

            def copier():
                if not src.exists():
                    return None
                return transferer(src, cible, deplacer, m["sha1"], suivi)
            try:  # une copie qui n'avance plus (disque débranché, réseau coupé…) est abandonnée
                verifie = sous_garde(copier, suivi, alerte=alerte)
                if verifie is None:
                    return False
                bilan["verifies"] += verifie
                return True
            except Exception as e:
                raison = (f"le fichier ne se lisait plus depuis {duree(SILENCE)} (disque débranché, réseau coupé ou "
                          f"fichier resté dans le nuage ?) : l'original est conservé") if isinstance(e, Bloque) else _raison(e)
                bilan["echecs"].append({"nom": m["nom"], "origine": str(src), "raison": raison})
                noter(f"Rangement impossible : {m['nom']} ({m['source']}) : {raison}")
                return False

        # 2) les photos et vidéos
        self.phase("Rangement dans la photothèque", len(a_ranger))
        self.etat["poids_total"] = sum(m["taille"] or 0 for m in a_ranger) or 0
        for m in a_ranger:
            if self.arret.is_set():
                break
            self.etat["fait"] += 1
            self.etat["message"] = m["nom"]
            cible = _libre(self.dossier_cible(m) / Path(m["origine"]).name)
            if un(m, cible):
                cat.maj(m["id"], chemin=str(cible), statut="garde")
                bilan["ranges"] += 1
            self.etat["poids_fait"] += m["taille"] or 0

        # 3) Live Photos et RAW : à côté de leur photo
        compagnons = cat.q("""SELECT c.*, p.chemin chemin_photo FROM medias c JOIN medias p ON p.id=c.compagnon_de
                              WHERE c.statut='compagnon' AND c.chemin IS NULL AND p.chemin IS NOT NULL""")
        self.phase("Rangement des Live Photos et RAW", len(compagnons))
        for m in compagnons:
            if self.arret.is_set():
                break
            self.etat["fait"] += 1
            cible = _libre(Path(m["chemin_photo"]).parent / Path(m["origine"]).name)
            if un(m, cible):
                cat.maj(m["id"], chemin=str(cible))

        # 4) en mode « déplacer », les doublons sont mis de côté (jamais effacés)
        if deplacer and not self.arret.is_set():
            dbl = cat.q("SELECT * FROM medias WHERE statut='doublon' AND chemin IS NULL")
            self.phase("Mise de côté des doublons", len(dbl))
            for m in dbl:
                if self.arret.is_set():
                    break
                self.etat["fait"] += 1
                cible = _libre(bib / "Doublons" / Path(m["origine"]).name)
                if un(m, cible):
                    cat.maj(m["id"], chemin=str(cible))
        self.albums_personnes()
        self.ecrire_index()

    def albums_personnes(self):
        """Dossier « Personnes/<nom> » : liens vers les photos (aucune place disque en plus)."""
        cat = self.cat
        racine = cat.bibliotheque / "Personnes"
        for p in cat.q("SELECT id, nom FROM personnes WHERE nom IS NOT NULL AND nom != ''"):
            d = racine / nettoyer(p["nom"])
            for m in cat.q("""SELECT DISTINCT m.chemin FROM medias m JOIN visages v ON v.media_id=m.id
                              WHERE v.personne_id=? AND m.statut='garde' AND m.chemin IS NOT NULL""", (p["id"],)):
                src = Path(m["chemin"])
                cible = d / src.name
                if cible.exists() or not src.exists():
                    continue
                d.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(src, cible)  # lien physique : même fichier, pas de copie
                except OSError:
                    try:
                        shutil.copy2(src, cible)
                    except Exception:
                        pass

    def ecrire_index(self):
        """« Où sont mes fichiers.csv » : la liste complète, lisible dans Excel/Numbers."""
        cat = self.cat
        pers = defaultdict(list)
        for r in cat.q("""SELECT v.media_id, p.nom FROM visages v JOIN personnes p ON p.id=v.personne_id
                          WHERE p.nom IS NOT NULL AND p.nom != ''"""):
            pers[r["media_id"]].append(r["nom"])
        copies = defaultdict(list)
        for r in cat.q("SELECT meilleur_id, origine FROM medias WHERE statut='doublon'"):
            copies[r["meilleur_id"]].append(r["origine"])
        try:
            with open(cat.bibliotheque / "Où sont mes fichiers.csv", "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Fichier", "Type", "Date", "Lieu", "Personnes", "Rangé dans", "Trouvé à l'origine dans",
                            "Doublons retirés"])
                for m in cat.q("SELECT * FROM medias WHERE statut='garde' ORDER BY date"):
                    w.writerow([m["nom"], m["type"], (m["date"] or "").replace("T", " "), m["lieu"] or "",
                                ", ".join(sorted(set(pers[m["id"]]))), m["chemin"], m["origine"],
                                " | ".join(copies[m["id"]])])
        except PermissionError:
            pass  # fichier ouvert dans Excel : on le réécrira la prochaine fois


def _meme_cadrage(a, b):
    """Évite de confondre deux photos différentes : même proportions (à 3 % près)."""
    if not (a["largeur"] and a["hauteur"] and b["largeur"] and b["hauteur"]):
        return True
    ra, rb = a["largeur"] / a["hauteur"], b["largeur"] / b["hauteur"]
    return abs(ra - rb) / max(ra, rb) < 0.03 or abs(ra - 1 / rb) / max(ra, 1 / rb) < 0.03


def _meme_moment(a, b):
    """Pris au même moment (à 2 minutes près) — ou date inconnue pour l'un des deux."""
    if "fichier" in (a["date_src"], b["date_src"]) or not a["date"] or not b["date"]:
        return True
    return abs((datetime.fromisoformat(a["date"]) - datetime.fromisoformat(b["date"])).total_seconds()) <= 120


def _meme_video(ha, hb):
    """Empreintes de 3 images (3 × 16 caractères) : la même vidéo, même recompressée ou réduite."""
    d = [distance(ha[i:i + 16], hb[i:i + 16]) for i in (0, 16, 32)]
    return max(d) <= SEUIL_VIDEO_MAX and sum(d) <= 3 * SEUIL_VIDEO_MOY


def _prises_differentes(a, b):
    """Deux photos avec chacune leur date de prise de vue, différente : ce sont deux prises (rafale),
    pas une copie de la même photo."""
    return a["date_src"] == "exif" and b["date_src"] == "exif" and a["date"] != b["date"]


def _libre(p: Path):
    if not p.exists():
        return p
    k = 1
    while True:
        q = p.with_name(f"{p.stem}_{k}{p.suffix}")
        if not q.exists():
            return q
        k += 1


def _meme_disque(a: Path, b: Path):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def _go(octets):
    return f"{octets / 1e9:.1f} Go".replace(".", ",") if octets >= 1e8 else f"{max(1, round(octets / 1e6))} Mo"


def _raison(e):
    if isinstance(e, PermissionError):
        return "accès refusé"
    if isinstance(e, FileNotFoundError):
        return "fichier introuvable (disque débranché ?)"
    if isinstance(e, ErreurCopie):
        return str(e)
    return str(e) or e.__class__.__name__


class ErreurCopie(Exception):
    pass


def transferer(src: Path, cible: Path, deplacer: bool, sha_connu=None, suivi=None):
    """Copie (ou déplace) un fichier en vérifiant que la copie est identique avant d'effacer quoi que ce soit.
    Renvoie 1 si la copie a été vérifiée, 0 pour un simple renommage sur le même disque.
    suivi : dict mis à jour à chaque bloc (suivi["t"]) pour `gardien.sous_garde` ; si suivi["abandon"]
    devient vrai (copie bloquée trop longtemps), on s'arrête sans rien effacer ni remplacer."""
    suivi = suivi if suivi is not None else {}

    def avance():
        suivi["t"] = time.monotonic()
        if suivi.get("abandon"):
            raise ErreurCopie("copie abandonnée : elle n'avançait plus")
    cible.parent.mkdir(parents=True, exist_ok=True)
    if deplacer and _meme_disque(src, cible.parent):
        avance()
        os.rename(src, cible)  # même disque : le fichier ne bouge pas physiquement, aucun risque
        return 0
    tmp = cible.with_name(cible.name + ".copie-en-cours")
    try:
        h = hashlib.sha1()
        with open(src, "rb") as f, open(tmp, "wb") as g:
            ecrit = 0
            for bloc in iter(lambda: f.read(1 << 20), b""):
                h.update(bloc)
                g.write(bloc)
                ecrit += len(bloc)
                if ecrit >= 64 << 20:  # écrit sur le disque au fur et à mesure (pas d'énorme attente à la fin)
                    g.flush()
                    os.fsync(g.fileno())
                    ecrit = 0
                avance()
            g.flush()
            os.fsync(g.fileno())
        avance()
        shutil.copystat(src, tmp)
        sha_src = h.hexdigest()
        if sha_connu and sha_connu != sha_src:
            raise ErreurCopie("le fichier d'origine a changé pendant la copie")
        if os.path.getsize(tmp) != os.path.getsize(src) or analyse.sha1(tmp, suivi) != sha_src:
            raise ErreurCopie("copie abîmée (disque ou clé USB défaillant ?) : l'original est conservé")
        avance()
        os.replace(tmp, cible)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    if deplacer:
        avance()
        os.unlink(src)
    return 1
