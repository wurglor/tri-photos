"""Lecture des informations d'un fichier : date, GPS, appareil, taille,
empreinte visuelle (dhash), qualité (netteté, luminosité), catégorie (capture d'écran, WhatsApp)
et image réduite pour les miniatures et les visages."""
import hashlib
import io
import mmap
import re
import struct
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .config import PHOTO_EXT, RAW_EXT, VIDEO_EXT

try:  # photos iPhone (.heic)
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

Image.MAX_IMAGE_PIXELS = 300_000_000
EXIF_IFD, GPS_IFD = 34665, 34853
ANALYSE_V = 3  # à augmenter quand l'analyse s'enrichit : les fichiers déjà vus sont relus une fois


def type_de(p: Path):
    e = p.suffix.lower()
    return "photo" if e in PHOTO_EXT else "video" if e in VIDEO_EXT else None


# --------------------------------------------------------------------- dates
def _date_exif(s):
    s = str(s).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            d = datetime.strptime(s[:19], fmt)
            return d if 1980 < d.year <= datetime.now().year + 1 else None
        except ValueError:
            pass
    return None


# IMG_20240713_184210.jpg, VID-20240713-WA0003.mp4, Screenshot_2024-07-13-18-42-10, PXL_20240713_164210123…
_RE_NOM = re.compile(r"(?<!\d)(20\d{2}|19[89]\d)[-_.]?([01]\d)[-_.]?([0-3]\d)(?:[-_. T]?([0-2]\d)[-_.:]?([0-5]\d)[-_.:]?([0-5]\d))?(?!\d)")


def date_du_nom(nom):
    m = _RE_NOM.search(nom)
    if not m:
        return None
    try:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        h, mi, s = (int(m[4]), int(m[5]), int(m[6])) if m[4] else (12, 0, 0)
        dt = datetime(y, mo, d, h, mi, s)
        return dt if dt <= datetime.now() + timedelta(days=1) else None
    except ValueError:
        return None


# ----------------------------------------------------------------- photos
def _ratio(v):
    try:
        return float(v)
    except TypeError:
        return v[0] / v[1] if v[1] else 0.0


def _gps(g):
    try:
        if 2 not in g or 4 not in g:
            return None
        lat = sum(_ratio(x) / f for x, f in zip(g[2], (1, 60, 3600)))
        lon = sum(_ratio(x) / f for x, f in zip(g[4], (1, 60, 3600)))
        if g.get(1, "N") in ("S", b"S"):
            lat = -lat
        if g.get(3, "E") in ("W", b"W"):
            lon = -lon
        if abs(lat) < 1e-6 and abs(lon) < 1e-6 or abs(lat) > 90 or abs(lon) > 180:
            return None
        return lat, lon
    except Exception:
        return None


def dhash(img, taille=8):
    """Empreinte visuelle 64 bits : identique pour une photo redimensionnée ou recompressée."""
    g = img.convert("L").resize((taille + 1, taille), Image.LANCZOS)
    px = list(g.getdata())
    bits = 0
    for y in range(taille):
        for x in range(taille):
            bits = (bits << 1) | (px[y * (taille + 1) + x] > px[y * (taille + 1) + x + 1])
    return f"{bits:016x}"


TAILLE_TRAVAIL = 1280  # côté max de l'image utilisée pour miniature, doublons et visages


def _lire_exif(exif, info):
    """Date de prise de vue, GPS et appareil depuis un bloc EXIF (Pillow)."""
    if not exif:
        return
    try:
        sub = exif.get_ifd(EXIF_IFD)
    except Exception:
        sub = {}
    if "date" not in info or info.get("date_src") != "exif":
        for d in (sub.get(36867), sub.get(36868), exif.get(36867), exif.get(306)):
            d = d and _date_exif(d)
            if d:
                info["date"], info["date_src"] = d, "exif"
                break
    if "lat" not in info:
        try:
            gps = _gps(exif.get_ifd(GPS_IFD))
        except Exception:
            gps = None
        if gps:
            info["lat"], info["lon"] = gps
    if "appareil" not in info:
        app = " ".join(str(exif.get(t, "")).strip("\x00 ") for t in (271, 272)).strip()
        if app:
            info["appareil"] = app[:60]


def _reduire(img, exif=None):
    """Image de travail RGB (1280 px max), décodée directement en taille réduite quand c'est un JPEG."""
    w, h = img.size
    k = TAILLE_TRAVAIL / max(w, h, 1)
    if k < 1:
        img.draft("RGB", (max(1, int(w * k)), max(1, int(h * k))))
    img.thumbnail((TAILLE_TRAVAIL, TAILLE_TRAVAIL), Image.BILINEAR, reducing_gap=2.0)
    img.load()  # avant la fermeture du fichier (les petites images ne sont pas réduites)
    if exif and exif.get(274, 1) not in (1, None):
        img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


