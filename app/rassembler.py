"""Le moteur : fouiller les emplacements, analyser, repérer les doublons,
puis ranger tout dans la photothèque."""
import csv
import hashlib
import io
import os
import shutil
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import analyse
from .config import DOSSIERS_IGNORES, MOIS, RAW_EXT
from .exports import Exports
from .lieux import Geocodeur

SEUIL_REDUITE = 4    # distance dhash max pour « même photo, autre taille »
SEUIL_RAFALE = 12    # distance dhash max pour « photos presque identiques »
SEUIL_VIDEO_MOY, SEUIL_VIDEO_MAX = 6, 10  # vidéos : distance moyenne / maximale des 3 images
TAILLE_MIN_PHOTO = 320  # en dessous : icônes, stickers… ignorés
MARGE_DISQUE = 500 * 1024 * 1024  # toujours laisser au moins 500 Mo libres
NB_TRAVAILLEURS = max(2, min(8, os.cpu_count() or 4))  # fichiers analysés en même temps


# ------------------------------------------------------------------ outils
def nettoyer(nom):
    for c in '<>:"/\\|?*':
        nom = nom.replace(c, "-")
    return nom.strip(" .") or "Sans nom"


def distance(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def lister(racine: Path, exclure: Path, stop, jsons=None):
    """Parcourt un emplacement et renvoie les photos/vidéos trouvées
    (et range les fichiers .json dans la liste « jsons » si elle est donnée : exports Google / Facebook)."""
    racine = Path(racine)
    for dossier, sous, fichiers in os.walk(racine, onerror=lambda e: None):
        if stop():
            return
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

    # -- tâches en arrière-plan ------------------------------------------------
    def lancer(self, nom, fn, *args):
        if self.etat["en_cours"]:
            return False
        self.arret.clear()
        self.etat.update(en_cours=True, tache=nom, phase="", fait=0, total=0, message="", erreur=None)

        def travail():
            try:
                fn(*args)
            except Exception as e:  # on remonte l'erreur à l'écran
                import traceback
                traceback.print_exc()
                self.etat["erreur"] = str(e)
            finally:
                self.etat["en_cours"] = False
                self.geo.sauver()
        threading.Thread(target=travail, daemon=True).start()
        return True

    def phase(self, nom, total=0):
        self.etat.update(phase=nom, fait=0, total=total, message="")

    def visages(self):
        if self._visages is None:
            from .visages import Visages
            self._visages = Visages()
        return self._visages

    # -- 1. compter rapidement ce que contient chaque emplacement ---------------
    def compter(self, sources):
        self.phase("Recherche des photos et vidéos", len(sources))
        for s in sources:
            if self.arret.is_set():
                break
            n = 0
            self.etat["message"] = s
            for _ in lister(Path(s), self.cat.bibliotheque, self.arret.is_set):
                n += 1
                if n % 200 == 0:
                    self.comptes[s] = n
            self.comptes[s] = n
            self.etat["fait"] += 1

    # -- 2. analyser : dates, lieux, visages, doublons (sans rien déplacer) -----
    def analyser(self, sources, options):
        cat = self.cat
        stop = self.arret.is_set
        noms = {s["chemin"]: s.get("nom") or s["chemin"] for s in sources}

        self.phase("Recherche des photos et vidéos")
        trouves, jsons = [], []
        for s in noms:
            for p in lister(Path(s), cat.bibliotheque, stop, jsons):
                trouves.append((p, noms[s]))
                if len(trouves) % 100 == 0:
                    self.etat["message"] = f"{len(trouves)} fichiers trouvés"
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

        self.phase("Lecture des dates, lieux et visages", len(trouves))
        avec_visages = options.get("visages", True)
        a_faire = []  # (fichier à lire, origine dans le catalogue, source)
        connus = cat.connus()
        for p, source in trouves:
            try:
                st = p.stat()
            except OSError:
                continue
            c = connus.get(str(p))
            if c and c[0] == st.st_size and abs(c[1] - st.st_mtime) < 2 and c[2] >= analyse.ANALYSE_V:
                self.etat["fait"] += 1  # déjà analysé lors d'un passage précédent
                continue
            a_faire.append((p, str(p), source))
        # fichiers déjà déplacés dans la photothèque par une ancienne version : on relit la copie rangée
        for m in cat.q("""SELECT origine, chemin, source FROM medias WHERE chemin IS NOT NULL
                          AND IFNULL(analyse_v,0) < ? AND statut IN ('nouveau','garde','compagnon')""", (analyse.ANALYSE_V,)):
            if m["origine"] not in connus or not Path(m["origine"]).exists():
                if Path(m["chemin"]).exists():
                    a_faire.append((Path(m["chemin"]), m["origine"], m["source"]))
        self.etat["total"] = self.etat["fait"] + len(a_faire)
        if avec_visages and a_faire:
            self.visages()  # télécharge les modèles une seule fois, avant le travail en parallèle

        # plusieurs fichiers analysés en même temps (un par cœur du processeur)
        local = threading.local()

        def travail(p, origine):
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
        with ThreadPoolExecutor(n) as pool:
            en_vol = {}
            suite = iter(a_faire)
            dernier_valide = time.time()
            while True:
                while len(en_vol) < n * 3 and not stop():  # quelques fichiers d'avance, pas tous (mémoire)
                    x = next(suite, None)
                    if x is None:
                        break
                    en_vol[pool.submit(travail, x[0], x[1])] = x
                if not en_vol:
                    break
                finis, _ = wait(en_vol, return_when=FIRST_COMPLETED)
                for f in finis:
                    p, origine, source = en_vol.pop(f)
                    self.etat["fait"] += 1
                    self.etat["message"] = p.name
                    try:
                        r = f.result()
                    except Exception:
                        continue
                    if r is None:
                        continue
                    info, mini, visages = r
                    info.update(origine=origine, source=source, statut="nouveau", chemin=None, meilleur_id=None, raison=None)
                    if info.get("lat") is not None:
                        info.update(self.geo.lieu(info["lat"], info["lon"]) or {})
                    cat.enregistrer_analyse(info, mini, visages)
                if time.time() - dernier_valide > 2:
                    cat.valider()
                    dernier_valide = time.time()
            cat.valider()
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
            regrouper(cat)
        cat.statistiques()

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
        for m in a_hacher:
            if stop():
                return
            self.etat["fait"] += 1
            self.etat["message"] = m["nom"]
            try:
                m["sha1"] = analyse.sha1(Path(m["chemin"] or m["origine"]))
                cat.maj(m["id"], sha1=m["sha1"])
            except Exception:
                pass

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
            if not src.exists():
                return False
            if shutil.disk_usage(bib).free < MARGE_DISQUE // 2:
                raise RuntimeError("Le disque de la photothèque est presque plein : rangement arrêté. "
                                   "Rien n'a été perdu ; libérez de la place puis relancez.")
            try:
                verifie = transferer(src, cible, deplacer, m["sha1"])
                bilan["verifies"] += verifie
                return True
            except Exception as e:
                bilan["echecs"].append({"nom": m["nom"], "origine": str(src), "raison": _raison(e)})
                print("rangement :", e, file=sys.stderr)
                return False

        # 2) les photos et vidéos
        self.phase("Rangement dans la photothèque", len(a_ranger))
        for m in a_ranger:
            if self.arret.is_set():
                break
            self.etat["fait"] += 1
            self.etat["message"] = m["nom"]
            cible = _libre(self.dossier_cible(m) / Path(m["origine"]).name)
            if un(m, cible):
                cat.maj(m["id"], chemin=str(cible), statut="garde")
                bilan["ranges"] += 1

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


def transferer(src: Path, cible: Path, deplacer: bool, sha_connu=None):
    """Copie (ou déplace) un fichier en vérifiant que la copie est identique avant d'effacer quoi que ce soit.
    Renvoie 1 si la copie a été vérifiée, 0 pour un simple renommage sur le même disque."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    if deplacer and _meme_disque(src, cible.parent):
        os.rename(src, cible)  # même disque : le fichier ne bouge pas physiquement, aucun risque
        return 0
    tmp = cible.with_name(cible.name + ".copie-en-cours")
    try:
        h = hashlib.sha1()
        with open(src, "rb") as f, open(tmp, "wb") as g:
            for bloc in iter(lambda: f.read(1 << 20), b""):
                h.update(bloc)
                g.write(bloc)
            g.flush()
            os.fsync(g.fileno())
        shutil.copystat(src, tmp)
        sha_src = h.hexdigest()
        if sha_connu and sha_connu != sha_src:
            raise ErreurCopie("le fichier d'origine a changé pendant la copie")
        if os.path.getsize(tmp) != os.path.getsize(src) or analyse.sha1(tmp) != sha_src:
            raise ErreurCopie("copie abîmée (disque ou clé USB défaillant ?) : l'original est conservé")
        os.replace(tmp, cible)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    if deplacer:
        os.unlink(src)
    return 1
