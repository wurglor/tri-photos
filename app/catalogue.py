"""Catalogue SQLite : mémorise chaque fichier, d'où il vient, où il est rangé,
sa date, son lieu, ses visages et ses doublons."""
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS medias (
    id INTEGER PRIMARY KEY,
    origine TEXT UNIQUE,          -- chemin d'origine (là où il a été trouvé)
    source TEXT,                  -- nom de l'emplacement fouillé (ex. « Clé USB »)
    chemin TEXT,                  -- chemin dans la photothèque (vide tant que pas rangé)
    nom TEXT,
    type TEXT,                    -- photo | video
    taille INTEGER, mtime REAL,
    largeur INTEGER, hauteur INTEGER, duree REAL,
    date TEXT, date_src TEXT,     -- ISO « 2024-07-13T18:42:10 », d'où vient la date
    lat REAL, lon REAL, lieu TEXT, ville TEXT, pays TEXT,
    appareil TEXT,
    sha1 TEXT, dhash TEXT,
    statut TEXT DEFAULT 'nouveau',-- nouveau | garde | doublon | corbeille | supprime
    meilleur_id INTEGER,          -- pour un doublon : la version gardée
    raison TEXT,                  -- identique | reduite
    rafale INTEGER,               -- numéro de rafale (photos presque identiques)
    miniature INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS i_sha1 ON medias(sha1);
CREATE INDEX IF NOT EXISTS i_statut ON medias(statut);
CREATE INDEX IF NOT EXISTS i_date ON medias(date);
CREATE TABLE IF NOT EXISTS personnes (
    id INTEGER PRIMARY KEY, nom TEXT, couverture INTEGER, centre BLOB, nb INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS visages (
    id INTEGER PRIMARY KEY, media_id INTEGER, personne_id INTEGER,
    x INTEGER, y INTEGER, w INTEGER, h INTEGER, score REAL, emb BLOB
);
CREATE INDEX IF NOT EXISTS i_vmedia ON visages(media_id);
CREATE INDEX IF NOT EXISTS i_vpers ON visages(personne_id);
"""


class Catalogue:
    def __init__(self, bibliotheque: Path):
        self.bibliotheque = Path(bibliotheque)
        self.dossier = self.bibliotheque / ".triphotos"
        self.miniatures = self.dossier / "miniatures"
        self.miniatures.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.dossier / "catalogue.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        # colonnes ajoutées après la première version (tri manuel et corbeille)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(medias)")}
        for col, typ in (("verifie", "INTEGER"), ("corbeille_de", "TEXT"), ("corbeille_statut", "TEXT"),
                         ("corbeille_date", "TEXT"),
                         # version 3 : qualité, catégorie, empreinte vidéo, compagnons (Live Photo, RAW)
                         ("nettete", "REAL"), ("luminosite", "REAL"), ("categorie", "TEXT"), ("vhash", "TEXT"),
                         ("compagnon_de", "INTEGER"), ("analyse_v", "INTEGER"),
                         # fichier qu'on n'a pas pu lire (« trop long à lire », « illisible ») et nombre d'essais
                         ("probleme", "TEXT"), ("essais", "INTEGER")):
            if col not in cols:
                self.db.execute(f"ALTER TABLE medias ADD COLUMN {col} {typ}")
        # index ajoutés pour aller plus vite (doublons, rafales, Live Photos / RAW)
        self.db.executescript("""CREATE INDEX IF NOT EXISTS i_meilleur ON medias(meilleur_id);
                                 CREATE INDEX IF NOT EXISTS i_rafale ON medias(rafale);
                                 CREATE INDEX IF NOT EXISTS i_compagnon ON medias(compagnon_de);""")
        self.db.commit()
        self._lots, self._valide = 0, time.monotonic()
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_stat1'").fetchone():
            self.statistiques()

    def statistiques(self):
        """Aide SQLite à choisir la façon la plus rapide de chercher (à refaire après une analyse)."""
        with self.lock:
            self.db.execute("ANALYZE")
            self.db.commit()

    # -- écritures groupées ------------------------------------------------------
    @contextmanager
    def lot(self):
        """Pendant un traitement de beaucoup de fichiers (rangement, corbeille…), les écritures sont validées
        ensemble au plus toutes les secondes au lieu d'une fois par fichier : des centaines de fois plus rapide."""
        with self.lock:
            self._lots += 1
        try:
            yield
        finally:
            with self.lock:
                self._lots -= 1
                if not self._lots:
                    self._valider()

    def _valider(self):
        self.db.commit()
        self._valide = time.monotonic()

    def _apres_ecriture(self):
        if not self._lots or time.monotonic() - self._valide > 1:
            self._valider()

    # -- accès simples -------------------------------------------------------
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def un(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def ex(self, sql, args=()):
        with self.lock:
            c = self.db.execute(sql, args)
            self._apres_ecriture()
            return c.lastrowid

    def exm(self, sql, lignes):
        with self.lock:
            self.db.executemany(sql, lignes)
            self._apres_ecriture()

    def maj(self, mid, **champs):
        if champs:
            self.ex(f"UPDATE medias SET {','.join(f'{k}=?' for k in champs)} WHERE id=?",
                    [*champs.values(), mid])

    def connus(self):
        """origine -> (taille, mtime, version d'analyse, problème, essais) de tout ce qui est déjà au catalogue."""
        with self.lock:
            return {r[0]: (r[1], r[2] or 0, r[3] or 0, r[4], r[5] or 0)
                    for r in self.db.execute("SELECT origine, taille, mtime, analyse_v, probleme, essais FROM medias")}

    def enregistrer_analyse(self, info, mini, visages):
        """Enregistre un fichier analysé, sa miniature et ses visages, sans valider tout de suite
        (on valide par lots avec valider() : beaucoup plus rapide)."""
        cles = list(info)
        # un fichier déjà connu (modifié, ou analysé par une ancienne version) garde sa place et ses décisions
        gardes = {"origine", "statut", "chemin", "meilleur_id", "raison", "source", "compagnon_de"}
        sql = (f"INSERT INTO medias ({','.join(cles)}) VALUES ({','.join('?' * len(cles))}) "
               f"ON CONFLICT(origine) DO UPDATE SET {','.join(f'{k}=excluded.{k}' for k in cles if k not in gardes)}")
        with self.lock:
            self.db.execute(sql, [info[k] for k in cles])
            mid = self.db.execute("SELECT id FROM medias WHERE origine=?", (info["origine"],)).fetchone()[0]
            if mini:
                self.miniature(mid).write_bytes(mini)
                self.db.execute("UPDATE medias SET miniature=1 WHERE id=?", (mid,))
            self.db.execute("DELETE FROM visages WHERE media_id=?", (mid,))
            for (x, y, w, h), score, emb, jpg in visages:
                c = self.db.execute("INSERT INTO visages (media_id,x,y,w,h,score,emb) VALUES (?,?,?,?,?,?,?)",
                                    (mid, x, y, w, h, score, emb.tobytes()))
                self.visage_img(c.lastrowid).write_bytes(jpg)
            return mid

    def enregistrer_probleme(self, info):
        """Un fichier qu'on n'a pas pu lire : noté quand même (il sera rangé, sans aperçu). S'il était déjà
        connu, il garde ses informations ; on compte seulement un essai de plus."""
        cles = list(info)
        sql = (f"INSERT INTO medias ({','.join(cles)}, essais) VALUES ({','.join('?' * len(cles))}, 1) "
               "ON CONFLICT(origine) DO UPDATE SET probleme=excluded.probleme, essais=IFNULL(essais, 0) + 1, "
               "taille=excluded.taille, mtime=excluded.mtime, analyse_v=excluded.analyse_v")
        with self.lock:
            self.db.execute(sql, [info[k] for k in cles])
            self._apres_ecriture()

    def valider(self):
        with self.lock:
            self._valider()

    def miniature(self, mid):
        return self.miniatures / f"{mid}.jpg"

    def visage_img(self, vid):
        return self.miniatures / f"v{vid}.jpg"
