"""Mises à jour automatiques : l'appli regarde sur GitHub s'il existe une version plus récente,
la télécharge, vérifie qu'elle est intacte, remplace l'ancienne et redémarre.

Rien n'est perdu : la photothèque (et son catalogue .triphotos) et les réglages (config.DATA_DIR)
sont en dehors de l'appli ; seule l'appli elle-même est remplacée.

- Windows : un programme en cours d'exécution ne peut pas être écrasé, mais il peut être renommé :
  « Tri Photos.exe » devient « Tri Photos.ancien.exe », la nouvelle version prend sa place,
  et l'ancienne est effacée au démarrage suivant.
- Mac : le dossier « Tri Photos.app » est remplacé par le nouveau (décompressé avec ditto pour garder
  les liens et les droits), puis l'appli est relancée par un petit script qui attend la fermeture de l'ancienne.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import DATA_DIR, VERSION

DEPOT = "wurglor/tri-photos"
API = f"https://api.github.com/repos/{DEPOT}/releases/latest"
PAGE = f"https://github.com/{DEPOT}/releases/latest"
DOSSIER = DATA_DIR / "mise-a-jour"

try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()


def num(v):
    """« v2.10 » -> (2, 10) pour comparer les versions."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


def _rosetta():
    """Vrai si l'appli Intel tourne sur un Mac à puce Apple (traduction Rosetta)."""
    try:
        r = subprocess.run(["sysctl", "-n", "sysctl.proc_translated"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "1"
    except Exception:
        return False


def fichier_attendu():
    if sys.platform == "win32":
        return "Tri-Photos-Windows.exe"
    if sys.platform == "darwin":
        apple = platform.machine() == "arm64" or _rosetta()
        return "Tri-Photos-Mac-Apple-Silicon.zip" if apple else "Tri-Photos-Mac-Intel.zip"
    return None


def emplacement_appli():
    """Ce qu'il faut remplacer : l'.exe (Windows) ou le dossier .app (Mac). None si l'appli tourne depuis le code."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        for p in exe.parents:
            if p.suffix == ".app":
                return p
        return None
    return exe


def nettoyer_ancienne():
    """Au démarrage : efface l'ancienne version laissée par la dernière mise à jour
    (en arrière-plan : sous Windows, l'ancienne est peut-être encore en train de se fermer)."""
    shutil.rmtree(DOSSIER, ignore_errors=True)  # téléchargement déjà installé (ou abandonné)
    app = emplacement_appli()
    if app and sys.platform == "darwin":
        shutil.rmtree(app.with_name(f".{app.stem}-ancienne.app"), ignore_errors=True)
    if not app or sys.platform != "win32":
        return

    def fond():
        for _ in range(20):
            reste = False
            for vieux in app.parent.glob(app.stem + ".ancien*.exe"):
                try:
                    vieux.unlink()
                except OSError:
                    reste = True  # encore ouverte : on réessaie dans 3 s
            if not reste:
                return
            time.sleep(3)
    threading.Thread(target=fond, daemon=True).start()


def _env_relance():
    """Environnement propre pour lancer la nouvelle version comme un programme indépendant
    (sinon PyInstaller croirait relancer un morceau de l'ancienne)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": "TriPhotos", "Accept": accept})
    return urllib.request.urlopen(req, timeout=30, context=SSL_CTX)


def _nouveautes(texte):
    """Le texte de la version, sans la liste des fichiers ni les lignes techniques."""
    lignes = []
    for l in (texte or "").splitlines():
        if re.match(r"^(Co-Authored-By|Claude-Session|Signed-off-by):", l.strip(), re.I):
            continue
        lignes.append(l)
    t = "\n".join(lignes)
    if "Modification :" in t:
        t = t.split("Modification :", 1)[1]
    return t.strip()


class MiseAJour:
    def __init__(self):
        self.lock = threading.Lock()
        self.etat = {"version": VERSION, "verifie": False, "disponible": False, "nouvelle": None,
                     "nouveautes": "", "taille": 0, "en_cours": False, "phase": "", "fait": 0, "total": 0,
                     "erreur": None, "redemarrage": False, "automatique": False, "raison": "", "echec": "", "page": PAGE}
        self.asset = None

    # -- 1. y a-t-il une nouvelle version ? ---------------------------------------
    def verifier(self):
        if VERSION == "dev":
            self.etat.update(verifie=True, echec="Version de développement : pas de mise à jour automatique.")
            return self.etat
        try:
            with _get(API) as r:
                rel = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            self.etat.update(verifie=True, echec="Impossible de joindre le site des mises à jour. "
                                                 "Vérifiez la connexion à Internet et réessayez.")
            print("Mise à jour : vérification impossible :", e)
            return self.etat
        tag = rel.get("tag_name", "")
        prets = {a.get("name"): a for a in rel.get("assets", []) if a.get("state", "uploaded") == "uploaded"}
        asset = prets.get(fichier_attendu())
        if asset is None and sys.platform == "darwin" and platform.machine() != "arm64":
            # appli Intel sur un Mac à puce Apple (Rosetta) : si la version Apple Silicon n'est pas encore
            # fabriquée, la version Intel fonctionne aussi
            asset = prets.get("Tri-Photos-Mac-Intel.zip")
        plus_recente = num(tag) > num(VERSION)
        dispo = plus_recente and asset is not None
        app = emplacement_appli()
        auto, raison = bool(app), ""
        if app and sys.platform == "darwin" and "AppTranslocation" in str(app):
            auto, raison = False, "Glissez Tri Photos dans le dossier Applications pour activer les mises à jour automatiques."
        elif app and not os.access(app.parent, os.W_OK):
            auto, raison = False, "Tri Photos est dans un dossier protégé : la mise à jour se fera par le navigateur."
        self.asset = asset if dispo else None
        # nouvelle version publiée, mais le fichier pour cet ordinateur est encore en fabrication
        preparation = tag.lstrip("v") if plus_recente and not dispo else None
        self.etat.update(verifie=True, echec="", disponible=dispo, nouvelle=tag.lstrip("v") if dispo else None,
                         preparation=preparation,
                         nouveautes=_nouveautes(rel.get("body")) if dispo else "",
                         taille=asset.get("size", 0) if dispo else 0, automatique=auto, raison=raison,
                         page=(asset or {}).get("browser_download_url") or PAGE)
        return self.etat

    def verifier_en_fond(self, delai=3, toutes_les=6 * 3600):
        """Vérifie peu après le démarrage, puis toutes les 6 heures si l'appli reste ouverte."""
        def fond():
            time.sleep(delai)
            while True:
                if not self.etat["en_cours"]:
                    self.verifier()
                time.sleep(toutes_les)
        threading.Thread(target=fond, daemon=True).start()

    # -- 2. télécharger, vérifier, installer ----------------------------------------
    def installer(self, quitter):
        """Lance la mise à jour en arrière-plan. quitter() ferme l'appli une fois la nouvelle version prête."""
        with self.lock:
            if self.etat["en_cours"] or not self.asset or not self.etat["automatique"]:
                return False
            self.etat.update(en_cours=True, erreur=None, phase="Téléchargement", fait=0, total=self.asset.get("size", 0))
        threading.Thread(target=self._installer, args=(quitter,), daemon=True).start()
        return True

    def _installer(self, quitter):
        try:
            fichier = self._telecharger()
            self.etat["phase"] = "Installation"
            if sys.platform == "win32":
                relancer = installer_windows(fichier, emplacement_appli())
            else:
                relancer = installer_mac(fichier, emplacement_appli())
            self.etat.update(phase="Redémarrage", redemarrage=True)
            time.sleep(1.2)  # le temps que l'écran affiche « Redémarrage… »
            relancer()
            quitter()
        except PermissionError:
            self.etat.update(erreur="Tri Photos n'a pas le droit de se remplacer dans ce dossier. "
                                    "Téléchargez la nouvelle version avec le bouton ci-dessous.",
                             automatique=False, en_cours=False, phase="")
        except Exception as e:
            import errno
            import traceback
            traceback.print_exc()
            if isinstance(e, OSError) and e.errno == errno.ENOSPC:
                msg = "Pas assez de place sur le disque."
            elif isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
                msg = "La connexion a été interrompue. Vérifiez Internet et réessayez."
            elif isinstance(e, OSError):
                msg = e.strerror or str(e)
            else:
                msg = str(e) or e.__class__.__name__
            self.etat.update(erreur=msg, en_cours=False, phase="")

    def _telecharger(self):
        DOSSIER.mkdir(parents=True, exist_ok=True)
        a = self.asset
        dest = DOSSIER / a["name"]
        part = dest.with_suffix(dest.suffix + ".part")
        h = hashlib.sha256()
        self.etat["fait"] = 0
        with _get(a["browser_download_url"], accept="application/octet-stream") as r, open(part, "wb") as f:
            while True:
                bloc = r.read(1 << 20)
                if not bloc:
                    break
                f.write(bloc)
                h.update(bloc)
                self.etat["fait"] += len(bloc)
        attendu = (a.get("digest") or "").removeprefix("sha256:")
        if a.get("size") and part.stat().st_size != a["size"]:
            raise RuntimeError("Téléchargement incomplet : réessayez.")
        if attendu and h.hexdigest() != attendu:
            raise RuntimeError("Le fichier téléchargé est abîmé : réessayez.")
        os.replace(part, dest)
        return dest


def _renommer(a, b, essais=20):
    """os.rename, en réessayant : sous Windows l'antivirus garde parfois un .exe tout neuf ouvert quelques secondes."""
    for i in range(essais):
        try:
            return os.rename(a, b)
        except PermissionError:
            if i == essais - 1:
                raise
            time.sleep(0.5)


def installer_windows(nouveau: Path, exe: Path):
    """Remplace l'exe en cours d'exécution (renommage autorisé par Windows) ; renvoie la fonction qui relance."""
    ancien = exe.with_name(f"{exe.stem}.ancien.exe")
    if ancien.exists():
        try:
            ancien.unlink()
        except OSError:
            ancien = exe.with_name(f"{exe.stem}.ancien-{int(time.time())}.exe")
    place = exe.with_name(f"{exe.stem}.nouveau.exe")
    shutil.copy2(nouveau, place)  # même dossier que l'exe : le renommage final est instantané
    _renommer(exe, ancien)
    try:
        _renommer(place, exe)
    except OSError:
        _renommer(ancien, exe)  # on remet l'ancienne en place : rien n'est cassé
        raise

    def relancer():
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(exe)], creationflags=flags, close_fds=True, cwd=str(exe.parent), env=_env_relance())
    return relancer


def installer_mac(zip_: Path, app: Path):
    """Remplace « Tri Photos.app » par la nouvelle version ; renvoie la fonction qui relance."""
    tmp = Path(tempfile.mkdtemp(prefix="triphotos-", dir=DOSSIER))
    if shutil.which("ditto"):
        subprocess.run(["ditto", "-x", "-k", str(zip_), str(tmp)], check=True)
    else:
        subprocess.run(["unzip", "-q", str(zip_), "-d", str(tmp)], check=True)
    neuve = next(tmp.glob("*.app"), None)
    if not neuve:
        raise RuntimeError("Archive de mise à jour inattendue.")
    if shutil.which("xattr"):  # au cas où : la nouvelle version ne doit pas être bloquée par Gatekeeper
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(neuve)], capture_output=True)
    ancienne = app.with_name(f".{app.stem}-ancienne.app")
    shutil.rmtree(ancienne, ignore_errors=True)
    os.rename(app, ancienne)  # une appli Mac peut être déplacée pendant qu'elle tourne
    try:
        shutil.move(str(neuve), str(app))
    except Exception:
        shutil.rmtree(app, ignore_errors=True)
        os.rename(ancienne, app)  # on remet l'ancienne en place : rien n'est cassé
        raise

    def relancer():
        script = (f'while kill -0 {os.getpid()} 2>/dev/null; do sleep 0.3; done; '
                  f'rm -rf "{ancienne}"; open "{app}"')
        subprocess.Popen(["/bin/sh", "-c", script], start_new_session=True, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_env_relance())
    return relancer
