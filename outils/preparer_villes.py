"""Fabrique app/donnees/villes.tsv.gz et app/donnees/pays.json (à relancer seulement pour mettre à jour).

Sources (paquets npm, à télécharger avec « npm pack ») :
  - all-the-cities : villes de plus de 1000 habitants avec leur population (données GeoNames, CC-BY 4.0)
  - i18n-iso-countries : noms des pays en français (MIT)
Usage : python outils/preparer_villes.py <all-the-cities/package> <i18n-iso-countries/package>
"""
import gzip
import json
import sys
from pathlib import Path

IGNORES = {"PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH"}  # quartiers, lieux historiques ou détruits


def lire_pbf(data):
    pos = 0

    def varint():
        nonlocal pos
        r = s = 0
        while True:
            b = data[pos]
            pos += 1
            r |= (b & 0x7F) << s
            s += 7
            if b < 0x80:
                return r

    def svarint():
        v = varint()
        return (v >> 1) ^ -(v & 1)

    lat = lon = 0
    while pos < len(data):
        fin = varint() + pos
        v = {}
        while pos < fin:
            cle = varint()
            tag, typ = cle >> 3, cle & 7
            if tag in (1, 10, 11):
                x = svarint()
                if tag == 10:
                    lon += x
                    v["lon"] = lon / 1e5
                elif tag == 11:
                    lat += x
                    v["lat"] = lat / 1e5
            elif typ == 0:
                v[tag] = varint()
            elif typ == 2:
                n = varint()
                v[tag] = data[pos:pos + n].decode("utf-8")
                pos += n
            else:
                raise ValueError(f"type {typ}")
        yield v


villes = list(lire_pbf((Path(sys.argv[1]) / "cities.pbf").read_bytes()))
pays = json.load(open(Path(sys.argv[2]) / "langs" / "fr.json", encoding="utf-8"))["countries"]
dest = Path(__file__).resolve().parent.parent / "app" / "donnees"
dest.mkdir(exist_ok=True)
n = 0
with gzip.open(dest / "villes.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
    for v in villes:
        nom = v.get(2, "").replace("\t", " ").strip()
        if nom and v.get(7) not in IGNORES and "lat" in v:
            f.write(f"{v['lat']:.4f}\t{v['lon']:.4f}\t{nom}\t{v.get(3, '')}\t{v.get(9, 0)}\n")
            n += 1
noms = {k: (v[0] if isinstance(v, list) else v) for k, v in pays.items()}
(dest / "pays.json").write_text(json.dumps(noms, ensure_ascii=False, sort_keys=True), encoding="utf-8")
print(n, "villes,", len(noms), "pays")
