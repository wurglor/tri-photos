#!/usr/bin/env python3
"""
Tri Photos - range automatiquement vos photos et vidéos par date et par lieu.

Structure créée dans le dossier de destination :
    2024/
      2024-07 - Marseille, France/
          IMG_1234.jpg
      2024-08 - Sans lieu/
          ...

- La date vient des données EXIF (date de prise de vue), sinon de la date du fichier.
- Le lieu vient des coordonnées GPS de la photo, traduites en "Ville, Pays"
  via OpenStreetMap (internet requis ; résultats mis en cache).
- Les doublons exacts (même contenu) sont ignorés.

Utilisation :
    python tri_photos.py                      -> ouvre la fenêtre
    python tri_photos.py SOURCE DESTINATION   -> mode ligne de commande
        options : --deplacer  --simulation  --sans-lieu
"""

import argparse
import hashlib
import json
import os
import shutil
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    from PIL import Image, ExifTags
except ImportError:
    print("Pillow manquant. Installez-le avec :  pip install pillow")
    sys.exit(1)

# Console Windows : évite les plantages sur les accents et symboles
for _flux in (sys.stdout, sys.stderr):
    try:
        _flux.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Mac (Python de python.org) : certificats HTTPS parfois absents -> on utilise certifi
try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()

try:  # Support des photos iPhone (.heic) si disponible
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIC_OK = True
except ImportError:
    HEIC_OK = False

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".heif",
             ".dng", ".cr2", ".nef", ".arw", ".gif", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".3gp", ".mts", ".wmv"}

MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet",
        "Août", "Septembre", "Octobre", "Novembre", "Décembre"]

try:  # numéro de version écrit automatiquement par GitHub lors de la fabrication
    from _version import VERSION
except ImportError:
    VERSION = "dev"

CACHE_FILE = Path.home() / ".tri_photos_lieux.json"
GPS_TAG = 34853
EXIF_IFD = 34665


# ---------------------------------------------------------------- EXIF
def _ratio(v):
    try:
        return float(v)
    except TypeError:
        return v[0] / v[1] if v[1] else 0.0


def _dms_to_deg(dms, ref):
    d, m, s = (_ratio(x) for x in dms)
    deg = d + m / 60 + s / 3600
    return -deg if ref in ("S", "W") else deg


def lire_infos(path: Path):
    """Retourne (datetime, (lat, lon) ou None)."""
    date, gps = None, None
    if path.suffix.lower() in PHOTO_EXT:
        try:
            with Image.open(path) as img:
                exif = img.getexif()
                sub = exif.get_ifd(EXIF_IFD) if exif else {}
                for tag in (36867, 36868):  # DateTimeOriginal, DateTimeDigitized
                    if sub.get(tag):
                        date = _parse_date(sub[tag])
                        if date:
                            break
                if not date and exif.get(306):  # DateTime
                    date = _parse_date(exif[306])
                g = exif.get_ifd(GPS_TAG) if exif else {}
                if g and 2 in g and 4 in g:
                    lat = _dms_to_deg(g[2], g.get(1, "N"))
                    lon = _dms_to_deg(g[4], g.get(3, "E"))
                    if not (lat == 0 and lon == 0):
                        gps = (lat, lon)
        except Exception:
            pass
    if not date:
        st = path.stat()
        date = datetime.fromtimestamp(min(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime)))
    return date, gps


