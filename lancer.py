#!/usr/bin/env python3
"""Point d'entrée de Tri Photos : démarre le moteur et ouvre la fenêtre."""
import os
import sys
import threading
import time
import webbrowser

from app import gardien

gardien.brancher_journal()  # appli sans console : les messages et erreurs vont dans le journal (rapport)

from app import maj  # noqa: E402
from app.serveur import JETON, Api, creer_serveur  # noqa: E402


def theme_sombre():
    """Vrai si l'ordinateur est en mode sombre (pour que la fenêtre ne s'ouvre pas en blanc)."""
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        if sys.platform == "darwin":
            import subprocess
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True, timeout=3)
            return r.stdout.strip().lower() == "dark"
    except Exception:
        pass
    return False


def main():
    o = gardien.ordinateur()
    gardien.noter(f"Démarrage : Tri Photos {o['version']}, {o['systeme']}, {o['puce']}, {o['coeurs']} cœurs")
    maj.nettoyer_ancienne()  # efface l'ancienne version laissée par la dernière mise à jour
    api = Api()
    api.maj.verifier_en_fond()  # nouvelle version disponible ? (sans bloquer le démarrage)
    serveur = creer_serveur(api)
    url = f"http://127.0.0.1:{serveur.server_address[1]}/?t={JETON}"
    threading.Thread(target=serveur.serve_forever, daemon=True).start()

    if "--navigateur" not in sys.argv:
        try:
            import webview
            fond = "#0F141B" if theme_sombre() else "#F6F7F9"  # mêmes couleurs que --fond dans style.css
            api.fenetre = webview.create_window("Tri Photos", url, width=1280, height=840, min_size=(1000, 680),
                                                background_color=fond)

            def quitter():  # après une mise à jour : on ferme la fenêtre, la nouvelle version s'ouvre
                try:
                    api.fenetre.destroy()
                except Exception:
                    pass
                time.sleep(2)
                os._exit(0)
            api._quitter = quitter
            webview.start()
            return
        except Exception as e:  # pas de fenêtre possible : on ouvre le navigateur
            print("Fenêtre indisponible, ouverture dans le navigateur :", e)
    print("Tri Photos :", url)
    webbrowser.open(url)
    # mode navigateur : le programme s'arrête quand l'onglet est fermé depuis 2 minutes
    try:
        while time.time() - api.dernier_signe < 120:
            time.sleep(5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
