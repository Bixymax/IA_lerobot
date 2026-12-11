# Démarrage d'une séance au local : installation complète des caméras

À suivre dans l'ordre, à chaque arrivée en classe. Une commande par ligne : **copier la ligne
entière**, sans `\`. Toutes les commandes se lancent depuis `~/projetIArobot`.

Compter environ 45 min. Les étapes 4 à 8 doivent être faites **dans la même lumière, sans toucher
aux caméras** entre-temps.

## 1. Matériel (avant d'allumer quoi que ce soit)

- [ ] Brancher les 3 caméras, les 2 bras (USB) et **les alimentations des deux bras**
- [ ] Câbles USB des caméras (surtout `side`) bien enfoncés, fixés au scotch
- [ ] **Pas de stores** : plaque blanche dressée côté fenêtre, éclairage artificiel. Ne plus y toucher de la séance. La lumière change : refaire le fond après environ 2 heures, de préférence travailler entre le début et le milieu d'après-midi
- [ ] Bras au repos, table vide

## 2. Terminal

```bash
cd ~/projetIArobot
conda activate lerobot
git branch --show-current
nvidia-smi
./setup_local.sh
```

- Une seule activation : l'invite doit afficher `(lerobot)`, **ni `(.venv)`, ni `(base)` en plus**.
- Branche attendue : `main`.
- `nvidia-smi` doit afficher la RTX 3050 Ti, sinon le modèle tournera à 2 img/s.
- `setup_local.sh` : corriger chaque ✗. Il affiche les index des caméras et les ports des bras.

Reporter les index et les ports dans `local.env`, puis le charger :

```bash
nano local.env
source local.env
```

À refaire (`source local.env`) dans **chaque** nouveau terminal.

Si l'on ne sait pas quel port est le leader : `lerobot-find-port` (débrancher puis rebrancher un
bras quand il le demande).

## 3. Recadrage (en premier)

```bash
pia-recadrage --cams side=$SIDE top=$TOP angle45=$ANGLE45
```

- Déplacer chaque caméra jusqu'à ce que les contours magenta se superposent à l'image : viser
  **OK** (écart ≤ 3 px) sur les trois.
- `s` : image d'entraînement en transparence. **Contrôle de couleur de `top`** : elle doit être
  grise comme l'image d'entraînement, **pas rose**. Rose : quitter (`q`) et relancer jusqu'à
  obtenir du gris (cause non trouvée, constaté le 26/11 ; noter combien d'essais il a fallu).
- `1` `2` `3` : une caméra en grand ; `0` : toutes ; `q` : quitter.
- Si les trois caméras sont « INCERTAIN » : les index sont sans doute inversés dans `local.env`.
- Ensuite : **scotcher les pieds et les câbles des caméras.**

Pour l'essai sur les triangles : `--ref triangle` (voir `prochaine_session.md`).

## 4. Réglages (exposition, balance des blancs)

```bash
pia-masquage reglages --cams side=$SIDE top=$TOP angle45=$ANGLE45 --out fonds/
```

Une fenêtre par caméra. Poser une feuille blanche sous le carré central : viser « blanc neutre »
(B ≈ G ≈ R, moins de 240). `s` sauver, `q` sauver et quitter. Retirer la feuille.

## 5. Fond (table vide, bras au repos)

```bash
pia-masquage capture --cams side=$SIDE top=$TOP angle45=$ANGLE45 --out fonds/
```

Personne dans le champ, aucune pièce, aucune main.

## 6. Calibration (coins de la nappe)

Seulement si une caméra a bougé depuis la dernière calibration (en pratique : presque toujours).

```bash
pia-calibration cliquer --cams top=$TOP side=$SIDE angle45=$ANGLE45
pia-calibration voir --cams top=$TOP side=$SIDE angle45=$ANGLE45
```

- `cliquer` : cliquer chaque coin demandé ; `n` si le point est invisible depuis cette caméra
  (le bleu n'est pas visible sur `side`), `z` annuler, `Entrée` finir. Écart moyen attendu : < 3 mm.
- `voir` : la grille et les croix rouges collent aux traits de la nappe sur les trois vues.

## 7. Contrôle du masquage

```bash
pia-masquage voir --cams side=$SIDE top=$TOP angle45=$ANGLE45
```

Poser quelques pièces : en bas, **toutes disparaissent, le bras reste**. Pas de « fantôme » pâle à la
place des pièces (sinon refaire l'étape 5).

## 8. Références des pièces conformes

Sauvegarder les anciennes, puis réapprendre les 4 formes dans la lumière du jour :

```bash
mkdir -p ~/sauvegardes_pia && cp fonds/references.json ~/sauvegardes_pia/references_$(date +%F_%H%M).json
rm fonds/references.json
pia-conformite apprendre --cam top=$TOP --forme triangle
pia-conformite apprendre --cam top=$TOP --forme rond
pia-conformite apprendre --cam top=$TOP --forme hexagone
pia-conformite apprendre --cam top=$TOP --forme etoile
```

Pour chaque forme : 1 à 4 pièces conformes **dans la zone rouge**, `espace` pour enregistrer,
déplacer les pièces, recommencer (10 à 15 positions réparties partout), `q` pour sauver.

Puis contrôler :

```bash
pia-conformite verifier --cam top=$TOP
```

Pièces conformes en vert, défectueuses en rouge ou orange.

## 9. Sauvegarde du jour

```bash
cp -r fonds ~/sauvegardes_pia/fonds_$(date +%F_%H%M)
```

## 10. Ensuite

- Tester un modèle : `manuel.md` (section « Tester le modèle »).
- Faire tourner la cellule : `essai_cellule.md`.
- Enregistrer des épisodes : `checklist_enregistrement.md` (section E et suivantes).

**Une caméra bouge en cours de séance** : refaire 3, puis 5 et 6 pour cette caméra (et 7).

## Si ça coince

| Symptôme | À faire |
|---|---|
| `pia-…: command not found` | `conda activate lerobot`, puis depuis le dépôt : `pip install -e . --no-deps --no-build-isolation` |
| `Caméra N introuvable` | index faux : `./setup_local.sh`, corriger `local.env`, `source local.env` |
| Image noire ou figée sur une caméra | câble USB (souvent `side`) : rebrancher, puis `./setup_local.sh` (l'index a pu changer) |
| `top` rose | relancer la commande jusqu'à obtenir du gris, le noter ; si c'est après l'étape 5, refaire 4 et 5 |
| `Missing motor IDs` | alimentation du bras coupée |
| Rien ne marche avec les commandes `pia-*` | revenir à l'ancienne version : `git switch recadrage-cameras`, puis `python cellule.py …` etc. |
