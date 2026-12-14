"""Réglages communs : version, dossiers, extensions."""
import json
import os
import sys
from pathlib import Path

try:  # écrit par GitHub lors de la fabrication
    from _version import VERSION
except ImportError:
    VERSION = "dev"

# Dossier du programme (fonctionne aussi dans l'appli fabriquée par PyInstaller)
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
UI_DIR = BASE / "app" / "ui"

# Dossier des réglages de l'utilisateur
if sys.platform == "win32":
    DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "TriPhotos"
elif sys.platform == "darwin":
    DATA_DIR = Path.home() / "Library" / "Application Support" / "TriPhotos"
else:
    DATA_DIR = Path.home() / ".local" / "share" / "TriPhotos"
DATA_DIR.mkdir(parents=True, exist_ok=True)
REGLAGES = DATA_DIR / "reglages.json"

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".heif", ".bmp", ".gif",
             ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf"}
RAW_EXT = {".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".3gp", ".mts", ".m2ts", ".wmv", ".webm"}

MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet",
        "Août", "Septembre", "Octobre", "Novembre", "Décembre"]

# Dossiers jamais fouillés (système, programmes, corbeilles…)
DOSSIERS_IGNORES = {
    "windows", "program files", "program files (x86)", "programdata", "$recycle.bin",
    "system volume information", "appdata", "node_modules", ".git", ".trash", ".trashes",
    "@eadir", ".spotlight-v100", ".fseventsd", "library", "applications", "system",
    "private", "cache", "caches", ".cache", "thumbnails", ".thumbnails", "__pycache__",
    ".triphotos",
}


def lire_reglages():
    try:
        return json.loads(REGLAGES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def ecrire_reglages(d):
    r = lire_reglages()
    r.update(d)
    REGLAGES.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    return r
