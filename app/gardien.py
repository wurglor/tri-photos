"""Le gardien : pour que les longues tâches (analyse, rangement) ne restent jamais bloquées, même quand
personne n'est là pour regarder.

- les fichiers sont lus par des fils surveillés (`Ouvriers`) : un fichier qui ne se lit pas (disque qui ne
  répond plus, fichier resté dans le nuage, fichier abîmé qui fait tourner le décodeur en rond) est laissé
  de côté au bout de sa limite et son fil est remplacé : l'analyse continue ;
- `sous_garde()` abandonne une copie ou une lecture qui n'avance plus ;
- `eveil()` empêche l'ordinateur de se mettre en veille pendant le travail ;
- `dans_le_nuage()` repère les fichiers OneDrive / iCloud qui ne sont pas sur l'ordinateur ;
- `Allure` estime le temps restant ;
- le journal (`DATA_DIR/journal.txt`) garde la trace de ce qui s'est passé, pour le rapport à copier.
"""
import itertools
import os
import platform
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime

from .config import DATA_DIR, VERSION

LENT = 20          # s : un fichier plus long que ça à lire est signalé à l'écran
LIMITE = 120       # s : au-delà, il est laissé de côté (il sera quand même rangé, et réessayé une fois)
ESSAIS_MAX = 2     # un fichier laissé de côté 2 fois n'est plus relu (il reste rangé normalement)
SILENCE = 90       # s : une copie ou une lecture qui n'avance plus depuis ce temps est abandonnée
SILENCE_RECHERCHE = 90  # s : un emplacement qui ne donne plus rien pendant la recherche est laissé de côté


class Bloque(Exception):
    """Plus rien n'avance : l'opération a été abandonnée."""


# ------------------------------------------------------------------ fils d'analyse surveillés
class Ouvriers:
    """Plusieurs fils qui appliquent `fn` aux tâches envoyées. Si une tâche dépasse sa limite, `abandonner()`
    la laisse tomber et embauche un autre fil : le fil bloqué finira (ou pas) dans son coin, son résultat
    sera ignoré. Python ne sait pas arrêter un fil de force ; il est marqué « daemon », il disparaît
    quand on ferme l'appli."""

    def __init__(self, n, fn):
        self.fn = fn
        self.taches = queue.Queue()
        self.resultats = queue.Queue()
        self.lock = threading.Lock()
        self.actifs = {}         # numéro du fil -> (tâche, début)
        self.abandonnes = set()  # fils remplacés parce que bloqués
        self.bloques = 0         # fils abandonnés pas encore revenus
        self.vivants = 0
        self._num = itertools.count()
        for _ in range(n):
            self._embaucher()

    def _embaucher(self):
        k = next(self._num)
        with self.lock:
            self.vivants += 1
        threading.Thread(target=self._travailler, args=(k,), daemon=True, name=f"analyse-{k}").start()

    def _travailler(self, k):
        while True:
            x = self.taches.get()
            if x is None:
                return
            debut = time.monotonic()
            with self.lock:
                self.actifs[k] = (x, debut)
            try:
                r, err = self.fn(x), None
            except Exception as e:
                r, err = None, e
            with self.lock:
                self.actifs.pop(k, None)
                if k in self.abandonnes:  # trop tard : un autre fil a pris la relève
                    self.bloques -= 1
                    return
            self.resultats.put((x, r, err, time.monotonic() - debut))

    def envoyer(self, x):
        self.taches.put(x)

    def resultat(self, attente):
        try:
            return self.resultats.get(timeout=attente)
        except queue.Empty:
            return None

    def en_cours(self):
        """[(numéro du fil, tâche, secondes écoulées)] des tâches en cours."""
        t = time.monotonic()
        with self.lock:
            return [(k, x, t - d) for k, (x, d) in self.actifs.items()]

    def abandonner(self, k):
        """Laisse tomber la tâche du fil k et met un autre fil à sa place. Faux si elle venait de finir."""
        with self.lock:
            if k not in self.actifs:
                return False
            del self.actifs[k]
            self.abandonnes.add(k)
            self.bloques += 1
            self.vivants -= 1
        self._embaucher()
        return True

    def vider(self):
        """Retire les tâches pas encore commencées (arrêt demandé). Renvoie leur nombre."""
        n = 0
        while True:
            try:
                self.taches.get_nowait()
            except queue.Empty:
                return n
            n += 1

    def fermer(self):
        with self.lock:
            n = self.vivants
        for _ in range(n):
            self.taches.put(None)


