"""Détection et reconnaissance des visages, 100 % sur l'ordinateur (OpenCV YuNet + SFace)."""
import ssl
import urllib.request
from pathlib import Path

import numpy as np

from .config import BASE, DATA_DIR

MODELES = {
    "yunet.onnx": "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                  "face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "sface.onnx": "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                  "face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
SEUIL_MEME_PERSONNE = 0.40   # similarité cosinus (SFace recommande 0.363)
SCORE_MIN = 0.85             # confiance minimale de détection
TAILLE_MIN = 40              # visages plus petits ignorés (pixels, image 1280 px)


def chemin_modele(nom):
    for d in (BASE / "modeles", DATA_DIR / "modeles"):
        if (d / nom).exists() and (d / nom).stat().st_size > 100_000:
            return d / nom
    d = DATA_DIR / "modeles"
    d.mkdir(parents=True, exist_ok=True)
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    with urllib.request.urlopen(MODELES[nom], timeout=120, context=ctx) as r:
        (d / nom).write_bytes(r.read())
    return d / nom


class Visages:
    def __init__(self):
        import cv2
        self.cv2 = cv2
        self.det = cv2.FaceDetectorYN.create(str(chemin_modele("yunet.onnx")), "", (320, 320), SCORE_MIN, 0.3, 5000)
        self.rec = cv2.FaceRecognizerSF.create(str(chemin_modele("sface.onnx")), "")

    def trouver(self, img_pil):
        """Renvoie une liste de (boite (x,y,w,h), score, empreinte 128 floats normalisée, image du visage)."""
        cv2 = self.cv2
        bgr = cv2.cvtColor(np.asarray(img_pil), cv2.COLOR_RGB2BGR)
        h, w = bgr.shape[:2]
        self.det.setInputSize((w, h))
        _, faces = self.det.detect(bgr)
        res = []
        if faces is None:
            return res
        for f in faces:
            x, y, fw, fh, score = int(f[0]), int(f[1]), int(f[2]), int(f[3]), float(f[14])
            if score < SCORE_MIN or min(fw, fh) < TAILLE_MIN:
                continue
            crop = self.rec.alignCrop(bgr, f)
            emb = self.rec.feature(crop).flatten().astype(np.float32)
            emb /= (np.linalg.norm(emb) or 1)
            # vignette carrée un peu plus large que le visage
            m = int(max(fw, fh) * 0.35)
            x0, y0 = max(0, x - m), max(0, y - m)
            x1, y1 = min(w, x + fw + m), min(h, y + fh + m)
            vignette = img_pil.crop((x0, y0, x1, y1)).resize((160, 160))
            res.append(((x, y, fw, fh), score, emb, vignette))
        return res


def regrouper(cat, etat=None, stop=None):
    """Range chaque visage sans personne dans la personne la plus proche, ou en crée une.
    Comparaison de chaque visage à toutes les personnes d'un coup (calcul matriciel) et écritures groupées :
    quelques secondes même avec des dizaines de milliers de visages. etat["fait"/"total"] suit l'avancée."""
    ids, centres, nbs = [], [], []
    for p in cat.q("SELECT id, centre, nb FROM personnes"):
        if p["centre"]:
            ids.append(p["id"])
            centres.append(np.frombuffer(p["centre"], dtype=np.float32))
            nbs.append(p["nb"] or 1)
    a_ranger = cat.q("SELECT id, emb FROM visages WHERE personne_id IS NULL AND emb IS NOT NULL ORDER BY score DESC")
    if etat is not None:
        etat.update(fait=0, total=len(a_ranger))
    if not a_ranger:
        return
    dim = len(a_ranger[0]["emb"]) // 4
    cap = max(64, 2 * (len(ids) + 64))
    C = np.zeros((cap, dim), dtype=np.float32)   # centres des personnes
    N = np.ones(cap, dtype=np.float32)            # norme de chaque centre
    if ids:
        C[:len(ids)] = np.stack(centres)
        N[:len(ids)] = np.linalg.norm(C[:len(ids)], axis=1)
        N[N == 0] = 1
    nbs = list(nbs)
    k = len(ids)
    attribution = []    # (personne (indice), visage)
    with cat.lot():
        for i, v in enumerate(a_ranger):
            if stop and i % 500 == 0 and stop():
                break
            if etat is not None:
                etat["fait"] = i + 1
            e = np.frombuffer(v["emb"], dtype=np.float32)
            if len(e) != dim:
                continue
            j = -1
            if k:
                sims = (C[:k] @ e) / N[:k]
                j = int(np.argmax(sims))
                if sims[j] < SEUIL_MEME_PERSONNE:
                    j = -1
            if j >= 0:
                C[j] = (C[j] * nbs[j] + e) / (nbs[j] + 1)
                N[j] = np.linalg.norm(C[j]) or 1
                nbs[j] += 1
            else:
                if k == len(C):  # plus de place : on double
                    C = np.vstack([C, np.zeros_like(C)])
                    N = np.concatenate([N, np.ones_like(N)])
                C[k], N[k] = e, np.linalg.norm(e) or 1
                ids.append(cat.ex("INSERT INTO personnes (couverture, centre, nb) VALUES (?, ?, 1)",
                                  (v["id"], e.tobytes())))
                nbs.append(1)
                j = k
                k += 1
            attribution.append((ids[j], v["id"]))
        cat.exm("UPDATE visages SET personne_id=? WHERE id=?", attribution)
        cat.exm("UPDATE personnes SET centre=?, nb=? WHERE id=?",
                [(C[j].astype(np.float32).tobytes(), nbs[j], ids[j]) for j in range(k)])
        # nombre de photos (gardées) par personne
        cat.ex("""UPDATE personnes SET nb = (SELECT COUNT(DISTINCT v.media_id) FROM visages v
                  JOIN medias m ON m.id = v.media_id WHERE v.personne_id = personnes.id AND m.statut IN ('nouveau','garde'))""")
