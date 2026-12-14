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


def regrouper(cat):
    """Range chaque visage sans personne dans la personne la plus proche, ou en crée une."""
    personnes = []
    for p in cat.q("SELECT id, centre, nb FROM personnes"):
        if p["centre"]:
            personnes.append([p["id"], np.frombuffer(p["centre"], dtype=np.float32).copy(), p["nb"] or 1])
    for v in cat.q("SELECT id, emb FROM visages WHERE personne_id IS NULL ORDER BY score DESC"):
        e = np.frombuffer(v["emb"], dtype=np.float32)
        meilleur, sim = None, -1
        for p in personnes:
            s = float(np.dot(p[1], e) / (np.linalg.norm(p[1]) or 1))
            if s > sim:
                meilleur, sim = p, s
        if meilleur is not None and sim >= SEUIL_MEME_PERSONNE:
            meilleur[1] = meilleur[1] * meilleur[2] + e
            meilleur[2] += 1
            meilleur[1] /= meilleur[2]
            cat.ex("UPDATE visages SET personne_id=? WHERE id=?", (meilleur[0], v["id"]))
        else:
            pid = cat.ex("INSERT INTO personnes (couverture, centre, nb) VALUES (?, ?, 1)",
                         (v["id"], e.tobytes()))
            personnes.append([pid, e.copy(), 1])
            cat.ex("UPDATE visages SET personne_id=? WHERE id=?", (pid, v["id"]))
    for p in personnes:
        cat.ex("UPDATE personnes SET centre=?, nb=? WHERE id=?", (p[1].astype(np.float32).tobytes(), p[2], p[0]))
    # nombre de photos (gardées) par personne
    cat.ex("""UPDATE personnes SET nb = (SELECT COUNT(DISTINCT v.media_id) FROM visages v
              JOIN medias m ON m.id = v.media_id WHERE v.personne_id = personnes.id AND m.statut IN ('nouveau','garde'))""")