# ------------------------------------------------------------------ une opération sous surveillance
def sous_garde(fn, suivi=None, silence=None, alerte=None):
    """Lance fn() dans un fil et attend. `suivi["t"]` (time.monotonic) est mis à jour par fn à chaque
    avancée (bloc copié…) ; si rien n'avance pendant `silence` secondes, on abandonne : suivi["abandon"]
    passe à vrai (fn doit alors ne plus rien faire d'irréversible) et Bloque est levée.
    alerte(secondes sans nouvelles) est appelée pendant un silence de plus de 15 s (None quand ça repart)."""
    silence = SILENCE if silence is None else silence
    if suivi is None:
        suivi = {}
    suivi.setdefault("t", time.monotonic())
    suivi.setdefault("abandon", False)
    signale = False
    r = {}

    def f():
        try:
            r["ok"] = fn()
        except BaseException as e:
            r["err"] = e
    t = threading.Thread(target=f, daemon=True, name="sous-garde")
    t.start()
    while True:
        t.join(0.5)
        if not t.is_alive():
            break
        muet = time.monotonic() - suivi["t"]
        if alerte and (muet > 15 or signale):
            alerte(muet if muet > 15 else None)
            signale = muet > 15
        if muet > silence:
            suivi["abandon"] = True
            if alerte:
                alerte(None)
            raise Bloque(f"rien n'a avancé depuis {duree(silence)}")
    if signale:
        alerte(None)
    if "err" in r:
        raise r["err"]
    return r.get("ok")


def lister_sous_garde(lister, *args, silence=None, alerte=None, arret=None, **kw):
    """Parcourt un emplacement dans un fil à part : si plus rien n'arrive (disque réseau qui ne répond plus,
    disque débranché…), on s'arrête là au lieu d'attendre indéfiniment (Bloque).
    `lister(..., pouls=True)` donne None à chaque dossier visité : c'est le signe que ça avance.
    alerte(secondes) est appelée pendant un silence (None quand ça repart) ; arret() vrai : on s'arrête là."""
    silence = SILENCE_RECHERCHE if silence is None else silence
    q = queue.Queue(maxsize=2000)
    FIN = object()
    abandon = threading.Event()

    def f():
        try:
            for p in lister(*args, pouls=True, **kw):
                while True:
                    if abandon.is_set():
                        return
                    try:
                        q.put(p, timeout=1)
                        break
                    except queue.Full:
                        pass
        except BaseException as e:
            q.put(e)
        q.put(FIN)
    threading.Thread(target=f, daemon=True, name="recherche").start()
    dernier = time.monotonic()
    signale = False
    try:
        while True:
            try:
                x = q.get(timeout=1)
            except queue.Empty:
                if arret and arret():
                    return
                muet = time.monotonic() - dernier
                if muet > 10 and alerte:
                    alerte(muet)
                    signale = True
                if muet > silence:
                    raise Bloque(f"aucune réponse depuis {duree(silence)}")
                continue
            dernier = time.monotonic()
            if signale and alerte:
                alerte(None)
                signale = False
            if x is FIN:
                return
            if isinstance(x, BaseException):
                raise x
            if x is not None:
                yield x
    finally:
        abandon.set()


