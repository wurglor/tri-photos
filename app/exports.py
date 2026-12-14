"""Exports Google Photos (Takeout), Facebook et Instagram.

Dans ces exports, la date et le lieu de beaucoup de photos ne sont plus dans le fichier lui-même
mais dans des fichiers .json à côté (Google) ou dans des listes .json (Facebook / Instagram).
On les lit une fois au début de l'analyse ; analyse.analyser() s'en sert quand le fichier n'a rien.
"""
import json
import re
from datetime import datetime
from pathlib import Path

TAILLE_MAX = 30 * 1024 * 1024
_EXT = r"jpe?g|heic|heif|png|gif|webp|bmp|tiff?|dng|cr2|cr3|nef|arw|orf|rw2|raf|mp4|mov|m4v|3gp|avi|mkv|mts|webm"
_RE_MEDIA = re.compile(rf"^(.*?\.(?:{_EXT}))(?:\..*)?$", re.I)
_RE_NUM = re.compile(r"^(.*?)\((\d+)\)$")
_RE_MODIFIE = re.compile(r"-(edited|modifié|modifie|bearbeitet|editado|modificato)$", re.I)


def _date(ts):
    try:
        ts = int(ts)
        return datetime.fromtimestamp(ts) if ts > 315532800 else None  # après 1980
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _geo(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if abs(lat) < 1e-6 and abs(lon) < 1e-6 or abs(lat) > 90 or abs(lon) > 180:
        return None
    return lat, lon


class Exports:
    def __init__(self):
        self.google = {}    # (dossier, nom du fichier en minuscules) -> {date, lat, lon}
        self.reseaux = {}   # "dossier/nom" en minuscules (fin du chemin) -> {date, lat, lon}
        self.n_fichiers = 0

    def __len__(self):
        return len(self.google) + len(self.reseaux)

    # -- lecture des .json ---------------------------------------------------
    def ajouter(self, p: Path):
        try:
            if p.stat().st_size > TAILLE_MAX:
                return
            brut = p.read_bytes()
        except OSError:
            return
        if b"photoTakenTime" not in brut and b"creationTime" not in brut and b'"uri"' not in brut:
            return
        try:
            data = json.loads(brut.decode("utf-8", "replace"))
        except ValueError:
            return
        self.n_fichiers += 1
        if isinstance(data, dict) and ("photoTakenTime" in data or "creationTime" in data) and "title" in data:
            self._google(p, data)
        else:
            self._reseaux(data)

    def _google(self, p: Path, d):
        meta = {"date": _date((d.get("photoTakenTime") or {}).get("timestamp"))
                or _date((d.get("creationTime") or {}).get("timestamp"))}
        for cle in ("geoData", "geoDataExif"):
            g = d.get(cle) or {}
            g = _geo(g.get("latitude"), g.get("longitude"))
            if g:
                meta["lat"], meta["lon"] = g
                break
        if not meta["date"] and "lat" not in meta:
            return
        dossier = str(p.parent).lower()
        self.google[(dossier, str(d["title"]).lower())] = meta
        # nom du fichier .json : « IMG_1.jpg.supplemental-metadata(1).json » -> « IMG_1(1).jpg »
        base = p.name[:-5]
        n = None
        m = _RE_NUM.match(base)
        if m:
            base, n = m[1], m[2]
        m = _RE_MEDIA.match(base)
        if m:
            nom = m[1]
            if n:
                q = Path(nom)
                nom = f"{q.stem}({n}){q.suffix}"
            self.google.setdefault((dossier, nom.lower()), meta)

    def _reseaux(self, data):
        pile = [data]
        while pile:
            x = pile.pop()
            if isinstance(x, list):
                pile.extend(x)
            elif isinstance(x, dict):
                uri = x.get("uri")
                if isinstance(uri, str) and not uri.startswith("http") and ("creation_timestamp" in x or "media_metadata" in x):
                    meta = {"date": _date(x.get("creation_timestamp"))}
                    for ex in ((x.get("media_metadata") or {}).get("photo_metadata") or {}).get("exif_data") or []:
                        if isinstance(ex, dict):
                            meta["date"] = _date(ex.get("taken_timestamp")) or meta["date"]
                            g = _geo(ex.get("latitude"), ex.get("longitude"))
                            if g:
                                meta["lat"], meta["lon"] = g
                    parts = uri.replace("\\", "/").split("/")
                    if meta["date"] or "lat" in meta:
                        self.reseaux["/".join(parts[-2:]).lower()] = meta
                else:
                    pile.extend(v for v in x.values() if isinstance(v, (list, dict)))

    # -- recherche -----------------------------------------------------------
    def trouver(self, p: Path):
        if not self:
            return None
        if self.google:
            dossier = str(p.parent).lower()
            nom = p.name.lower()
            r = self.google.get((dossier, nom))
            if r is None:
                q = Path(nom)
                sans = _RE_MODIFIE.sub("", q.stem)
                if sans != q.stem:
                    r = self.google.get((dossier, sans + q.suffix))
            if r is None and len(nom) >= 40:  # Google raccourcit les noms très longs
                stem = Path(nom).stem
                r = next((v for (d, t), v in self.google.items() if d == dossier and t.startswith(stem)), None)
            if r:
                return r
        if self.reseaux:
            return self.reseaux.get(f"{p.parent.name}/{p.name}".lower())
        return None
