# Tri Photos — notes pour Claude

- App de bureau Python/Tkinter, un seul fichier : `tri_photos.py` (UI en français, garder le français partout).
- `.github/workflows/fabriquer.yml` : chaque push sur `main` construit avec PyInstaller le `.exe` Windows et le `.app` Mac (Apple Silicon + Intel), puis publie une Release `v1.<run_number>`. `_version.py` est généré par la CI (ne pas le committer).
- Dépendances : `requirements.txt` (pillow, pillow-heif, certifi). Toute nouvelle dépendance doit y être ajoutée ; si PyInstaller ne la trouve pas, ajouter `--collect-all <module>` dans les deux étapes de fabrication.
- Rester multiplateforme : `pathlib`, pas de commandes système, noms de dossiers nettoyés par `nettoyer()`.
- Test rapide sans fenêtre : `python tri_photos.py SOURCE DEST --simulation --sans-lieu`.
- Le géocodage utilise Nominatim (OpenStreetMap) : max 1 requête/s, User-Agent générique, cache dans `~/.tri_photos_lieux.json`.
