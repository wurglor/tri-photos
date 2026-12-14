"""Coordonnées GPS -> « Ville, Pays » via OpenStreetMap (Nominatim), avec cache."""
import json
import ssl
import threading
import time
import urllib.parse
import urllib.request

from .config import DATA_DIR

try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()

CACHE = DATA_DIR / "lieux.json"


class Geocodeur:
    def __init__(self):
        self.lock = threading.Lock()
        self.dernier = 0.0
        self.echecs = 0
        try:
            self.cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            self.cache = {}

    def sauver(self):
        try:
            CACHE.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def lieu(self, lat, lon):
        """Renvoie {"ville", "pays", "lieu"} ou None (hors ligne)."""
        cle = f"{lat:.2f},{lon:.2f}"  # ~1 km : les photos proches partagent la requête
        if cle in self.cache:
            return self.cache[cle]
        if self.echecs >= 3:
            return None
        with self.lock:
            attente = 1.1 - (time.time() - self.dernier)  # règle Nominatim : 1 requête/s
            if attente > 0:
                time.sleep(attente)
            url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
                {"lat": f"{lat:.4f}", "lon": f"{lon:.4f}", "format": "json", "zoom": 10, "accept-language": "fr"})
            req = urllib.request.Request(url, headers={"User-Agent": "TriPhotos/2.0"})
            try:
                with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
                    data = json.loads(r.read().decode("utf-8"))
                self.echecs = 0
            except Exception:
                self.echecs += 1
                return None
            finally:
                self.dernier = time.time()
        a = data.get("address", {})
        ville = (a.get("city") or a.get("town") or a.get("village") or a.get("municipality")
                 or a.get("county") or a.get("state"))
        pays = a.get("country")
        res = {"ville": ville, "pays": pays, "lieu": ", ".join(x for x in (ville, pays) if x) or None}
        self.cache[cle] = res
        return res
