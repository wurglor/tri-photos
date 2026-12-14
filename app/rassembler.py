"""Le moteur : fouiller les emplacements, analyser, repérer les doublons,
puis ranger tout dans la photothèque."""
import csv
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
from .config import DOSSIERS_IGNORES, MOIS
from .lieux import Geocodeur

SEUIL_REDUITE = 4    # distance dhash max pour « même photo, autre taille »
SEUIL_RAFALE = 12    # distance dhash max pour « photos presque identiques »
TAILLE_MIN_PHOTO = 320  # en dessous : icônes, stickers… ignorés
NB_TRAVAILLEURS = max(2, min(8, os.cpu_count() or 4))  # fichiers analysés en même temps


# ------------------------------------------------------------------ outils
def nettoyer(nom):
    for c in '<>:"/\\|?*':
        nom = nom.replace(c, "-")
    return nom.strip(" .") or "Sans nom"


def distance(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def lister(racine: Path, exclure: Path, stop):
    """Parcourt un emplacement et renvoie les photos/vidéos trouvées."""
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


def meilleur(groupe):
    """La meilleure version : plus de pixels, puis date et GPS présents, puis fichier le plus lourd."""
    return max(groupe, key=lambda m: ((m["largeur"] or 0) * (m["hauteur"] or 0),
                                      m["date_src"] == "exif" or m["date_src"] == "video",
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
        trouves = []
        for s in noms:
            for p in lister(Path(s), cat.bibliotheque, stop):
                trouves.append((p, noms[s]))
                if len(trouves) % 100 == 0:
                    self.etat["message"] = f"{len(trouves)} fichiers trouvés"
        if stop():
            return

        self.phase("Lecture des dates, lieux et visages", len(trouves))
        avec_visages = options.get("visages", True)
        a_faire = []
        connus = cat.connus()
        for p, source in trouves:
            try:
                st = p.stat()
            except OSError:
                continue
            c = connus.get(str(p))
            if c and c[0] == st.st_size and abs(c[1] - st.st_mtime) < 2:
                self.etat["fait"] += 1  # déjà analysé lors d'un passage précédent
                continue
            a_faire.append((p, source))
        if avec_visages and a_faire:
            self.visages()  # télécharge les modèles une seule fois, avant le travail en parallèle

        # plusieurs fichiers analysés en même temps (un par cœur du processeur)
        local = threading.local()

        def travail(p):
            info, img = analyse.analyser(p)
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
                    en_vol[pool.submit(travail, x[0])] = x
                if not en_vol:
                    break
                finis, _ = wait(en_vol, return_when=FIRST_COMPLETED)
                for f in finis:
                    p, source = en_vol.pop(f)
                    self.etat["fait"] += 1
                    self.etat["message"] = p.name
                    try:
                        r = f.result()
                    except Exception:
                        continue
                    if r is None:
                        continue
                    info, mini, visages = r
                    info.update(origine=str(p), source=source, statut="nouveau", chemin=None, meilleur_id=None, raison=None)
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

        # lieux des fichiers gardés
        a_localiser = cat.q("SELECT id, lat, lon FROM medias WHERE statut IN ('nouveau','garde') AND lat IS NOT NULL AND lieu IS NULL")
        self.phase("Recherche des lieux (Internet)", len(a_localiser))
        for m in a_localiser:
            if stop():
                return
            self.etat["fait"] += 1
            r = self.geo.lieu(m["lat"], m["lon"])
            if r:
                cat.maj(m["id"], lieu=r["lieu"], ville=r["ville"], pays=r["pays"])
                self.etat["message"] = r["lieu"] or ""
        self.geo.sauver()

        if avec_visages:
            self.phase("Regroupement des visages")
            from .visages import regrouper
            regrouper(cat)

    def doublons(self, options, stop):
        """Marque les doublons exacts, les copies réduites et les rafales."""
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

        photos = [m for m in tous if m["type"] == "photo" and m["dhash"] and m["id"] not in doublon_de]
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
                lignes.append(("doublon", ref, raison, m["id"]))
            elif m["statut"] != "garde" or m["meilleur_id"]:
                lignes.append(("garde" if m["chemin"] else "nouveau", None, None, m["id"]))
        cat.exm("UPDATE medias SET statut=?, meilleur_id=?, raison=? WHERE id=?", lignes)
        cat.ex("DELETE FROM visages WHERE media_id IN (SELECT id FROM medias WHERE statut='doublon')")

    # -- 3. ranger dans la photothèque -------------------------------------------
    def dossier_cible(self, m):
        d = datetime.fromisoformat(m["date"])
        mois = f"{d.month:02d} {MOIS[d.month - 1]}"
        if m["lieu"]:
            mois += f" - {nettoyer(m['lieu'])}"
        return self.cat.bibliotheque / f"{d.year}" / mois

    def ranger(self, options):
        cat = self.cat
        deplacer = not options.get("copier", True)
        a_ranger = cat.q("SELECT * FROM medias WHERE statut='nouveau' ORDER BY date")
        self.phase("Rangement dans la photothèque", len(a_ranger))
        for m in a_ranger:
            if self.arret.is_set():
                break
            self.etat["fait"] += 1
            self.etat["message"] = m["nom"]
            src = Path(m["origine"])
            if not src.exists():
                continue
            dossier = self.dossier_cible(m)
            cible = _libre(dossier / src.name)
            try:
                dossier.mkdir(parents=True, exist_ok=True)
                (shutil.move if deplacer else shutil.copy2)(str(src), str(cible))
                cat.maj(m["id"], chemin=str(cible), statut="garde")
            except Exception as e:
                print("rangement :", e, file=sys.stderr)

        if deplacer:  # les doublons sont mis de côté, jamais effacés
            dbl = cat.q("SELECT * FROM medias WHERE statut='doublon' AND chemin IS NULL")
            self.phase("Mise de côté des doublons", len(dbl))
            for m in dbl:
                self.etat["fait"] += 1
                src = Path(m["origine"])
                if not src.exists():
                    continue
                cible = _libre(cat.bibliotheque / "Doublons" / src.name)
                try:
                    cible.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(cible))
                    cat.maj(m["id"], chemin=str(cible))
                except Exception:
                    pass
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