# ------------------------------------------------------------------ pas de veille pendant le travail
@contextmanager
def eveil():
    """Empêche l'ordinateur de se mettre en veille tant que dure le travail (l'écran peut s'éteindre)."""
    caf = None
    try:
        if sys.platform == "win32":
            import ctypes
            # ES_CONTINUOUS | ES_SYSTEM_REQUIRED, valable pour ce fil jusqu'au prochain appel
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
        elif sys.platform == "darwin":
            caf = subprocess.Popen(["caffeinate", "-im", "-w", str(os.getpid())],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        noter(f"Anti-veille indisponible : {e}")
    try:
        yield
    finally:
        try:
            if sys.platform == "win32":
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            elif caf:
                caf.terminate()
        except Exception:
            pass


# ------------------------------------------------------------------ fichiers restés dans le nuage
_NUAGE_WIN = 0x00400000 | 0x00040000 | 0x00001000  # RECALL_ON_DATA_ACCESS | RECALL_ON_OPEN | OFFLINE
_NUAGE_MAC = 0x40000000                            # SF_DATALESS : contenu pas encore téléchargé


def dans_le_nuage(st):
    """Vrai si le fichier n'est pas vraiment sur l'ordinateur (OneDrive « à la demande », iCloud
    « optimiser le stockage », Google Drive en flux…) : le lire le téléchargerait, ce qui est très lent."""
    a = getattr(st, "st_file_attributes", 0) or 0
    if a & _NUAGE_WIN:
        return True
    return bool((getattr(st, "st_flags", 0) or 0) & _NUAGE_MAC)


def icloud_absent(nom):
    """« .IMG_1234.HEIC.icloud » : ancien format d'iCloud Drive pour un fichier resté en ligne.
    Renvoie le vrai nom du fichier, ou None."""
    if nom.startswith(".") and nom.endswith(".icloud") and len(nom) > 8:
        return nom[1:-7]
    return None


# ------------------------------------------------------------------ temps restant
class Allure:
    """Temps restant estimé d'après la vitesse des 90 dernières secondes."""

    def __init__(self):
        self.cle, self.points, self.dernier = None, deque(), None

    def estimer(self, cle, fait, total):
        t = time.monotonic()
        if cle != self.cle or (self.points and fait < self.points[-1][1]):
            self.cle, self.points, self.dernier = cle, deque(), None
        if not total:
            return None
        self.points.append((t, fait))
        while len(self.points) > 2 and t - self.points[0][0] > 90:
            self.points.popleft()
        t0, f0 = self.points[0]
        if t - t0 < 6 or fait <= f0:
            return self.dernier if t - t0 < 30 else None
        reste = (total - fait) / ((fait - f0) / (t - t0))
        # on lisse un peu pour que le chiffre ne saute pas à chaque instant
        self.dernier = reste if self.dernier is None else 0.7 * self.dernier + 0.3 * reste
        return max(0, self.dernier)


# ------------------------------------------------------------------ journal
JOURNAL = DATA_DIR / "journal.txt"
_JLOCK = threading.Lock()


def noter(msg):
    """Ajoute une ligne datée au journal (gardé petit : l'ancien est mis de côté au-delà de 500 Ko)."""
    ligne = f"{datetime.now():%d/%m %H:%M:%S}  {msg}\n"
    with _JLOCK:
        try:
            if JOURNAL.exists() and JOURNAL.stat().st_size > 500_000:
                os.replace(JOURNAL, JOURNAL.with_suffix(".ancien.txt"))
            with open(JOURNAL, "a", encoding="utf-8") as f:
                f.write(ligne)
        except OSError:
            pass


def fin_du_journal(n=60):
    try:
        with open(JOURNAL, encoding="utf-8", errors="replace") as f:
            return [x.rstrip("\n") for x in deque(f, n)]
    except OSError:
        return []


class _VersJournal:
    """Remplace la sortie d'erreur (absente dans l'appli fabriquée) : les erreurs vont dans le journal."""
    encoding = "utf-8"

    def __init__(self):
        self.tampon = ""

    def write(self, s):
        self.tampon += s
        while "\n" in self.tampon:
            ligne, self.tampon = self.tampon.split("\n", 1)
            if ligne.strip():
                noter(ligne)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False


def brancher_journal():
    """Dans l'appli fabriquée (fenêtre seule, sans console), print() et les erreurs partent dans le vide :
    on les envoie dans le journal."""
    if sys.stderr is None:
        sys.stderr = _VersJournal()
    if sys.stdout is None:
        sys.stdout = _VersJournal()


# ------------------------------------------------------------------ l'ordinateur
def ordinateur():
    """Quelques mots sur l'ordinateur, pour le rapport."""
    if sys.platform == "win32":
        systeme = f"Windows {platform.release()} ({platform.version()})"
    elif sys.platform == "darwin":
        systeme = f"macOS {platform.mac_ver()[0]}"
    else:
        systeme = f"{platform.system()} {platform.release()}"
    puce = platform.machine()
    memoire = None
    try:
        if sys.platform == "win32":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = M()
            m.dwLength = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            memoire = m.ullTotalPhys
        elif sys.platform == "darwin":
            memoire = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True,
                                         timeout=3).stdout.strip())
        else:
            memoire = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except Exception:
        pass
    return {"version": VERSION, "systeme": systeme, "puce": puce, "coeurs": os.cpu_count() or 0,
            "memoire": memoire}


def genre_disque(chemin):
    """« disque réseau », « disque amovible »… (Windows ; ailleurs on ne sait pas, None)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        racine = os.path.splitdrive(os.path.abspath(chemin))[0]
        if racine.startswith("\\\\"):
            return "réseau"
        t = ctypes.windll.kernel32.GetDriveTypeW(racine + "\\")
        return {2: "amovible", 3: "interne", 4: "réseau", 5: "CD/DVD", 6: "mémoire"}.get(t)
    except Exception:
        return None


def duree(s):
    """12 s, 4 min, 1 h 05."""
    s = int(round(s or 0))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        m, r = divmod(s, 60)
        return f"{m} min {r:02d}" if m < 10 and r else f"{m} min"
    h, m = divmod(s // 60, 60)
    return f"{h} h {m:02d}"