def analyser_photo(p: Path, info: dict):
    """Complète info et renvoie l'image réduite (RGB, 1280 px max) ou None."""
    if p.suffix.lower() in RAW_EXT:
        return analyser_raw(p, info)
    with Image.open(p) as img:
        info["largeur"], info["hauteur"] = img.size
        try:
            exif = img.getexif()
        except Exception:
            exif = None
        _lire_exif(exif, info)
        return _reduire(img, exif)


class _Morceau(io.RawIOBase):
    """Le fichier vu à partir d'une position : pour ouvrir un JPEG caché dans un RAW sans le copier."""
    def __init__(self, f, debut):
        self.f, self.debut = f, debut
        f.seek(debut)

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, pos, d=0):
        self.f.seek(self.debut + pos if d == 0 else pos, d)
        return self.f.tell() - self.debut

    def tell(self):
        return self.f.tell() - self.debut

    def readinto(self, b):
        data = self.f.read(len(b))
        b[:len(data)] = data
        return len(data)


def analyser_raw(p: Path, info: dict):
    """Fichiers RAW (appareils photo) : on lit l'EXIF et le plus grand aperçu JPEG caché dans le fichier."""
    try:  # la plupart des RAW (CR2, NEF, ARW, DNG, PEF…) ont une structure TIFF lisible par Pillow
        with Image.open(p) as im:
            _lire_exif(im.getexif(), info)
    except Exception:
        pass
    meilleur, aire = None, 0
    with open(p, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        if "date" not in info:  # Canon CR3 : EXIF rangé dans des boîtes CMT1/CMT2/CMT4
            for boite in (b"CMT1", b"CMT2", b"CMT4"):
                i = mm.find(boite, 0, 4 << 20)
                if i > 0:
                    try:
                        ex = Image.Exif()
                        ex.load(mm[i + 4:i + 4 + 65536])
                        if boite == b"CMT4":
                            ex = {GPS_IFD: dict(ex)}
                            g = _gps(ex[GPS_IFD])
                            if g and "lat" not in info:
                                info["lat"], info["lon"] = g
                        else:
                            if 36867 in ex and "date" not in info:
                                d = _date_exif(ex[36867])
                                if d:
                                    info["date"], info["date_src"] = d, "exif"
                            _lire_exif(ex, info)
                    except Exception:
                        pass
        pos, essais = 0, 0
        while essais < 40:
            pos = mm.find(b"\xff\xd8\xff", pos)
            if pos < 0:
                break
            essais += 1
            try:
                im = Image.open(_Morceau(f, pos))
                if im.format == "JPEG" and im.size[0] * im.size[1] > aire:
                    meilleur, aire = pos, im.size[0] * im.size[1]
            except Exception:
                pass
            pos += 3
        if meilleur is None:
            return None
        im = Image.open(_Morceau(f, meilleur))
        try:
            ex = im.getexif()
        except Exception:
            ex = None
        _lire_exif(ex, info)  # Fuji RAF : l'EXIF est dans l'aperçu
        info["largeur"], info["hauteur"] = im.size
        return _reduire(im, ex)


def qualite(img):
    """Netteté (variance du laplacien, zone la plus nette de l'image) et luminosité moyenne (0-255)."""
    g = img.convert("L")
    g.thumbnail((640, 640), Image.BILINEAR)
    a = np.asarray(g, dtype=np.float32)
    if a.shape[0] < 16 or a.shape[1] < 16:
        return None, float(a.mean())
    lap = (4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:])
    h, w = lap.shape
    tuiles = [lap[i * h // 4:(i + 1) * h // 4, j * w // 4:(j + 1) * w // 4].var() for i in range(4) for j in range(4)]
    tuiles.sort()
    return round(float(tuiles[-2]), 1), round(float(a.mean()), 1)


_RE_CAPTURE = re.compile(r"(screenshot|screen shot|capture d.{0,3}[ée]cran|bildschirmfoto|captura de pantalla|"
                         r"schermata|^scr_|^screen_)", re.I)
_RE_WHATSAPP = re.compile(r"(^(IMG|VID|AUD|STK|PTT)-\d{8}-WA\d+|^WhatsApp (Image|Video|Vidéo))", re.I)


def categorie(p: Path):
    """« capture » (capture d'écran), « whatsapp » (reçu par WhatsApp) ou None."""
    dossiers = " / ".join(x.lower() for x in p.parts[-4:-1])
    if _RE_CAPTURE.search(p.name) or "screenshots" in dossiers or "captures d" in dossiers:
        return "capture"
    if _RE_WHATSAPP.search(p.name) or "whatsapp" in dossiers:
        return "whatsapp"
    return None


# ----------------------------------------------------------------- vidéos
def _atomes(f, debut, fin):
    pos = debut
    while pos + 8 <= fin:
        f.seek(pos)
        tete = f.read(8)
        if len(tete) < 8:
            return
        taille, nom = struct.unpack(">I4s", tete)
        entete = 8
        if taille == 1:
            taille = struct.unpack(">Q", f.read(8))[0]
            entete = 16
        elif taille == 0:
            taille = fin - pos
        if taille < entete:
            return
        yield nom, pos + entete, pos + taille
        pos += taille


_RE_ISO6709 = re.compile(rb"([+-]\d{1,2}\.\d{3,})([+-]\d{1,3}\.\d{3,})")
_RE_DATE_APPLE = re.compile(rb"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})")


def analyser_video(p: Path, info: dict):
    """Date et GPS des vidéos MP4/MOV (iPhone, Android), sans programme externe."""
    if p.suffix.lower() not in (".mp4", ".mov", ".m4v", ".3gp"):
        return
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            fin = f.tell()
            for nom, d, e in _atomes(f, 0, fin):
                if nom != b"moov" or e - d > 64 * 1024 * 1024:
                    continue
                f.seek(d)
                moov = f.read(e - d)
                i = moov.find(b"mvhd")
                if i >= 0:
                    v = moov[i + 4]
                    if v == 1:
                        sec, = struct.unpack(">Q", moov[i + 8:i + 16])
                        echelle, duree = struct.unpack(">IQ", moov[i + 24:i + 36])
                    else:
                        sec, = struct.unpack(">I", moov[i + 8:i + 12])
                        echelle, duree = struct.unpack(">II", moov[i + 16:i + 24])
                    if echelle:
                        info["duree"] = round(duree / echelle, 1)
                    if sec > 0:
                        dt = datetime(1904, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=sec)
                        if 1980 < dt.year <= datetime.now().year + 1:
                            info["date"] = dt.astimezone().replace(tzinfo=None)
                            info["date_src"] = "video"
                m = _RE_DATE_APPLE.search(moov) if b"creationdate" in moov else None
                if m:
                    d2 = _date_exif(m[1].decode())
                    if d2:
                        info["date"], info["date_src"] = d2, "video"
                for cle in (b"\xa9xyz", b"ISO6709"):
                    j = moov.find(cle)
                    if j >= 0:
                        g = _RE_ISO6709.search(moov, j, j + 200)
                        if g:
                            lat, lon = float(g[1]), float(g[2])
                            if abs(lat) > 1e-4 or abs(lon) > 1e-4:
                                info["lat"], info["lon"] = lat, lon
                            break
                break
    except Exception:
        pass


def image_video(p: Path, info: dict):
    """Trois images de la vidéo (à 20, 50 et 80 %) : la miniature et une empreinte qui reconnaît
    la même vidéo même recompressée (WhatsApp, réduite…). Via OpenCV."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(p))
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        if not info.get("duree") and n and fps:
            info["duree"] = round(n / fps, 1)
        info["largeur"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
        info["hauteur"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
        images = []
        for x in (0.2, 0.5, 0.8) if n > 10 else (0,):
            if n > 10:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * x))
            ok, frame = cap.read()
            if ok:
                im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                im.thumbnail((TAILLE_TRAVAIL, TAILLE_TRAVAIL))
                images.append(im)
        cap.release()
        if len(images) == 3:
            info["vhash"] = "".join(dhash(im) for im in images)
        if images:
            return images[len(images) // 2]
    except Exception:
        pass
    return None


# ----------------------------------------------------------------- général
def analyser(p: Path, export=None):
    """Renvoie (info, image réduite ou None). info contient au minimum type, taille, mtime, date.
    export : date/lieu trouvés dans un export Google Photos / Facebook (utilisés si le fichier n'en a pas)."""
    st = p.stat()
    t = type_de(p)
    info = {"type": t, "taille": st.st_size, "mtime": st.st_mtime, "nom": p.name,
            "categorie": categorie(p), "analyse_v": ANALYSE_V}
    img = None
    try:
        if t == "photo":
            img = analyser_photo(p, info)
        else:
            analyser_video(p, info)
            img = image_video(p, info)
    except Exception:
        img = None
    if export:
        if export.get("date") and info.get("date_src") not in ("exif", "video"):
            info["date"], info["date_src"] = export["date"], "export"
        if export.get("lat") is not None and info.get("lat") is None:
            info["lat"], info["lon"] = export["lat"], export["lon"]
    if "date" not in info:
        d = date_du_nom(p.name)
        if d:
            info["date"], info["date_src"] = d, "nom"
        else:
            info["date"] = datetime.fromtimestamp(min(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime)))
            info["date_src"] = "fichier"
    if img is not None and t == "photo":
        info["dhash"] = dhash(img)
        try:
            info["nettete"], info["luminosite"] = qualite(img)
        except Exception:
            pass
    info["date"] = info["date"].isoformat(timespec="seconds")
    return info, img


def sha1(p: Path, suivi=None):
    """Empreinte exacte du fichier. suivi["t"] est mis à jour à chaque bloc lu (pour `gardien.sous_garde`)."""
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
            if suivi is not None:
                suivi["t"] = time.monotonic()
                if suivi.get("abandon"):
                    raise OSError("lecture abandonnée")
    return h.hexdigest()
