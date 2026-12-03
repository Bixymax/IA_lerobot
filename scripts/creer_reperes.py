"""
Crée les images de repère de recadrage.py à partir des datasets d'entraînement (cache LeRobot).

Pour chaque référence : médiane de la 1re image des épisodes d'une série où les caméras n'ont pas
(ou peu) bougé. La médiane efface la pièce visée, il reste la table et le robot au repos.

  ~/miniconda3/envs/lerobot/bin/python scripts/creer_reperes.py        (depuis la racine du projet)

Inutile au local : le résultat (reperes/) est enregistré dans le dépôt.
"""
import glob
import os
from pathlib import Path

import av
import cv2
import numpy as np
import pandas as pd

CACHE = Path(os.path.expanduser("~/.cache/huggingface/lerobot/Bixymax"))
SORTIE = Path(__file__).resolve().parent.parent / "reperes"
CAMERAS = ("side", "top", "angle45")
ECHANGE = "so101_masque_echange_toutes_formes"      # triangle 0-99, rond 100-199,
POUBELLE = "so101_masque_poubelle_complet"          # étoile 200-299, hexagone 300-399
REFERENCES = {                    # nom -> (dataset, premier épisode, dernier épisode + 1)
    "echange": (ECHANGE, 200, 346),    # étoile + 1re partie de l'hexagone (angle45 bouge ensuite)
    "triangle": (ECHANGE, 0, 100),
    "rond": (ECHANGE, 100, 200),
    "poubelle": (POUBELLE, 47, 233),   # série du 26/11
}


def premieres_images(dataset, camera, debut, fin):
    racine = CACHE / dataset
    fichiers = sorted(glob.glob(str(racine / "meta/episodes/*/*.parquet")))
    if not fichiers:
        raise SystemExit(f"Dataset absent du cache : {racine}")
    episodes = pd.concat([pd.read_parquet(f) for f in fichiers]).sort_values("episode_index")
    episodes = episodes[(episodes.episode_index >= debut) & (episodes.episode_index < fin)]
    cle = f"observation.images.{camera}"
    videos, images = {}, []
    for _, e in episodes.iterrows():
        chemin = str(racine / f"videos/{cle}/chunk-{int(e[f'videos/{cle}/chunk_index']):03d}"
                              f"/file-{int(e[f'videos/{cle}/file_index']):03d}.mp4")
        if chemin not in videos:
            videos[chemin] = av.open(chemin)
        video = videos[chemin]
        flux = video.streams.video[0]
        t = e[f"videos/{cle}/from_timestamp"]
        video.seek(int(max(t - 0.002, 0) / flux.time_base), stream=flux)
        for image in video.decode(flux):
            if image.time >= t - 0.01:
                images.append(image.to_ndarray(format="bgr24"))
                break
    for video in videos.values():
        video.close()
    return images


def main():
    for nom, (dataset, debut, fin) in REFERENCES.items():
        (SORTIE / nom).mkdir(parents=True, exist_ok=True)
        for camera in CAMERAS:
            images = premieres_images(dataset, camera, debut, fin)
            mediane = np.median(np.stack(images), axis=0).astype(np.uint8)
            cv2.imwrite(str(SORTIE / nom / f"{camera}.png"), mediane)
            print(f"{nom:9} {camera:8} {len(images)} épisodes", flush=True)


if __name__ == "__main__":
    main()
