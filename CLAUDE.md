# Tri Photos — notes pour Claude

- Appli de bureau : moteur Python + interface HTML/CSS/JS servie par un petit serveur local (`127.0.0.1`, jeton aléatoire) et affichée dans une fenêtre **pywebview** (repli : navigateur, `--navigateur`). Tout en **français** (UI, code, messages).
- Entrée : `lancer.py`. Interface : `app/ui/` (`index.html`, `style.css` avec les couleurs en variables, `app.js` = une fonction `vue_<écran>` par écran). L'UI appelle `POST /api/<méthode>` → méthode de la classe `Api` dans `app/serveur.py` (arguments JSON nommés). Images : `/mini/<id>` et `/visage/<id>` (avec `?t=jeton`).
- Moteur : `app/rassembler.py` (`Moteur` : `compter`, `analyser` = fouiller + analyser + doublons + lieux + visages, sans rien déplacer ; `ranger` = copier/déplacer dans la photothèque, albums `Personnes/` en liens physiques, `Où sont mes fichiers.csv`). Tâches en arrière-plan, progression dans `Moteur.etat` (l'UI interroge `etat` toutes les 0,7 s).
- Catalogue SQLite : `<photothèque>/.triphotos/catalogue.db` (+ miniatures). Tables `medias` (statut `nouveau|garde|doublon`, `meilleur_id`, `raison identique|reduite|rafale`, `rafale`), `visages`, `personnes`. Réglages utilisateur : `config.DATA_DIR/reglages.json`.
- Doublons : sha1 (seulement si même taille) puis dhash 64 bits ≤ 4 (tiroirs 5×13 bits) avec mêmes proportions ; deux photos avec dates EXIF différentes = rafale, pas doublon.
- Visages : OpenCV YuNet + SFace (`modeles/*.onnx`, téléchargés par la CI ; sinon au premier usage dans `DATA_DIR/modeles`). Regroupement glouton par similarité cosinus ≥ 0.40.
- Lieux : Nominatim, 1 requête/s, User-Agent générique, cache `DATA_DIR/lieux.json`. Carte : Leaflet (`app/ui/vendor/leaflet`) + tuiles OpenStreetMap.
- CI `.github/workflows/fabriquer.yml` : chaque push sur `main` → PyInstaller (`--add-data app/ui`, `--add-data modeles`, `--collect-all pillow_heif webview`) → Release `v2.<run_number>`. `_version.py` généré par la CI. Nouvelle dépendance → `requirements.txt` (+ `--collect-all` si besoin).
- Tester sans fenêtre : lancer `app.serveur.creer_serveur(Api())` dans un script et piloter l'UI avec Playwright, ou appeler directement les méthodes d'`Api`.
