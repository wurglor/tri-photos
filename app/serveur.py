"""Petit serveur local (127.0.0.1) : l'interface HTML parle au moteur Python par /api/<fonction>."""
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .catalogue import Catalogue
from .config import MOIS, UI_DIR, VERSION, ecrire_reglages, lire_reglages
from .maj import MiseAJour
from . import corbeille
from .gardien import genre_disque
from .rassembler import Moteur

JETON = secrets.token_urlsafe(16)
SEUIL_FLOU = 15     # netteté sous laquelle une photo est vraiment floue (réglé prudemment)
SEUIL_SOMBRE = 20   # luminosité moyenne (0-255) sous laquelle une photo est quasi noire
A_NETTOYER = (f"(type='photo' AND (nettete < {SEUIL_FLOU} OR luminosite < {SEUIL_SOMBRE})) OR categorie='capture' "
              f"OR (type='video' AND duree < 2)")
# les Live Photos et RAW d'une photo à la corbeille suivent leur photo : on ne les montre pas à part
CORBEILLE_VISIBLE = "statut='corbeille' AND IFNULL(corbeille_statut,'') != 'compagnon'"


def sans_accents(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


def _existe_vite(chemin, delai=2):
    """os.path.exists, mais sans attendre plus de `delai` secondes (lecteur réseau débranché)."""
    r = []
    t = threading.Thread(target=lambda: r.append(os.path.exists(chemin)), daemon=True)
    t.start()
    t.join(delai)
    return bool(r and r[0])


def ouvrir_systeme(chemin, montrer=False):
    chemin = str(chemin)
    if sys.platform == "win32":
        if montrer:
            subprocess.Popen(["explorer", "/select,", chemin])
        else:
            os.startfile(chemin)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", chemin] if montrer else ["open", chemin])
    else:
        subprocess.Popen(["xdg-open", str(Path(chemin).parent) if montrer else chemin])


class Api:
    def __init__(self):
        self.fenetre = None   # fenêtre pywebview (pour les boîtes de dialogue)
        self.dernier_signe = time.time()
        self.cat = None
        self.moteur = None
        self.maj = MiseAJour()
        self._quitter = lambda: os._exit(0)  # remplacé par lancer.py (ferme la fenêtre proprement)
        r = lire_reglages()
        # l'appli vient-elle d'être mise à jour ? (affiché une fois à l'écran)
        avant = r.get("version_vue")
        self.vient_de_maj = avant if avant and avant != VERSION and VERSION != "dev" else None
        if avant != VERSION:
            ecrire_reglages({"version_vue": VERSION})
        b = r.get("bibliotheque")
        if b and Path(b).exists():
            self._ouvrir(b)

    def _ouvrir(self, chemin):
        self.cat = Catalogue(Path(chemin))
        self.moteur = Moteur(self.cat)

    # ------------------------------------------------------------ général
    def etat(self):
        self.dernier_signe = time.time()
        r = {"version": VERSION, "bibliotheque": str(self.cat.bibliotheque) if self.cat else None}
        if self.moteur:
            r["tache"] = dict(self.moteur.etat)
            r["tache"]["reste"] = self.moteur.estimer()  # temps restant estimé (secondes) ou None
            r["comptes"] = dict(self.moteur.comptes)
        r["maj"] = {k: self.maj.etat[k] for k in ("disponible", "nouvelle", "en_cours")}
        r["vient_de_maj"] = self.vient_de_maj
        return r

    # ------------------------------------------------------------ mises à jour
    def maj_etat(self):
        return dict(self.maj.etat)

    def maj_verifier(self):
        if self.maj.etat["en_cours"]:
            return dict(self.maj.etat)
        return dict(self.maj.verifier())

    def maj_installer(self):
        if self.moteur and self.moteur.etat.get("en_cours"):
            raise RuntimeError("Attendez la fin de l'analyse ou du rangement (ou arrêtez-le) avant de mettre à jour.")
        if not self.maj.installer(self._quitter):
            raise RuntimeError(self.maj.etat.get("raison") or "Mise à jour impossible pour l'instant.")
        return {"ok": True}

    def maj_vu(self):
        self.vient_de_maj = None
        return {"ok": True}

    def maj_page(self):
        """Ouvre la page de téléchargement dans le navigateur (quand la mise à jour automatique est impossible)."""
        import webbrowser
        url = self.maj.etat.get("page") or ""
        if url.startswith("https://github.com/wurglor/tri-photos/"):
            webbrowser.open(url)
        return {"ok": True}

    def choisir_dossier(self):
        if self.fenetre is not None:
            import webview
            r = self.fenetre.create_file_dialog(webview.FOLDER_DIALOG)
            return {"chemin": r[0] if r else None}
        return {"chemin": None, "manuel": True}

    def definir_bibliotheque(self, chemin):
        p = Path(chemin).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        ecrire_reglages({"bibliotheque": str(p)})
        self._ouvrir(p)
        return self.etat()

    def bibliotheque_proposee(self):
        return {"chemin": str(Path.home() / "Pictures" / "Photothèque")}

    def sources_suggerees(self):
        h = Path.home()
        s = []
        for nom, sous, genre in [("Images", "Pictures", "dossier"), ("Téléchargements et WhatsApp", "Downloads", "dossier"),
                                 ("Bureau", "Desktop", "dossier"), ("Documents", "Documents", "dossier"),
                                 ("Vidéos", "Videos" if sys.platform == "win32" else "Movies", "dossier")]:
            if (h / sous).exists():
                s.append({"nom": nom, "chemin": str(h / sous), "genre": genre})
        if sys.platform == "win32":
            import ctypes
            import string
            # GetLogicalDrives ne touche pas aux disques : un lecteur réseau débranché ne fait pas attendre
            try:
                presents = ctypes.windll.kernel32.GetLogicalDrives()
            except Exception:
                presents = (1 << 26) - 1
            for i, l in enumerate(string.ascii_uppercase):
                if i < 3 or not presents >> i & 1:
                    continue
                g = genre_disque(f"{l}:\\")
                if g in ("CD/DVD", None) or not _existe_vite(f"{l}:\\"):  # lecteur de carte vide, réseau coupé…
                    continue
                s.append({"nom": f"Disque réseau {l}:" if g == "réseau" else f"Disque {l}:", "chemin": f"{l}:\\",
                          "genre": "disque"})
        elif sys.platform == "darwin":
            for v in Path("/Volumes").glob("*"):
                if v.is_dir() and not v.is_symlink():
                    s.append({"nom": v.name, "chemin": str(v), "genre": "disque"})
        biblio = str(self.cat.bibliotheque) if self.cat else None
        return [x for x in s if x["chemin"] != biblio]

    def ajouter_source(self, chemin):
        p = Path(chemin)
        return {"nom": p.name or str(p), "chemin": str(p), "genre": "dossier"}

    # ------------------------------------------------------------ tâches
    def compter(self, sources):
        return {"ok": self.moteur.lancer("compter", self.moteur.compter, sources)}

    def analyser(self, sources, options):
        # « nuage » (télécharger les fichiers restés en ligne) vaut pour cette fois seulement
        ecrire_reglages({"sources": sources, "options": {k: v for k, v in options.items() if k != "nuage"}})
        return {"ok": self.moteur.lancer("analyser", self.moteur.analyser, sources, options)}

    def ranger(self, options):
        ecrire_reglages({"options": options})
        return {"ok": self.moteur.lancer("ranger", self.moteur.ranger, options)}

    def arreter(self):
        self.moteur.arret.set()
        return {"ok": True}

    def rapport(self):
        """Texte à copier et à envoyer pour comprendre un problème à distance."""
        from .rapport import rapport
        return {"texte": rapport(self)}

    def reglages(self):
        return lire_reglages()

    # ------------------------------------------------------------ résumés
    def resume(self):
        c = self.cat
        r = c.un("""SELECT COUNT(*) n, SUM(statut='doublon') d, SUM(statut IN ('nouveau','garde')) u,
                    SUM(CASE WHEN statut='doublon' THEN taille ELSE 0 END) octets,
                    SUM(statut IN ('nouveau','garde') AND type='photo') photos, SUM(statut IN ('nouveau','garde') AND type='video') videos,
                    SUM(statut='nouveau') a_ranger, SUM(statut='garde') ranges,
                    MIN(CASE WHEN statut IN ('nouveau','garde') THEN substr(date,1,4) END) a1, MAX(CASE WHEN statut IN ('nouveau','garde') THEN substr(date,1,4) END) a2 FROM medias""")
        r = {k: (v or 0) for k, v in r.items()}
        r["personnes"] = c.un("SELECT COUNT(*) n FROM personnes WHERE nb>=2")["n"]
        r["a_trier"] = c.un("SELECT COUNT(*) n FROM medias WHERE statut IN ('nouveau','garde') AND verifie IS NULL")["n"]
        r["corbeille"] = c.un(f"SELECT COUNT(*) n FROM medias WHERE {CORBEILLE_VISIBLE}")["n"]
        r["nettoyer"] = c.un(f"""SELECT COUNT(*) n FROM medias WHERE statut IN ('nouveau','garde') AND verifie IS NULL
                                 AND ({A_NETTOYER})""")["n"]
        r["lieux"] = c.un("SELECT COUNT(DISTINCT lieu) n FROM medias WHERE lieu IS NOT NULL AND statut IN ('nouveau','garde')")["n"]
        ex = c.un("""SELECT meilleur_id FROM medias WHERE statut='doublon' GROUP BY meilleur_id
                     ORDER BY COUNT(*) DESC LIMIT 1""")
        r["exemple"] = self._groupe(ex["meilleur_id"]) if ex else None
        return r

    def _carte(self, m):
        return {"id": m["id"], "type": m["type"], "nom": m["nom"], "date": m["date"], "lieu": m["lieu"],
                "duree": m["duree"], "mini": bool(m["miniature"]), "rafale": m.get("rafale"),
                "taille": m.get("taille"), "nettete": m.get("nettete"), "categorie": m.get("categorie")}

    def _cartes(self, rows):
        """Cartes + leurs compagnons (« live » : Live Photo, « raw » : fichier RAW) en une seule requête."""
        cartes = [self._carte(m) for m in rows]
        if cartes:
            ids = [c["id"] for c in cartes]
            comp = defaultdict(list)
            for r in self.cat.q(f"""SELECT compagnon_de, raison FROM medias WHERE statut='compagnon'
                                    AND compagnon_de IN ({','.join('?' * len(ids))})""", ids):
                comp[r["compagnon_de"]].append(r["raison"])
            for c in cartes:
                c["compagnons"] = comp.get(c["id"], [])
        return cartes

    def _groupe(self, mid):
        g = self.cat.un("SELECT * FROM medias WHERE id=?", (mid,))
        if not g:
            return None
        dbl = self.cat.q("SELECT * FROM medias WHERE meilleur_id=? AND statut='doublon'", (mid,))
        f = lambda m: {**self._carte(m), "source": m["source"], "origine": m["origine"],
                       "taille": m["taille"], "largeur": m["largeur"], "hauteur": m["hauteur"], "raison": m["raison"]}
        return {"garde": f(g), "doublons": [f(m) for m in dbl]}

    # ------------------------------------------------------------ recherche
    def photos(self, q="", personne=None, lieu=None, annee=None, mois=None, type=None, page=0, par_page=120):
        c = self.cat
        ou, args, puces = ["m.statut IN ('nouveau','garde')"], [], []
        mots = []
        if q:
            pers = {sans_accents(p["nom"]): p for p in c.q("SELECT id, nom FROM personnes WHERE nom IS NOT NULL")}
            villes = {sans_accents(v["ville"]): v["ville"] for v in c.q("SELECT DISTINCT ville FROM medias WHERE ville IS NOT NULL")}
            pays = {sans_accents(v["pays"]): v["pays"] for v in c.q("SELECT DISTINCT pays FROM medias WHERE pays IS NOT NULL")}
            mois_n = {sans_accents(m): i + 1 for i, m in enumerate(MOIS)}
            vides = {"a", "à", "en", "de", "du", "des", "le", "la", "les", "et", "avec", "au", "aux", "dans", "chez", "pendant"}
            jetons = q.replace(",", " ").split()
            i = 0
            while i < len(jetons):
                t = sans_accents(jetons[i])
                deux = sans_accents(" ".join(jetons[i:i + 2]))
                if deux in pers or deux in villes or deux in pays:  # noms en deux mots
                    t = deux
                    i += 1
                i += 1
                if t in vides:
                    continue
                if t in pers and not personne:
                    personne = pers[t]["id"]
                elif t in villes and not lieu:
                    lieu = villes[t]
                elif t in pays and not lieu:
                    lieu = pays[t]
                elif t.isdigit() and len(t) == 4:
                    annee = t
                elif t in mois_n:
                    mois = mois_n[t]
                elif t.rstrip("s") in ("video", "film"):
                    type = "video"
                elif t.rstrip("s") == "photo":
                    type = "photo"
                else:
                    mots.append(t)
        if personne:
            ou.append("m.id IN (SELECT media_id FROM visages WHERE personne_id=?)")
            args.append(personne)
            p = c.un("SELECT nom FROM personnes WHERE id=?", (personne,))
            puces.append({"cle": "personne", "texte": f"Personne : {(p or {}).get('nom') or 'Inconnue'}"})
        if lieu:
            ou.append("(m.ville=? OR m.pays=? OR m.lieu=?)")
            args += [lieu, lieu, lieu]
            puces.append({"cle": "lieu", "texte": f"Lieu : {lieu}"})
        if annee:
            ou.append("substr(m.date,1,4)=?")
            args.append(str(annee))
            puces.append({"cle": "annee", "texte": f"Année : {annee}"})
        if mois:
            ou.append("substr(m.date,6,2)=?")
            args.append(f"{int(mois):02d}")
            puces.append({"cle": "mois", "texte": f"Mois : {MOIS[int(mois) - 1]}"})
        if type:
            ou.append("m.type=?")
            args.append(type)
            puces.append({"cle": "type", "texte": "Vidéos" if type == "video" else "Photos"})
        for t in mots:
            ou.append("(lower(m.nom) LIKE ? OR lower(m.lieu) LIKE ? OR lower(m.origine) LIKE ? OR lower(m.appareil) LIKE ?)")
            args += [f"%{t}%"] * 4
            puces.append({"cle": "mot", "texte": f"« {t} »"})
        where = " AND ".join(ou)
        total = c.un(f"SELECT COUNT(*) n FROM medias m WHERE {where}", args)["n"]
        rows = c.q(f"SELECT * FROM medias m WHERE {where} ORDER BY m.date DESC LIMIT ? OFFSET ?",
                   args + [par_page, page * par_page])
        return {"total": total, "puces": puces, "items": self._cartes(rows),
                "filtres": {"personne": personne, "lieu": lieu, "annee": annee, "mois": mois, "type": type}}

    def chronologie(self):
        """Les mois de la photothèque, du plus récent au plus ancien, avec le nombre de photos et vidéos
        et les lieux principaux (pour la frise des dates de la Photothèque). mois = None : date inconnue."""
        c = self.cat
        lieux = defaultdict(list)
        for r in c.q("""SELECT substr(date,1,7) mois, lieu, COUNT(*) n FROM medias
                        WHERE statut IN ('nouveau','garde') AND lieu IS NOT NULL AND lieu != ''
                        GROUP BY 1, 2 ORDER BY 3 DESC"""):
            if len(lieux[r["mois"]]) < 3:
                lieux[r["mois"]].append(r["lieu"])
        return [{"mois": r["mois"], "n": r["n"], "lieux": lieux.get(r["mois"], [])}
                for r in c.q("""SELECT substr(date,1,7) mois, COUNT(*) n FROM medias
                                WHERE statut IN ('nouveau','garde') GROUP BY 1
                                ORDER BY mois IS NULL, mois DESC""")]

    def photos_mois(self, mois=None):
        """Toutes les photos et vidéos d'un mois (« 2024-08 »), des plus récentes aux plus anciennes."""
        if mois:
            rows = self.cat.q("""SELECT * FROM medias WHERE statut IN ('nouveau','garde') AND date >= ? AND date < ?
                                 ORDER BY date DESC""", (mois, mois + "~"))
        else:
            rows = self.cat.q("SELECT * FROM medias WHERE statut IN ('nouveau','garde') AND date IS NULL ORDER BY nom")
        return self._cartes(rows)

    def fiche(self, id):
        c = self.cat
        m = c.un("SELECT * FROM medias WHERE id=?", (id,))
        if not m:
            return None
        pers = c.q("""SELECT p.id, p.nom, MIN(v.id) visage FROM visages v JOIN personnes p ON p.id=v.personne_id
                      WHERE v.media_id=? GROUP BY p.id""", (id,))
        dbl = c.q("SELECT source, origine, raison FROM medias WHERE meilleur_id=? AND statut='doublon'", (id,))
        rel = None
        if m["chemin"]:
            try:
                rel = str(Path(m["chemin"]).relative_to(c.bibliotheque).parent)
            except ValueError:
                rel = str(Path(m["chemin"]).parent)
        comp = c.q("SELECT id, nom, type, raison, taille FROM medias WHERE compagnon_de=? AND statut='compagnon'", (id,))
        return {**m, "personnes": pers, "copies": dbl, "range_dans": rel, "rangee": bool(m["chemin"]),
                "compagnons": comp}

    def ouvrir(self, id, montrer=True):
        m = self.cat.un("SELECT chemin, origine FROM medias WHERE id=?", (id,))
        p = m and (m["chemin"] or m["origine"])
        if p and Path(p).exists():
            ouvrir_systeme(p, montrer)
            return {"ok": True}
        return {"ok": False}

    def ouvrir_bibliotheque(self):
        ouvrir_systeme(self.cat.bibliotheque)
        return {"ok": True}

    def mois_liste(self):
        return self.cat.q("""SELECT substr(date,1,7) mois, COUNT(*) n FROM medias WHERE statut IN ('nouveau','garde')
                             GROUP BY 1 ORDER BY 1 DESC""")

    # ------------------------------------------------------------ personnes
    def personnes(self):
        return self.cat.q("""SELECT p.id, p.nom, p.nb, p.couverture FROM personnes p WHERE p.nb >= 2
                             ORDER BY (p.nom IS NULL OR p.nom=''), p.nb DESC""")

    def nommer(self, id, nom):
        c = self.cat
        nom = (nom or "").strip()
        autre = c.un("SELECT id FROM personnes WHERE lower(nom)=lower(?) AND id!=? AND nom!=''", (nom, id)) if nom else None
        if autre:  # même nom -> on fusionne les deux personnes
            c.ex("UPDATE visages SET personne_id=? WHERE personne_id=?", (autre["id"], id))
            c.ex("DELETE FROM personnes WHERE id=?", (id,))
            c.ex("""UPDATE personnes SET nb=(SELECT COUNT(DISTINCT media_id) FROM visages WHERE personne_id=?)
                    WHERE id=?""", (autre["id"], autre["id"]))
        else:
            c.ex("UPDATE personnes SET nom=? WHERE id=?", (nom or None, id))
        threading.Thread(target=self.moteur.albums_personnes, daemon=True).start()
        return {"ok": True}

    def pas_une_personne(self, id):
        c = self.cat
        c.ex("DELETE FROM visages WHERE personne_id=?", (id,))
        c.ex("DELETE FROM personnes WHERE id=?", (id,))
        return {"ok": True}

    # ------------------------------------------------------------ lieux
    def lieux(self):
        return self.cat.q("""SELECT lieu, ville, pays, COUNT(*) n, AVG(lat) lat, AVG(lon) lon, MAX(id) id,
                             MIN(substr(date,1,7)) debut, MAX(substr(date,1,7)) fin
                             FROM medias WHERE lieu IS NOT NULL AND statut IN ('nouveau','garde')
                             GROUP BY lieu ORDER BY n DESC""")

    # ------------------------------------------------------------ doublons
    def doublons(self, page=0):
        c = self.cat
        ids = c.q("""SELECT meilleur_id FROM medias WHERE statut='doublon' GROUP BY meilleur_id
                     ORDER BY MAX(id) DESC LIMIT 40 OFFSET ?""", (page * 40,))
        groupes = [g for g in (self._groupe(r["meilleur_id"]) for r in ids) if g]
        rafales = []
        for r in c.q("SELECT rafale FROM medias WHERE rafale IS NOT NULL AND statut IN ('nouveau','garde') GROUP BY rafale HAVING COUNT(*)>1 LIMIT 30"):
            g = [self._carte(m) for m in c.q("SELECT * FROM medias WHERE rafale=? AND statut IN ('nouveau','garde') ORDER BY date", (r["rafale"],))]
            nette = max(g, key=lambda m: m["nettete"] or 0)
            for m in g:
                m["plus_nette"] = m is nette and bool(m["nettete"])
            rafales.append(g)
        tot = c.un("""SELECT COUNT(*) n, SUM(taille) o, SUM(chemin IS NOT NULL) mis_de_cote,
                      SUM(CASE WHEN chemin IS NOT NULL THEN taille ELSE 0 END) o_cote FROM medias WHERE statut='doublon'""")
        return {"groupes": groupes, "rafales": rafales, "total": tot["n"] or 0, "octets": tot["o"] or 0,
                "mis_de_cote": tot["mis_de_cote"] or 0, "octets_cote": tot["o_cote"] or 0}

    def garder_rafale(self, rafale, id):
        with self.cat.lot():
            return self._garder_rafale(rafale, id)

    def _garder_rafale(self, rafale, id):
        c = self.cat
        for m in c.q("SELECT * FROM medias WHERE rafale=? AND id!=? AND statut IN ('nouveau','garde')", (rafale, id)):
            chemin = m["chemin"]
            if chemin and Path(chemin).exists():
                cible = c.bibliotheque / "Doublons" / Path(chemin).name
                cible.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(chemin, cible)
                chemin = str(cible)
            c.maj(m["id"], statut="doublon", meilleur_id=id, raison="rafale", rafale=None, chemin=chemin)
        c.maj(id, rafale=None)
        return {"ok": True}

    def garder_plus_nettes(self):
        """Pour chaque rafale : garde la photo la plus nette, les autres vont avec les doublons."""
        with self.cat.lot():
            return self._garder_plus_nettes(self.cat)

    def _garder_plus_nettes(self, c):
        n = 0
        for r in c.q("SELECT rafale FROM medias WHERE rafale IS NOT NULL AND statut IN ('nouveau','garde') GROUP BY rafale HAVING COUNT(*)>1"):
            g = c.q("SELECT id, nettete FROM medias WHERE rafale=? AND statut IN ('nouveau','garde')", (r["rafale"],))
            self.garder_rafale(r["rafale"], max(g, key=lambda m: m["nettete"] or 0)["id"])
            n += 1
        return {"ok": True, "rafales": n}

    def vider_doublons(self):
        """Supprime définitivement le dossier « Doublons » de la photothèque."""
        c = self.cat
        d = c.bibliotheque / "Doublons"
        n = 0
        with c.lot():
            for m in c.q("SELECT id, chemin FROM medias WHERE statut='doublon' AND chemin IS NOT NULL"):
                p = Path(m["chemin"])
                if d in p.parents and p.exists():
                    p.unlink()
                    n += 1
                c.maj(m["id"], chemin=None)
        return {"ok": True, "supprimes": n}

    # ------------------------------------------------------------ tri manuel
    def a_trier(self, mois=None, type=None, revoir=False, limite=300, passes=None):
        """Les photos et vidéos à passer en revue (pas encore « gardées » à la main), les plus anciennes d'abord.
        passes : celles que l'on a « passées » (on hésite) ; elles reviennent en dernier."""
        ou, args = ["statut IN ('nouveau','garde')"], []
        if not revoir:
            ou.append("verifie IS NULL")
        if mois:
            ou.append("substr(date,1,7)=?")
            args.append(mois)
        if type:
            ou.append("type=?")
            args.append(type)
        where = " AND ".join(ou)
        total = self.cat.un(f"SELECT COUNT(*) n FROM medias WHERE {where}", args)["n"]
        ordre = "date"
        ids = ",".join(str(int(i)) for i in (passes or [])[:20000])
        if ids:
            ordre = f"id IN ({ids}), date"
        rows = self.cat.q(f"SELECT * FROM medias WHERE {where} ORDER BY {ordre} LIMIT ?", args + [limite])
        tous = self.cat.un("SELECT COUNT(*) n FROM medias WHERE statut IN ('nouveau','garde')")["n"]
        faits = self.cat.un("SELECT COUNT(*) n FROM medias WHERE statut IN ('nouveau','garde') AND verifie=1")["n"]
        return {"total": total, "tous": tous, "faits": faits,
                "items": [{**self._carte(m), "taille": m["taille"], "largeur": m["largeur"], "hauteur": m["hauteur"],
                           "personnes": [p["nom"] for p in self.cat.q(
                               """SELECT DISTINCT p.nom FROM visages v JOIN personnes p ON p.id=v.personne_id
                                  WHERE v.media_id=? AND p.nom IS NOT NULL AND p.nom != ''""", (m["id"],))]}
                          for m in rows]}

    def mois_a_trier(self):
        return self.cat.q("""SELECT substr(date,1,7) mois, COUNT(*) n, SUM(verifie IS NULL) reste FROM medias
                             WHERE statut IN ('nouveau','garde') GROUP BY 1 ORDER BY 1 DESC""")

    def garder(self, id):
        self.cat.maj(id, verifie=1)
        return {"ok": True}

    def supprimer(self, id):
        ok = corbeille.mettre_a_la_corbeille(self.cat, id)
        self._apres_changement()
        return {"ok": ok}

    def annuler(self, id):
        """Annule la dernière décision (garder ou supprimer) prise sur ce fichier."""
        m = self.cat.un("SELECT statut FROM medias WHERE id=?", (id,))
        if m and m["statut"] == "corbeille":
            corbeille.recuperer(self.cat, id)
            self._apres_changement()
        self.cat.maj(id, verifie=None)
        return {"ok": True}

    # ------------------------------------------------------------ nettoyage
    def a_nettoyer(self, cle=None, limite=200):
        """Les fichiers qu'on a sûrement envie de supprimer, par catégorie (déjà « gardés » à la main : exclus)."""
        sections = [
            ("floues", "Photos floues", "Ratées, bougées ou mises au point à côté.",
             f"type='photo' AND nettete < {SEUIL_FLOU} AND IFNULL(luminosite, 99) >= {SEUIL_SOMBRE}", "nettete"),
            ("sombres", "Photos trop sombres", "Prises dans la poche ou objectif caché.",
             f"type='photo' AND luminosite < {SEUIL_SOMBRE}", "luminosite"),
            ("captures", "Captures d'écran", "Souvent utiles un jour, puis oubliées.", "categorie='capture'", "date DESC"),
            ("whatsapp", "Reçues par WhatsApp", "Mèmes, stickers, images transférées… à vérifier.",
             "categorie='whatsapp'", "date DESC"),
            ("courtes", "Vidéos de moins de 2 secondes", "Souvent déclenchées par erreur.",
             "type='video' AND duree IS NOT NULL AND duree < 2", "duree"),
            ("lourds", "Les plus gros fichiers", "Ce qui prend le plus de place : de quoi libérer de l'espace vite.",
             "taille > 0", "taille DESC"),
        ]
        res = []
        for k, titre, texte, cond, ordre in sections:
            if cle and k != cle:
                continue
            base = f"statut IN ('nouveau','garde') AND verifie IS NULL AND {cond}"
            t = self.cat.un(f"SELECT COUNT(*) n, SUM(taille) o FROM medias WHERE {base}")
            lim = 60 if k == "lourds" else limite
            rows = self.cat.q(f"SELECT * FROM medias WHERE {base} ORDER BY {ordre} LIMIT ?", (lim,))
            n = min(t["n"] or 0, lim) if k == "lourds" else (t["n"] or 0)
            res.append({"cle": k, "titre": titre, "texte": texte, "n": n,
                        "octets": sum(m["taille"] or 0 for m in rows) if k == "lourds" else (t["o"] or 0),
                        "items": self._cartes(rows)})
        return res

    def corbeille_plusieurs(self, ids):
        with self.cat.lot():
            n = sum(bool(corbeille.mettre_a_la_corbeille(self.cat, i)) for i in ids)
        self._apres_changement()
        return {"ok": True, "n": n}

    def garder_plusieurs(self, ids):
        self.cat.exm("UPDATE medias SET verifie=1 WHERE id=?", [(i,) for i in ids])
        return {"ok": True, "n": len(ids)}

    # ------------------------------------------------------------ corbeille
    def corbeille(self):
        rows = self.cat.q(f"SELECT * FROM medias WHERE {CORBEILLE_VISIBLE} ORDER BY corbeille_date DESC")
        octets = self.cat.un("SELECT SUM(taille) o FROM medias WHERE statut='corbeille'")["o"] or 0
        return {"items": [{**c, "depuis": m["corbeille_date"], "venait": m["corbeille_de"]}
                          for c, m in zip(self._cartes(rows), rows)],
                "octets": octets,
                "photos": sum(m["type"] == "photo" for m in rows), "videos": sum(m["type"] == "video" for m in rows)}

    def recuperer(self, ids=None):
        if ids is None:
            ids = [m["id"] for m in self.cat.q(f"SELECT id FROM medias WHERE {CORBEILLE_VISIBLE}")]
        with self.cat.lot():
            n = sum(corbeille.recuperer(self.cat, i) for i in ids)
        self._apres_changement()
        return {"ok": True, "n": n}

    def supprimer_definitivement(self, ids=None):
        if ids is None:
            ids = [m["id"] for m in self.cat.q("SELECT id FROM medias WHERE statut='corbeille'")]
        with self.cat.lot():
            octets = sum(corbeille.supprimer_definitivement(self.cat, i) for i in ids)
        self._apres_changement()
        return {"ok": True, "n": len(ids), "octets": octets}

    def _apres_changement(self):
        """Met à jour les compteurs des personnes, leurs albums et la liste « Où sont mes fichiers »."""
        self.cat.ex("""UPDATE personnes SET nb = (SELECT COUNT(DISTINCT v.media_id) FROM visages v
                       JOIN medias m ON m.id = v.media_id WHERE v.personne_id = personnes.id
                       AND m.statut IN ('nouveau','garde'))""")

        def fond():
            self.moteur.albums_personnes()
            self.moteur.ecrire_index()
        threading.Thread(target=fond, daemon=True).start()

    def chemin_fichier(self, id):
        m = self.cat.un("SELECT chemin, origine FROM medias WHERE id=?", (id,))
        if not m:
            return None
        for c in (m["chemin"], m["origine"]):
            if c and Path(c).exists():
                return Path(c)
        return None


# ---------------------------------------------------------------- HTTP
_CONVERTIES = {}          # (chemin, date de modif.) -> JPEG : les dernières photos HEIC/TIFF… converties
_CONVERTIES_LOCK = threading.Lock()


def _convertie(p: Path) -> bytes:
    """Photo que la fenêtre ne sait pas afficher (HEIC, TIFF…) convertie en JPEG de 2048 px au plus.
    Réduite avant d'être tournée et convertie (bien plus rapide) ; les 40 dernières restent en mémoire
    (retour en arrière, « Annuler » : affichage immédiat)."""
    import io
    from PIL import Image, ImageOps
    from . import analyse  # noqa: F401 (active la lecture HEIC)
    cle = (str(p), p.stat().st_mtime)
    with _CONVERTIES_LOCK:
        if cle in _CONVERTIES:
            return _CONVERTIES[cle]
    with Image.open(p) as img:
        img.draft("RGB", (2048, 2048))
        img.thumbnail((2048, 2048), Image.BILINEAR, reducing_gap=2.0)
        img = ImageOps.exif_transpose(img).convert("RGB")
        tampon = io.BytesIO()
        img.save(tampon, "JPEG", quality=85)
    with _CONVERTIES_LOCK:
        _CONVERTIES[cle] = tampon.getvalue()
        while len(_CONVERTIES) > 40:
            _CONVERTIES.pop(next(iter(_CONVERTIES)))
    return tampon.getvalue()


def creer_serveur(api: Api):
    class Gestion(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _jeton_ok(self, qs):
            return qs.get("t", [None])[0] == JETON or self.headers.get("X-Jeton") == JETON

        def _envoyer(self, code, corps, type_="application/json; charset=utf-8", cache=False):
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def _fichier(self, p: Path, cache=False):
            if not p.exists() or not p.is_file():
                return self._envoyer(404, b"")
            t = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            if p.suffix in (".js", ".css", ".html"):
                t += "; charset=utf-8"
            self._envoyer(200, p.read_bytes(), t, cache)

        def do_GET(self):
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            chemin = u.path
            if chemin in ("/", "/index.html"):
                html = (UI_DIR / "index.html").read_text(encoding="utf-8").replace("__JETON__", JETON)
                return self._envoyer(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if chemin.startswith("/ui/"):
                p = (UI_DIR / chemin[4:]).resolve()
                if UI_DIR.resolve() in p.parents:
                    return self._fichier(p)
                return self._envoyer(404, b"")
            if not self._jeton_ok(qs) or not api.cat:
                return self._envoyer(403, b"")
            if chemin.startswith("/mini/"):
                return self._fichier(api.cat.miniature(int(chemin[6:])), cache=True)
            if chemin.startswith("/visage/"):
                return self._fichier(api.cat.visage_img(int(chemin[8:])), cache=True)
            if chemin.startswith("/image/"):
                return self._image(api.chemin_fichier(int(chemin[7:])))
            if chemin.startswith("/video/"):
                return self._video(api.chemin_fichier(int(chemin[7:])))
            self._envoyer(404, b"")

        def _image(self, p):
            """La photo en grand. Les formats que la fenêtre ne sait pas afficher (HEIC, TIFF…) sont convertis."""
            if not p:
                return self._envoyer(404, b"")
            if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
                return self._fichier(p)
            try:
                return self._envoyer(200, _convertie(p), "image/jpeg")
            except Exception:
                return self._envoyer(415, b"")

        def _video(self, p):
            """Lecture de la vidéo dans la fenêtre, avec avance rapide (requêtes « Range »)."""
            if not p:
                return self._envoyer(404, b"")
            taille = p.stat().st_size
            debut, fin = 0, taille - 1
            plage = self.headers.get("Range")
            if plage and plage.startswith("bytes="):
                a, _, b = plage[6:].split(",")[0].partition("-")
                if a:
                    debut = int(a)
                    fin = int(b) if b else fin
                elif b:
                    debut = max(0, taille - int(b))
                fin = min(fin, taille - 1)
            self.send_response(206 if plage else 200)
            type_ = mimetypes.guess_type(p.name)[0] or "video/mp4"
            if p.suffix.lower() in (".mov", ".m4v", ".3gp"):
                type_ = "video/mp4"  # même format interne : lisible aussi par la fenêtre Windows
            self.send_header("Content-Type", type_)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(fin - debut + 1))
            if plage:
                self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
            self.end_headers()
            try:
                with open(p, "rb") as f:
                    f.seek(debut)
                    reste = fin - debut + 1
                    while reste > 0:
                        bloc = f.read(min(1 << 20, reste))
                        if not bloc:
                            break
                        self.wfile.write(bloc)
                        reste -= len(bloc)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            u = urlparse(self.path)
            if not u.path.startswith("/api/") or self.headers.get("X-Jeton") != JETON:
                return self._envoyer(403, b"")
            nom = u.path[5:]
            fn = getattr(api, nom, None)
            if nom.startswith("_") or not callable(fn):
                return self._envoyer(404, b"")
            n = int(self.headers.get("Content-Length") or 0)
            args = json.loads(self.rfile.read(n) or b"{}") if n else {}
            try:
                if api.cat is None and nom not in ("etat", "choisir_dossier", "definir_bibliotheque", "bibliotheque_proposee",
                                                   "rapport") \
                        and not nom.startswith("maj_"):
                    raise RuntimeError("Choisissez d'abord le dossier de la photothèque.")
                res = fn(**args)
                corps = json.dumps({"ok": True, "r": res}, ensure_ascii=False, default=str)
            except Exception as e:
                import traceback
                traceback.print_exc()
                corps = json.dumps({"ok": False, "erreur": str(e)}, ensure_ascii=False)
            self._envoyer(200, corps.encode("utf-8"))

    return ThreadingHTTPServer(("127.0.0.1", 0), Gestion)
