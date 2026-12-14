# Tri Photos

Rassemble **toutes** vos photos et vidéos éparpillées (ordinateur, disques externes, clés USB, WhatsApp, exports Google Photos / iCloud) dans **une seule photothèque**, triée **par date, par lieu et par personne**, **sans aucun doublon**, puis vous permet de **retrouver** n'importe quelle photo en tapant par exemple « Léa à Marseille en 2024 ».

Fonctionne sur **Windows** et **Mac**.

## 📥 Télécharger l'appli

Allez dans **[Releases](../../releases/latest)** et prenez :

| Ordinateur | Fichier |
|---|---|
| Windows | `Tri-Photos-Windows.exe` |
| Mac récent (puce Apple M1, M2, M3…) | `Tri-Photos-Mac-Apple-Silicon.zip` |
| Mac ancien (Intel) | `Tri-Photos-Mac-Intel.zip` |

Pas besoin d'installer Python.

### Premier lancement

L'appli n'est pas signée (la signature Apple et Microsoft est payante), donc le système demande une confirmation la première fois :

- **Windows** : « Windows a protégé votre ordinateur » → *Informations complémentaires* → *Exécuter quand même*. Le premier démarrage peut prendre une dizaine de secondes.
- **Mac** : double-cliquez sur le `.zip`, glissez **Tri Photos** dans *Applications*, puis **clic droit → Ouvrir → Ouvrir**.
  Si le Mac refuse : *Réglages Système → Confidentialité et sécurité → Ouvrir quand même*.
  S'il dit que l'appli est « endommagée », tapez dans le Terminal : `xattr -cr "/Applications/Tri Photos.app"`

## 🖼️ Ce que fait l'appli

| Écran | À quoi il sert |
|---|---|
| **Rassembler** | Cochez où chercher (Images, Téléchargements, Bureau, disques, clés USB…), cliquez **Analyser** : vous voyez le bilan (fichiers trouvés, doublons, place libérée) **sans que rien ne bouge**. Puis **Rassembler** range tout. |
| **Photothèque** | Toutes vos photos et vidéos, mois par mois, avec les lieux. |
| **Rechercher** | Tapez « Léa à Marseille en 2024 », « vidéos de juillet », « Rome »… Chaque photo a sa **fiche** : quand, où, qui, où elle est rangée, d'où elle venait et quelles copies ont été retirées. |
| **Personnes** | Les visages reconnus. Donnez-leur un nom (« Qui est-ce ? ») ; deux visages avec le même nom sont réunis. |
| **Lieux** | La carte du monde de vos photos. |
| **Doublons** | Les doublons repérés, les rafales à trier, et le bouton pour libérer la place. |
| **Trier** | Les photos et vidéos une par une, en grand : **Garder** (→) ou **Supprimer** (←), ou glissez la photo à droite / à gauche. **Annuler** (Ctrl+Z) revient en arrière. Les vidéos se lisent directement (vitesse ×2 possible). |
| **Corbeille** | Ce que vous avez supprimé dans « Trier ». **Récupérer** remet le fichier à sa place ; **Vider la corbeille** l'efface pour de bon, après un compte à rebours de 10 secondes pour vous laisser réfléchir. |

### Comment c'est rangé

```
Photothèque/
  2024/
    07 Juillet - Marseille, France/
    08 Août - Rome, Italie/
  Personnes/
    Léa/              ← liens vers ses photos (aucune place en plus)
  Doublons/           ← seulement en mode « déplacer »
  Corbeille/          ← ce que vous avez supprimé dans « Trier », récupérable
  Où sont mes fichiers.csv   ← la liste complète, à ouvrir dans Excel ou Numbers
```

### Doublons : comment ça marche

- **Identiques** : même contenu exact, même si le nom est différent.
- **Copies réduites** : la même photo renvoyée par WhatsApp ou e-mail (plus petite, recompressée).
- **La meilleure version est gardée** : la plus grande, avec la date et la position GPS.
- **Rien n'est effacé sans vous** : avec « Ne rien effacer » (par défaut), vos fichiers d'origine restent en place et tout est **copié**. Sinon, les fichiers sont **déplacés** et les doublons vont dans le dossier « Doublons », que vous videz depuis l'écran Doublons quand vous voulez.
- **Rafales** (option) : les photos prises à la suite, presque identiques ; vous choisissez la meilleure.

### Vie privée

La reconnaissance des visages se fait **sur votre ordinateur**. Seules les coordonnées GPS sont envoyées à OpenStreetMap pour connaître le nom de la ville, et les fonds de carte viennent d'OpenStreetMap.

## 🛠️ Améliorer l'appli

Chaque modification envoyée sur la branche `main` **refabrique automatiquement** l'appli Windows et Mac et publie une nouvelle version dans *Releases* (5 à 10 minutes, voir l'onglet **Actions**).

Le code est rangé par rôle :

| Fichier | Rôle |
|---|---|
| `lancer.py` | Démarre l'appli et ouvre la fenêtre |
| `app/ui/` | **L'interface** (HTML, `style.css` pour les couleurs, `app.js` pour les écrans) |
| `app/serveur.py` | Les fonctions que l'interface appelle (recherche, fiche, personnes…) |
| `app/rassembler.py` | Le moteur : fouiller, doublons, rangement |
| `app/analyse.py` | Lecture des dates, GPS, vidéos |
| `app/visages.py` | Reconnaissance des visages |
| `app/lieux.py` | GPS → « Ville, Pays » |
| `app/catalogue.py` | La base de données (`.triphotos/catalogue.db` dans la photothèque) |

**Tester sur votre ordinateur** (avec Python 3.12) :
```
pip install -r requirements.txt
python lancer.py
```
(`python lancer.py --navigateur` ouvre l'appli dans le navigateur au lieu d'une fenêtre.)