def _parse_date(s):
    s = str(s).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
        try:
            d = datetime.strptime(s[:19], fmt)
            return d if d.year > 1970 else None
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- Lieux
class Geocodeur:
    """Coordonnées -> 'Ville, Pays' via OpenStreetMap (Nominatim), avec cache."""

    def __init__(self):
        self.cache = {}
        self.dernier_appel = 0.0
        self.hors_ligne = False
        if CACHE_FILE.exists():
            try:
                self.cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except Exception:
                self.cache = {}

    def sauver(self):
        try:
            CACHE_FILE.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def lieu(self, lat, lon):
        cle = f"{lat:.2f},{lon:.2f}"  # ~1 km : les photos proches partagent la requête
        if cle in self.cache:
            return self.cache[cle]
        if self.hors_ligne:
            return None
        attente = 1.1 - (time.time() - self.dernier_appel)  # règle Nominatim : 1 req/s
        if attente > 0:
            time.sleep(attente)
        url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
            {"lat": lat, "lon": lon, "format": "json", "zoom": 10, "accept-language": "fr"})
        req = urllib.request.Request(url, headers={"User-Agent": "TriPhotos/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
                data = json.loads(r.read().decode("utf-8"))
        except Exception:
            self.hors_ligne = True  # pas d'internet : on continue sans lieux
            return None
        finally:
            self.dernier_appel = time.time()
        a = data.get("address", {})
        ville = (a.get("city") or a.get("town") or a.get("village") or a.get("municipality")
                 or a.get("county") or a.get("state"))
        pays = a.get("country")
        nom = ", ".join(x for x in (ville, pays) if x) or None
        self.cache[cle] = nom
        return nom


# ---------------------------------------------------------------- Tri
def nettoyer(nom):
    for c in '<>:"/\\|?*':
        nom = nom.replace(c, "-")
    return nom.strip(" .")


def a_garder(p: Path):
    """Ignore les fichiers système Mac/Windows et les vignettes internes des bibliothèques."""
    if p.name.startswith(("._", ".")) or p.name.lower() in ("thumbs.db", "desktop.ini"):
        return False
    parties = [x.lower() for x in p.parts]
    for i, x in enumerate(parties):
        if x.endswith(".photoslibrary"):
            # Bibliothèque Photos du Mac : seuls les originaux comptent
            return len(parties) > i + 1 and parties[i + 1] in ("originals", "masters")
    return not any(x in ("$recycle.bin", ".trash", ".trashes", "@eadir") for x in parties)


def hash_fichier(p: Path):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def trier(source, destination, deplacer=False, simulation=False, avec_lieux=True,
          log=print, progression=lambda i, n: None, stop=lambda: False):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    fichiers = [p for p in source.rglob("*")
                if p.is_file() and p.suffix.lower() in PHOTO_EXT | VIDEO_EXT
                and destination not in p.parents and a_garder(p)]
    n = len(fichiers)
    log(f"{n} photos/vidéos trouvées dans {source}")
    if not HEIC_OK and any(p.suffix.lower() in (".heic", ".heif") for p in fichiers):
        log("⚠ Photos HEIC détectées : installez 'pillow-heif' pour lire leur date et lieu.")

    geo = Geocodeur() if avec_lieux else None
    vus = {}  # hash -> chemin, pour les doublons
    stats = {"tries": 0, "doublons": 0, "erreurs": 0, "avec_lieu": 0}

    for i, p in enumerate(fichiers, 1):
        if stop():
            log("Arrêté par l'utilisateur.")
            break
        progression(i, n)
        try:
            date, gps = lire_infos(p)
            lieu = geo.lieu(*gps) if (geo and gps) else None
            dossier_mois = f"{date:%Y-%m} {MOIS[date.month - 1]}"
            dossier_mois += f" - {nettoyer(lieu)}" if lieu else ""
            cible_dir = destination / f"{date:%Y}" / dossier_mois

            h = hash_fichier(p)
            if h in vus:
                stats["doublons"] += 1
                log(f"  doublon ignoré : {p.name}  (= {vus[h].name})")
                continue
            vus[h] = p

            cible = cible_dir / p.name
            k = 1
            while cible.exists():
                if hash_fichier(cible) == h:  # déjà trié lors d'un passage précédent
                    break
                cible = cible_dir / f"{p.stem}_{k}{p.suffix}"
                k += 1
            if cible.exists():
                stats["doublons"] += 1
                continue

            log(f"  {p.name}  →  {cible.relative_to(destination)}")
            if not simulation:
                cible_dir.mkdir(parents=True, exist_ok=True)
                (shutil.move if deplacer else shutil.copy2)(str(p), str(cible))
            stats["tries"] += 1
            stats["avec_lieu"] += bool(lieu)
        except Exception as e:
            stats["erreurs"] += 1
            log(f"  ERREUR {p.name} : {e}")

    if geo:
        geo.sauver()
        if geo.hors_ligne:
            log("⚠ Pas d'accès internet : certains lieux n'ont pas pu être trouvés.")
    verbe = "seraient triés" if simulation else ("déplacés" if deplacer else "copiés")
    log(f"\nTerminé : {stats['tries']} fichiers {verbe}, dont {stats['avec_lieu']} avec un lieu, "
        f"{stats['doublons']} doublons ignorés, {stats['erreurs']} erreurs.")
    return stats


# ---------------------------------------------------------------- Fenêtre
def lancer_fenetre():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText

    root = tk.Tk()
    root.title(f"Tri Photos {VERSION} — par date et par lieu")
    root.geometry("760x560")
    pad = {"padx": 8, "pady": 4}

    src, dst = tk.StringVar(), tk.StringVar()
    mode = tk.StringVar(value="copier")
    lieux, simu = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
    arret = threading.Event()

    def choisir(var):
        d = filedialog.askdirectory()
        if d:
            var.set(d)

    cadre = ttk.Frame(root)
    cadre.pack(fill="x", **pad)
    for r, (txt, var) in enumerate((("Dossier des photos :", src), ("Ranger dans :", dst))):
        ttk.Label(cadre, text=txt).grid(row=r, column=0, sticky="w", **pad)
        ttk.Entry(cadre, textvariable=var, width=60).grid(row=r, column=1, sticky="we", **pad)
        ttk.Button(cadre, text="Parcourir…", command=lambda v=var: choisir(v)).grid(row=r, column=2, **pad)
    cadre.columnconfigure(1, weight=1)

    opts = ttk.Frame(root)
    opts.pack(fill="x", **pad)
    ttk.Radiobutton(opts, text="Copier (garde les originaux)", variable=mode, value="copier").pack(side="left", padx=8)
    ttk.Radiobutton(opts, text="Déplacer", variable=mode, value="deplacer").pack(side="left", padx=8)
    ttk.Checkbutton(opts, text="Trier par lieu (GPS)", variable=lieux).pack(side="left", padx=8)
    ttk.Checkbutton(opts, text="Simulation (ne rien modifier)", variable=simu).pack(side="left", padx=8)

    barre = ttk.Progressbar(root, mode="determinate")
    barre.pack(fill="x", **pad)
    journal = ScrolledText(root, height=20, font="TkFixedFont")
    journal.pack(fill="both", expand=True, **pad)

    boutons = ttk.Frame(root)
    boutons.pack(fill="x", **pad)
    b_go = ttk.Button(boutons, text="▶ Lancer le tri")
    b_stop = ttk.Button(boutons, text="■ Arrêter", state="disabled", command=arret.set)
    b_go.pack(side="right", padx=8)
    b_stop.pack(side="right")

    def log(msg):
        root.after(0, lambda: (journal.insert("end", msg + "\n"), journal.see("end")))

    def prog(i, n):
        root.after(0, lambda: barre.configure(maximum=max(n, 1), value=i))

    def fin():
        b_go.configure(state="normal")
        b_stop.configure(state="disabled")

    def go():
        if not src.get() or not dst.get():
            messagebox.showwarning("Tri Photos", "Choisissez le dossier des photos et le dossier de rangement.")
            return
        if mode.get() == "deplacer" and not simu.get() and not messagebox.askyesno(
                "Tri Photos", "Les fichiers vont être DÉPLACÉS. Continuer ?"):
            return
        journal.delete("1.0", "end")
        arret.clear()
        b_go.configure(state="disabled")
        b_stop.configure(state="normal")

        def travail():
            try:
                trier(src.get(), dst.get(), deplacer=mode.get() == "deplacer",
                      simulation=simu.get(), avec_lieux=lieux.get(),
                      log=log, progression=prog, stop=arret.is_set)
            except Exception as e:
                log(f"ERREUR : {e}")
            root.after(0, fin)

        threading.Thread(target=travail, daemon=True).start()

    b_go.configure(command=go)
    root.mainloop()


def main():
    if len(sys.argv) == 1:
        lancer_fenetre()
        return
    ap = argparse.ArgumentParser(description="Trie les photos par date et par lieu.")
    ap.add_argument("source")
    ap.add_argument("destination")
    ap.add_argument("--deplacer", action="store_true", help="déplacer au lieu de copier")
    ap.add_argument("--simulation", action="store_true", help="afficher sans rien modifier")
    ap.add_argument("--sans-lieu", action="store_true", help="ne pas chercher les lieux")
    a = ap.parse_args()
    trier(a.source, a.destination, a.deplacer, a.simulation, not a.sans_lieu)


if __name__ == "__main__":
    main()
