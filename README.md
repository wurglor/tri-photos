# Tri Photos

Range automatiquement vos photos et vidéos **par date et par lieu**, sur **Windows** et **Mac**.

```
Photos triées/
  2024/
    2024-07 Juillet - Marseille, France/
    2024-08 Août - Rome, Italie/
    2024-08 Août/                 ← photos sans GPS
```

## 📥 Télécharger l'appli

Allez dans **[Releases](../../releases/latest)** (à droite sur la page du dépôt) et prenez :

| Ordinateur | Fichier |
|---|---|
| Windows | `Tri-Photos-Windows.exe` |
| Mac récent (puce Apple M1, M2, M3…) | `Tri-Photos-Mac-Apple-Silicon.zip` |
| Mac ancien (Intel) | `Tri-Photos-Mac-Intel.zip` |

Pas besoin d'installer Python.

### Premier lancement

L'appli n'est pas signée (la signature officielle Apple et Microsoft est payante), donc le système demande une confirmation la première fois :

- **Windows** : « Windows a protégé votre ordinateur » → *Informations complémentaires* → *Exécuter quand même*.
- **Mac** : double-cliquez sur le `.zip`, glissez **Tri Photos** dans *Applications*, puis faites **clic droit → Ouvrir → Ouvrir**.
  Si le Mac refuse : *Réglages Système → Confidentialité et sécurité → Ouvrir quand même* (en bas).
  Si le Mac dit que l'appli est « endommagée », ouvrez le Terminal et tapez :
  `xattr -cr "/Applications/Tri Photos.app"`

## 🖼️ Utilisation

1. **Dossier des photos** : le dossier à trier.
2. **Ranger dans** : un dossier vide (par ex. « Photos triées »).
3. **Lancer le tri**.

- Cochez **Simulation** la première fois pour voir le résultat sans rien modifier.
- **Copier** garde les originaux intacts. **Déplacer** les retire du dossier d'origine.
- Les **lieux** viennent du GPS des photos et d'OpenStreetMap (internet requis). Environ 1 seconde par nouveau lieu, ensuite c'est mémorisé.
- Les **doublons** exacts sont ignorés.
- Les photos iPhone (**.heic**) sont prises en charge.
- **Bibliothèque Photos du Mac** : le plus simple est d'exporter d'abord (*Fichier → Exporter → Exporter l'original non modifié*), puis de trier ce dossier.

## 🛠️ Améliorer l'appli

Tout le code est dans un seul fichier : **`tri_photos.py`**.

Chaque modification envoyée sur la branche `main` **refabrique automatiquement** l'appli Windows et Mac et publie une nouvelle version dans *Releases* (en 5 à 10 minutes environ). Suivez l'avancement dans l'onglet **Actions**.

**Façons de modifier :**
- **Avec Claude** : demandez la modification en indiquant ce dépôt. Claude modifie `tri_photos.py` et envoie le changement.
- **Directement sur GitHub** : ouvrez `tri_photos.py`, cliquez sur le crayon ✏️, modifiez, puis *Commit changes*.
- **Sur votre ordinateur** (avec Python installé) :
  ```
  pip install -r requirements.txt
  python tri_photos.py
  ```
  pour tester avant d'envoyer.

**Idées faciles à changer dans `tri_photos.py` :**
- le format des dossiers → fonction `trier`, ligne `dossier_mois = ...`
- les extensions de fichiers reconnues → `PHOTO_EXT` et `VIDEO_EXT`
- la précision des lieux (ville, région…) → classe `Geocodeur`, paramètre `zoom`

Si une fabrication échoue, l'onglet **Actions** montre une croix rouge ❌ avec le message d'erreur, et l'ancienne version reste disponible.

## Ligne de commande (facultatif)

```
python tri_photos.py SOURCE DESTINATION [--deplacer] [--simulation] [--sans-lieu]
```
