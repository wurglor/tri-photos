"""Coordonnées GPS -> « Ville, Pays », sans Internet.

On cherche la ville la plus proche dans une liste de 130 000 villes du monde (plus de 1000 habitants,
données GeoNames CC-BY 4.0) intégrée à l'appli : instantané, rien n'est envoyé sur Internet.
Liste fabriquée par outils/preparer_villes.py.
"""
import gzip
import json
import math
import threading

from .config import BASE

DONNEES = BASE / "app" / "donnees"
RAYON_MAX_KM = 50  # au-delà (en mer, en pleine nature…) : pas de lieu
# grandes villes étrangères : leur nom en français
EN_FRANCAIS = {
    "London": "Londres", "New York City": "New York", "Vienna": "Vienne", "Venice": "Venise",
    "Brussels": "Bruxelles", "Antwerpen": "Anvers", "Lisbon": "Lisbonne", "Moscow": "Moscou",
    "Warsaw": "Varsovie", "Athens": "Athènes", "Copenhagen": "Copenhague", "Edinburgh": "Édimbourg",
    "Beijing": "Pékin", "Mexico City": "Mexico", "Cairo": "Le Caire", "Algiers": "Alger",
    "Marrakesh": "Marrakech", "Barcelona": "Barcelone", "Zaragoza": "Saragosse", "Genoa": "Gênes",
    "Saint Petersburg": "Saint-Pétersbourg", "Bucharest": "Bucarest", "Hamburg": "Hambourg",
    "Frankfurt am Main": "Francfort", "The Hague": "La Haye", "Kraków": "Cracovie", "Havana": "La Havane",
    "Tangier": "Tanger", "Jerusalem": "Jérusalem", "Philadelphia": "Philadelphie",
    "New Orleans": "La Nouvelle-Orléans", "Cape Town": "Le Cap", "Ho Chi Minh City": "Hô-Chi-Minh-Ville",
    "Seoul": "Séoul", "Singapore": "Singapour", "Sevilla": "Séville", "Córdoba": "Cordoue",
    "Málaga": "Malaga", "Nürnberg": "Nuremberg", "Geneva": "Genève", "Basel": "Bâle", "Mainz": "Mayence",
    "Aachen": "Aix-la-Chapelle", "Cologne": "Cologne", "Mantova": "Mantoue", "Padova": "Padoue",
    "Livorno": "Livourne", "Gothenburg": "Göteborg", "Hanoi": "Hanoï", "Rome": "Rome",
}


class Geocodeur:
    def __init__(self):
        self.lock = threading.Lock()
        self.grille = None
        self.pays = {}
        self.cache = {}

    def _charger(self):
        with self.lock:
            if self.grille is not None:
                return
            try:
                self.pays = json.loads((DONNEES / "pays.json").read_text(encoding="utf-8"))
            except Exception:
                self.pays = {}
            grille = {}
            try:
                with gzip.open(DONNEES / "villes.tsv.gz", "rt", encoding="utf-8") as f:
                    for ligne in f:
                        lat, lon, nom, cc, pop = ligne.rstrip("\n").split("\t")
                        lat, lon = float(lat), float(lon)
                        grille.setdefault((math.floor(lat), math.floor(lon)), []).append(
                            (lat, lon, nom, cc, math.sqrt(max(int(pop or 0), 1000))))
            except Exception as e:
                print("villes :", e)
            self.grille = grille

    def lieu(self, lat, lon):
        """Renvoie {"ville", "pays", "lieu"} ou None."""
        if lat is None or lon is None:
            return None
        cle = (round(lat, 3), round(lon, 3))  # ~100 m : les photos d'un même endroit partagent le calcul
        if cle in self.cache:
            return self.cache[cle]
        self._charger()
        cl = math.cos(math.radians(lat))
        # score = distance / √population : on est « à » une petite commune seulement si on est tout près,
        # sinon la grande ville voisine l'emporte (Paris plutôt qu'un quartier, Marseille plutôt qu'un hameau)
        meilleur, score_min, d_min = None, None, None
        bi, bj = math.floor(lat), math.floor(lon)
        for i in range(bi - 1, bi + 2):
            for j in range(bj - 1, bj + 2):
                for v in self.grille.get((i, ((j + 180) % 360) - 180), ()):
                    dlon = (v[1] - lon + 540) % 360 - 180
                    d = math.hypot(v[0] - lat, dlon * cl) * 111.2
                    if d > RAYON_MAX_KM:
                        continue
                    s = max(d, 1.0) / v[4]
                    if score_min is None or s < score_min:
                        meilleur, score_min = v, s
                    if d_min is None or d < d_min:
                        d_min = d
        res = None
        if meilleur is not None:
            ville, pays = EN_FRANCAIS.get(meilleur[2], meilleur[2]), self.pays.get(meilleur[3], meilleur[3])
            res = {"ville": ville, "pays": pays, "lieu": f"{ville}, {pays}"}
        if len(self.cache) > 200_000:
            self.cache.clear()
        self.cache[cle] = res
        return res

    def sauver(self):  # rien à enregistrer : tout est local (gardé pour compatibilité)
        pass
