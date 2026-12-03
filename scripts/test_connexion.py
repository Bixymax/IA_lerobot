"""Test de la liaison TCP avec le robot : affiche ce qui arrive et ne répond RIEN.

    python scripts/test_connexion.py                          # PC = serveur, en attente du robot
    python scripts/test_connexion.py --vers 192.168.0.10      # joue le client, depuis un autre PC
"""
import argparse
import socket


def serveur(port):
    with socket.create_server(("0.0.0.0", port), reuse_port=False) as s:
        print(f"En attente sur le port {port} (Ctrl+C pour quitter)", flush=True)
        while True:
            client, (ip, _) = s.accept()
            with client:
                print(f"CONNECTÉ : {ip}", flush=True)
                try:
                    while donnees := client.recv(1024):
                        print(f"  reçu : {donnees!r}", flush=True)
                except OSError as e:
                    print(f"  erreur : {e}")
                print(f"Déconnecté : {ip}", flush=True)


def client(ip, port):
    with socket.create_connection((ip, port), timeout=5) as s:
        s.sendall(b"TEST@")
        print(f"OK : connecté à {ip}:{port}, « TEST@ » envoyé")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vers", help="IP du serveur à joindre (mode client)")
    ap.add_argument("--port", type=int, default=5000)
    a = ap.parse_args()
    try:
        client(a.vers, a.port) if a.vers else serveur(a.port)
    except KeyboardInterrupt:
        print()
    except OSError as e:
        raise SystemExit(f"ÉCHEC : {e}")
