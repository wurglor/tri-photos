"""Tri manuel et corbeille : une photo ou vidéo « supprimée » va d'abord dans le dossier
« Corbeille » de la photothèque. On peut la récupérer, ou la supprimer définitivement."""
import os
import shutil
from datetime import datetime
from pathlib import Path


def _libre(p: Path):
    if not p.exists():
        return p
    k = 1
    while (q := p.with_name(f"{p.stem}_{k}{p.suffix}")).exists():
        k += 1
    return q


def _retirer_des_albums(cat, fichier: Path):
    """Enlève les liens « Personnes/<nom>/… » qui pointent vers ce fichier."""
    racine = cat.bibliotheque / "Personnes"
    if not racine.exists() or not fichier.exists():
        return
    for lien in racine.glob(f"*/{fichier.name}"):
        try:
            if os.path.samefile(lien, fichier):
                lien.unlink()
        except OSError:
            pass


def mettre_a_la_corbeille(cat, mid, _compagnon=False):
    m = cat.un("SELECT * FROM medias WHERE id=?", (mid,))
    if not m or m["statut"] not in (("compagnon",) if _compagnon else ("nouveau", "garde")):
        return False
    if not _compagnon:  # sa Live Photo et son RAW partent avec elle
        for c in cat.q("SELECT id FROM medias WHERE compagnon_de=? AND statut='compagnon'", (mid,)):
            mettre_a_la_corbeille(cat, c["id"], _compagnon=True)
    src = Path(m["chemin"] or m["origine"])
    if src.exists():
        _retirer_des_albums(cat, src)
        cible = _libre(cat.bibliotheque / "Corbeille" / src.name)
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(cible))
    else:
        cible = None
    cat.maj(mid, statut="corbeille", corbeille_statut=m["statut"], corbeille_de=str(src),
            chemin=str(cible) if cible else None, corbeille_date=datetime.now().isoformat(timespec="seconds"))
    return True


def recuperer(cat, mid):
    m = cat.un("SELECT * FROM medias WHERE id=? AND statut='corbeille'", (mid,))
    if not m:
        return False
    for c in cat.q("SELECT id FROM medias WHERE compagnon_de=? AND statut='corbeille'", (mid,)):
        recuperer(cat, c["id"])
    avant = Path(m["corbeille_de"])
    dans_corbeille = Path(m["chemin"]) if m["chemin"] else None
    retour = None
    if dans_corbeille and dans_corbeille.exists():
        retour = _libre(avant)
        retour.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dans_corbeille), str(retour))
    statut = m["corbeille_statut"] or "garde"
    # le fichier revenait-il de la photothèque (chemin) ou de son emplacement d'origine ?
    etait_range = statut == "garde" or (statut == "compagnon" and cat.bibliotheque in avant.parents)
    cat.maj(mid, statut=statut, verifie=None if statut == "compagnon" else 1, corbeille_de=None, corbeille_statut=None, corbeille_date=None,
            chemin=str(retour) if (retour and etait_range) else None,
            **({"origine": str(retour)} if retour and not etait_range else {}))
    return True


def supprimer_definitivement(cat, mid):
    m = cat.un("SELECT * FROM medias WHERE id=? AND statut='corbeille'", (mid,))
    if not m:
        return 0
    taille = 0
    for c in cat.q("SELECT id FROM medias WHERE compagnon_de=? AND statut='corbeille' AND id!=?", (mid, mid)):
        taille += supprimer_definitivement(cat, c["id"])
    p = Path(m["chemin"]) if m["chemin"] else None
    if p and p.exists() and (cat.bibliotheque / "Corbeille") in p.parents:
        taille = p.stat().st_size
        p.unlink()
    for f in [cat.miniature(mid)] + [cat.visage_img(v["id"]) for v in cat.q("SELECT id FROM visages WHERE media_id=?", (mid,))]:
        try:
            f.unlink()
        except OSError:
            pass
    cat.ex("DELETE FROM visages WHERE media_id=?", (mid,))
    # on garde une ligne « supprime » pour ne pas la reproposer lors d'une prochaine analyse
    cat.maj(mid, statut="supprime", chemin=None, miniature=0)
    return taille
