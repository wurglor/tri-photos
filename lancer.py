#!/usr/bin/env python3
"""Point d'entrée de Tri Photos : démarre le moteur et ouvre la fenêtre."""
import sys
import threading
import webbrowser

from app.serveur import JETON, Api, creer_serveur


def main():
    api = Api()
    serveur = creer_serveur(api)
    url = f"http://127.0.0.1:{serveur.server_address[1]}/?t={JETON}"
    threading.Thread(target=serveur.serve_forever, daemon=True).start()

    if "--navigateur" not in sys.argv:
        try:
            import webview
            api.fenetre = webview.create_window("Tri Photos", url, width=1280, height=840, min_size=(1000, 680))
            webview.start()
            return
        except Exception as e:  # pas de fenêtre possible : on ouvre le navigateur
            print("Fenêtre indisponible, ouverture dans le navigateur :", e)
    print("Tri Photos :", url)
    webbrowser.open(url)
    # mode navigateur : le programme s'arrête quand l'onglet est fermé depuis 2 minutes
    import time
    try:
        while time.time() - api.dernier_signe < 120:
            time.sleep(5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
