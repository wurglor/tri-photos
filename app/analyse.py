"""Lecture des informations d'un fichier : date, GPS, appareil, taille,
empreinte visuelle (dhash) et image réduite pour les miniatures et les visages."""
import hashlib
import re
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageOps

from .config import PHOTO_EXT, RAW_EXT, VIDEO_EXT

try:  # photos iPhone (.heic)
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

Image.MAX_IMAGE_PIXELS = 300_000_000
EXIF_IFD, GPS_IFD = 34665, 34853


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


def analyser_photo(p: Path, info: dict):
    """Complète info et renvoie l'image réduite (RGB, 1280 px max) ou None."""
    if p.suffix.lower() in RAW_EXT:
        return None  # formats RAW : date du fichier uniquement
    with Image.open(p) as img:
        info["largeur"], info["hauteur"] = img.size
        try:
            exif = img.getexif()
        except Exception:
            exif = None
        if exif:
            sub = exif.get_ifd(EXIF_IFD)
            for tag in (36867, 36868):
                d = sub.get(tag) and _date_exif(sub[tag])
                if d:
                    info["date"], info["date_src"] = d, "exif"
                    break
            if "date" not in info and exif.get(306):
                d = _date_exif(exif[306])
                if d:
                    info["date"], info["date_src"] = d, "exif"
            gps = _gps(exif.get_ifd(GPS_IFD))
            if gps:
                info["lat"], info["lon"] = gps
            app = " ".join(str(exif.get(t, "")).strip("\x00 ") for t in (271, 272)).strip()
            if app:
                info["appareil"] = app[:60]
        # décodage JPEG directement en taille réduite (½, ¼ ou ⅛) : bien plus rapide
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
    """Une image du milieu de la vidéo (pour la miniature), via OpenCV."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(p))
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        if not info.get("duree") and n and fps:
            info["duree"] = round(n / fps, 1)
        info["largeur"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
        info["hauteur"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
        if n > 2:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * 0.3))
        ok, frame = cap.read()
        cap.release()
        if ok:
            img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            img.thumbnail((1280, 1280))
            return img
    except Exception:
        pass
    return None


# ----------------------------------------------------------------- général
def analyser(p: Path):
    """Renvoie (info, image réduite ou None). info contient au minimum type, taille, mtime, date."""
    st = p.stat()
    t = type_de(p)
    info = {"type": t, "taille": st.st_size, "mtime": st.st_mtime, "nom": p.name}
    img = None
    try:
        if t == "photo":
            img = analyser_photo(p, info)
        else:
            analyser_video(p, info)
            img = image_video(p, info)
    except Exception:
        img = None
    if "date" not in info:
        d = date_du_nom(p.name)
        if d:
            info["date"], info["date_src"] = d, "nom"
        else:
            info["date"] = datetime.fromtimestamp(min(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime)))
            info["date_src"] = "fichier"
    if img is not None:
        info["dhash"] = dhash(img) if t == "photo" else None
    info["date"] = info["date"].isoformat(timespec="seconds")
    return info, img


def sha1(p: Path):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()
