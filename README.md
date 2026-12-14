# Tri Photos

Rassemble **toutes** vos photos et vidéos éparpillées (ordinateur, disques externes, clés USB, WhatsApp, exports Google Photos / Facebook / Instagram / iCloud) dans **une seule photothèque**, triée **par date, par lieu et par personne**, **sans aucun doublon**, puis vous permet de **retrouver** n'importe quelle photo en tapant par exemple « Léa à Marseille en 2024 ».

Fonctionne sur **Windows** et **Mac**, en clair ou en sombre selon le thème de l'ordinateur.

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

### Mises à jour

Plus besoin de retélécharger : quand une nouvelle version sort, un bouton bleu **« Nouvelle version »** apparaît en bas du menu. Un clic sur **Mettre à jour** : l'appli télécharge la nouvelle version, vérifie qu'elle est intacte, se remplace et se rouvre toute seule.
Vous pouvez aussi cliquer sur **« Rechercher une mise à jour »** en bas du menu.

**Rien n'est perdu** : la photothèque, les tris, les noms des personnes et les réglages sont rangés en dehors de l'appli ; seule l'appli est remplacée.

- **Mac** : la mise à jour automatique marche quand l'appli est dans le dossier *Applications* (sinon un bouton ouvre la page de téléchargement). Sur un Mac à puce Apple qui utilise la version Intel, si la version Apple Silicon n'est pas encore prête, la version Intel est proposée.
- Si une nouvelle version est encore en préparation pour votre ordinateur, l'appli le dit (« arrive bientôt »).
- Si quelque chose se passe mal pendant la mise à jour, l'ancienne version est remise en place.

## 🖼️ Ce que fait l'appli

| Écran | À quoi il sert |
|---|---|
| **Rassembler** | Cochez où chercher (Images, Téléchargements, Bureau, disques, clés USB…), cliquez **Analyser** : vous voyez le bilan (fichiers trouvés, doublons, place libérée) **sans que rien ne bouge**. Puis **Rassembler** range tout. |
| **Photothèque** | Toutes vos photos et vidéos, jour par jour, avec les lieux. **Barre du temps à droite** : une règle de petits traits avec les années ; une bulle bleue indique le mois où vous êtes et les traits font un petit arrondi bleu autour du bouton. Cliquez ou glissez dessus pour sauter directement à un moment (au survol, une bulle blanche montre le mois visé). Cochez des photos (ou une journée entière, Maj+clic pour une plage) pour les mettre à la corbeille ou les marquer « gardées » d'un coup. |
| **Rechercher** | Tapez « Léa à Marseille en 2024 », « vidéos de juillet », « Rome »… Chaque photo a sa **fiche** : quand, où, qui, où elle est rangée, d'où elle venait et quelles copies ont été retirées. |
| **Personnes** | Les visages reconnus. Donnez-leur un nom (« Qui est-ce ? ») ; deux visages avec le même nom sont réunis. |
| **Lieux** | La carte du monde de vos photos. |
| **Doublons** | Les doublons repérés (photos **et vidéos**), les rafales à trier (la plus nette est signalée, un bouton la garde partout d'un coup), et le bouton pour libérer la place. |
| **Nettoyer** | Ce que vous voudrez sûrement supprimer : **photos floues**, **trop sombres**, **captures d'écran**, **images reçues par WhatsApp**, **vidéos de moins de 2 secondes**, et **les plus gros fichiers**. Tout passe par la corbeille. |
| **Trier** | Les photos et vidéos une par une, en grand : **Garder** (→) ou **Supprimer** (←). Vous hésitez ? **Passer** (↓) : elle reviendra plus tard. **Annuler** (Ctrl+Z) revient en arrière. Les vidéos se lisent directement (vitesse ×2 possible). |
| **Corbeille** | Ce que vous avez supprimé (Trier, Nettoyer, Photothèque). **Récupérer** remet le fichier à sa place ; **Vider la corbeille** l'efface pour de bon, après un compte à rebours de 5 secondes pour vous laisser réfléchir. |

### Comment c'est rangé

```
Photothèque/
  2024/
    07 Juillet - Marseille, France/
      IMG_7001.JPG
      IMG_7001.MOV    ← la Live Photo reste à côté de sa photo
      DSC_0001.JPG
      DSC_0001.NEF    ← le RAW aussi
    08 Août - Rome, Italie/
  Personnes/
    Léa/              ← liens vers ses photos (aucune place en plus)
  Doublons/           ← seulement en mode « déplacer »
  Corbeille/          ← ce que vous avez supprimé dans « Trier », récupérable
  Où sont mes fichiers.csv   ← la liste complète, à ouvrir dans Excel ou Numbers
```

### Doublons : comment ça marche

- **Identiques** : même contenu exact, même si le nom est différent.
- **Copies réduites** : la même photo ou **vidéo** renvoyée par WhatsApp ou e-mail (plus petite, recompressée).
- **La meilleure version est gardée** : la plus grande, avec la date et la position GPS.
- **Rien n'est effacé sans vous** : avec « Ne rien effacer » (par défaut), vos fichiers d'origine restent en place et tout est **copié**. Sinon, les fichiers sont **déplacés** et les doublons vont dans le dossier « Doublons », que vous videz depuis l'écran Doublons quand vous voulez.
- **Rafales** (option) : les photos prises à la suite, presque identiques ; vous choisissez la meilleure (la plus nette est signalée).
- **Live Photos (iPhone) et RAW + JPEG** : ce ne sont pas des doublons. La petite vidéo d'une Live Photo et le fichier RAW sont des « compagnons » : ils sont rangés à côté de leur photo et la suivent (corbeille comprise).

### Rangement sûr

- Avant de commencer, l'appli **vérifie qu'il y a assez de place** sur le disque de la photothèque (avec 500 Mo de marge).
- **Chaque copie est relue et comparée à l'original** avant que quoi que ce soit soit effacé. Si une copie est abîmée (clé USB défaillante, disque débranché…), l'original reste en place et le fichier apparaît dans le bilan de fin.

### Quand ça bloque ou que c'est lent : l'appli se débrouille

- **Un fichier qui ne se lit pas** (abîmé, sur un disque qui ne répond plus…) est laissé de côté au bout de 2 minutes : l'analyse continue. Il est quand même rangé (sans aperçu) et réessayé une fois à l'analyse suivante. Pendant l'attente, la fenêtre de progression dit lequel et combien de temps il reste avant de passer à la suite.
- **Un disque ou un dossier réseau qui ne répond plus** est mis de côté pour cette fois ; ce qui a déjà été lu est gardé.
- **Une copie qui n'avance plus** pendant le rangement est abandonnée : l'original reste à sa place, rien n'est perdu.
- **Fichiers restés dans le nuage** (OneDrive « à la demande », iCloud « optimiser le stockage ») : ils ne sont pas téléchargés sans vous le demander. Le bilan les compte et propose « Les télécharger et les analyser aussi ».
- **Temps restant** affiché pendant l'analyse et le rangement, et **pas de mise en veille** de l'ordinateur tant que l'appli travaille.
- **Conseil** si un emplacement est beaucoup plus lent que les autres (disque réseau, vieille clé USB…).
- **« Copier le rapport »** (en bas du menu, ou dans la fenêtre de progression) : un résumé à coller dans un message pour comprendre un problème à distance (ordinateur, durée de chaque étape, fichiers les plus lents, erreurs). Il ne contient pas vos photos ni les chemins complets de vos dossiers ; rien n'est envoyé tout seul.

### Exports Google Photos, Facebook, Instagram

Dans ces exports, la date et le lieu de beaucoup de photos ne sont plus dans la photo mais dans des fichiers `.json` à côté. Ajoutez simplement le dossier de l'export dans « Rassembler » : l'appli lit ces `.json` et remet chaque photo à la bonne date et au bon endroit.

### Vie privée

Tout se fait **sur votre ordinateur** : reconnaissance des visages, et nom des lieux (une liste de 130 000 villes du monde est intégrée à l'appli, données [GeoNames](https://www.geonames.org) CC-BY 4.0). Seuls les fonds de la carte de l'écran Lieux viennent d'Internet (OpenStreetMap), et l'appli regarde sur GitHub s'il existe une nouvelle version (sans rien envoyer).

## 🛠️ Améliorer l'appli

Chaque modification envoyée sur la branche `main` **refabrique automatiquement** l'appli Windows et Mac et publie une nouvelle version dans *Releases* (5 à 10 minutes, voir l'onglet **Actions**).

Le code est rangé par rôle :

| Fichier | Rôle |
|---|---|
| `lancer.py` | Démarre l'appli et ouvre la fenêtre |
| `app/ui/` | **L'interface** (HTML, `style.css` pour les couleurs, `app.js` pour les écrans) |
| `app/serveur.py` | Les fonctions que l'interface appelle (recherche, fiche, personnes…) |
| `app/rassembler.py` | Le moteur : fouiller, doublons, rangement |
| `app/gardien.py` | Surveille les longues tâches : fichiers bloqués, anti-veille, nuage, temps restant, journal |
| `app/rapport.py` | Le rapport « Copier le rapport » |
| `app/analyse.py` | Lecture des dates, GPS, vidéos, RAW, netteté, captures d'écran |
| `app/exports.py` | Dates et lieux des exports Google Photos / Facebook / Instagram |
| `app/visages.py` | Reconnaissance des visages |
| `app/lieux.py` | GPS → « Ville, Pays », sans Internet (`app/donnees/`, refaites avec `outils/preparer_villes.py`) |
| `app/corbeille.py` | Corbeille : mettre de côté, récupérer, supprimer définitivement |
| `app/catalogue.py` | La base de données (`.triphotos/catalogue.db` dans la photothèque) |
| `app/maj.py` | Mises à jour automatiques (dernière version publiée dans *Releases*) |

**Tester sur votre ordinateur** (avec Python 3.12) :
```
pip install -r requirements.txt
python lancer.py
```
(`python lancer.py --navigateur` ouvre l'appli dans le navigateur au lieu d'une fenêtre.)
