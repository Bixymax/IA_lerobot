# Manuel d'intégration - Cellule de conditionnement P-IA

Dec 13, 2026 · @Maxime Bourguignon @Nicolas Bonafede

## Page de garde

| Champ | Contenu |
| --- | --- |
| Titre | Manuel d'intégration - Cellule de conditionnement P-IA |
| Membres | Maxime Bourguignon, Nicolas Bonafede |
| Dates | Décembre 2026 |
| Dépôt Git | [github.com/Bixymax/IA\_lerobot](https://github.com/Bixymax/IA_lerobot) |
| Équipe P-Robo partenaire | Baptiste Plusquin, Philip Schmetz, Dalyan Virzi |

## 1. Set up

La cellule trie des pièces avec un bras SO-101. Les pièces conformes vont dans la zone d'échange, les défectueuses à la poubelle. Un robot Stäubli (P-Robo) reprend ensuite les pièces conformes.

Ce manuel permet de monter la cellule, de l'installer, de la calibrer et de la lancer. Suivez les sections dans l'ordre la première fois.

> **Sécurité.** Le bras SO-101 bouge seul. La cellule ne détecte pas les personnes : gardez les mains hors de sa portée. Les deux robots ne doivent jamais être ensemble dans la zone d'échange. L'arrêt d'urgence du SO-101 est la coupure de son alimentation ; le bras retombe alors.

### 1.1 Matériel nécessaire

| Élément | Référence | Quantité | Rôle |
| --- | --- | --- | --- |
| Bras follower | SO-101 (moteurs Feetech) | 1 | trie les pièces |
| Bras leader | SO-101 | 1 | téléopération et enregistrement, pas en production |
| Alimentation de bras et câble USB | fournis avec chaque bras | 2 de chaque | énergie et commande |
| Caméra | Logitech C310 HD | 3 | `top`, `side`, `angle45` |
| Statif | Manfrotto | 2 | porter `top` et `angle45` |
| Profilé aluminium et colliers | - | 1 | avancer `top` au-dessus de la table |
| Bloc métallique | - | 1 | support de `side` |
| Serre-joints | - | selon besoin | fixer le bras et les statifs |
| Plaque blanche à trois rectangles | posée sur la table | 1 | zones de travail |
| Plaque blanche dressée | - | 1 | couper la lumière de la fenêtre |
| Bloc-notes | - | 1 | cacher la lumière du Stäubli |
| PC | Ubuntu 26.04, GPU NVIDIA (RTX 3050 Ti) | 1 | vision, modèles et communication |
| Pièces | étoile, cercle, triangle, hexagone | conformes et défectueuses | production et réglages |
| Robot d'assemblage | Stäubli (P-Robo) | 1 | reprend les pièces |
| Petit matériel | ruban adhésif, règle, feuille blanche, feutre | - | repères et réglages |

Une pièce conforme a une couleur et une taille précises :

| Forme | Couleur | Taille nominale indicative |
| --- | --- | --- |
| Étoile | verte | 28 mm |
| Hexagone | jaune | 25 mm |
| Triangle | rouge | 28 mm |
| Cercle | orange | 30 mm |

### 1.2 Les zones

| Zone | Rectangle | Dimensions | Rôle | Disposition des pièces |
| --- | --- | --- | --- | --- |
| Alimentation | rouge | 148 × 210 mm | arrivée des pièces | positions libres, à plat, sans se toucher |
| Poubelle | vert | 210 × 148 mm | pièces défectueuses | en vrac ; à vider de temps en temps |
| Échange | bleu | 148 × 210 mm | reprise par le Stäubli | une seule pièce à la fois, posée par le bras |

Évitez d'aligner deux pièces dans l'axe de la caméra `side` : le masquage échoue et le bras va chercher entre les deux.

![Vue de dessus de la cellule avec les zones nommées](images/table_annotee.jpg)

*Figure 1 - Cellule vue de dessus : les trois zones, le SO-101 et la caméra `side`.*

![Plan coté des zones](images/plan_zones.png)

*Figure 2 - Plan coté des zones et repère envoyé au Stäubli (schéma, pas à l'échelle pour le bras et la caméra).*

Pour retracer les zones sur une nouvelle plaque :

1. Tracez les trois rectangles avec les cotes de la figure 2.
2. Mesurez chaque côté à la règle. *Résultat attendu : écart de 1 mm au maximum.*
3. Si une cote change, reportez-la dans `fonds/points_table.json` (section 3.3).

### 1.3 Position du bras

Le follower est fixé au bord de la table, en face du rectangle vert. Le Stäubli est de l'autre côté de la plaque. Le milieu du bras correspond au milieu de la longueure de la zone poubelle.

1. Posez la base du follower dans le trait noir tracé sur la plaque. *Résultat attendu : le trait suit le contour de la base.*
2. Serrez la base avec un serre-joint. *Résultat attendu : la base ne bouge pas quand on la pousse.*
3. Repliez le bras en position de repos, comme sur la figure 3.

![Position de repos et fixation du bras](images/bras_fixation.jpg)

*Figure 3 - Position de repos du SO-101, serre-joint et contour de la base.*

La position du bras au lancement du programme devient sa position de repos. Partez donc toujours bras replié.

La portée doit couvrir les trois rectangles. Vérifiez-la en téléopération (section 3.1) après tout déplacement de la base.

### 1.4 Position des caméras

| Caméra | Position | Hauteur et orientation | Doit voir |
| --- | --- | --- | --- |
| `top` | au-dessus de la table, sur profilé et statif | objectif à environ 735 mm, vers le bas | les trois rectangles en entier |
| `side` | au bout de la zone d'échange, sur le bloc métallique, repère au feutre | au ras de la table, horizontale, vers l'alimentation | la plaque et la plaque blanche dressée |
| `angle45` | côté alimentation et Stäubli, sur le second statif | oblique, vers le bas | les trois rectangles et le bras |

![Les trois caméras sur leur support](images/cameras_supports.jpg)

*Figure 4 - Les trois caméras sur leur support.*

![Position des caméras autour de la table](images/cameras_annotees.jpg)

*Figure 5 - Position des caméras autour des zones.*

![Images attendues des trois caméras](images/vues_attendues.jpg)

*Figure 6 - Images attendues (table vide, bras au repos). Comparez les vôtres avec celles-ci.*

Pour replacer une caméra, utilisez toujours la section 3.2 : elle compare l'image au pixel près.

### 1.5 Branchements

![Branchements de la cellule](images/branchements.png)

*Figure 7 - Branchements : USB, alimentations et réseau.*

1. Branchez l'alimentation de chaque bras. Ne les intervertissez pas : contrôlez la tension sur l'étiquette.
2. Branchez le câble USB de chaque bras au PC.
3. Branchez les trois caméras en USB. Enfoncez bien les prises et fixez les câbles au ruban adhésif.
4. Branchez le PC sur le secteur.
5. Connectez le PC au Wi-Fi.

L'ordre des ports USB n'a pas d'importance : les numéros sont relevés à chaque séance (section 3). Si l'image de `side` se fige (faux contact déjà vu), changez de port ou de câble.

## 2. Installer les outils

### 2.1 Prérequis

| Élément | Valeur |
| --- | --- |
| Système | Ubuntu 26.04 |
| Carte graphique | NVIDIA avec pilote installé |
| Python | 3.12 (installé avec conda) |
| Droits | un compte avec `sudo` |
| Réseau | Internet pendant l'installation |
| Accès | aucun compte : le dépôt Git et les modèles sont publics |

Un compte Hugging Face n'est utile que pour enregistrer de nouvelles données. Le serveur GPU de l'école n'est utile que pour entraîner un modèle (documentation technique, section 5.3).

1. Installez les paquets du système.

```bash
sudo apt update
sudo apt install git wget v4l-utils v4l2loopback-dkms v4l2loopback-utils
```

2. Installez le pilote NVIDIA, puis redémarrez.

```bash
sudo ubuntu-drivers install
sudo reboot
```

3. Vérifiez la carte graphique. *Résultat attendu : le tableau affiche la carte NVIDIA.*

```bash
nvidia-smi
```

4. Installez Miniconda, acceptez les réponses proposées, puis fermez et rouvrez le terminal.

```bash
wget https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh
bash Miniconda3-latest-Linux-x86_64.sh
```

Si *Secure Boot* est activé, Ubuntu demande un mot de passe MOK à l'installation de `v4l2loopback`. Au redémarrage, choisissez *Enroll MOK* et saisissez ce mot de passe.

### 2.2 Récupérer le code et les modèles

1. Récupérez le code de la cellule.

```bash
git clone https://github.com/Bixymax/IA_lerobot.git ~/projetIArobot
```

2. Récupérez LeRobot dans la version utilisée par le projet.

```bash
git clone https://github.com/huggingface/lerobot.git ~/lerobot
cd ~/lerobot
git checkout b5683b6591989597591cee2412633d9afae61426
```

3. Appliquez la modification faite à LeRobot pour ce projet : elle laisse plus de temps aux caméras pour fournir leurs images. Sans elle, l'installation diffère de celle que nous avons testée. *Résultat attendu : aucun message.*

```bash
git apply ~/projetIArobot/scripts/lerobot_cameras.patch
```

Les deux modèles sont sur Hugging Face. Ils sont rangés automatiquement dans `~/.cache/huggingface/hub`, il n'y a aucun fichier à déplacer.

| Modèle | Nom |
| --- | --- |
| « échange » | `Bixymax/act_so101_masque_echange_toutes_formes` |
| « poubelle » | `Bixymax/act_so101_masque_poubelle_complet` |

### 2.3 Installer l'environnement

1. Créez l'environnement `lerobot`. Si conda demande d'accepter des conditions, lancez la commande qu'il affiche, puis recommencez.

```bash
conda create -n lerobot python=3.12 -y
conda activate lerobot
conda install ffmpeg -c conda-forge -y
```

2. Installez LeRobot. *Résultat attendu : la dernière ligne commence par `Successfully installed`.*

```bash
cd ~/lerobot
pip install -e ".[core_scripts,feetech]"
```

3. Installez le code de la cellule.

```bash
cd ~/projetIArobot
pip install -r requirements.txt pyvirtualcam
pip install -e . --no-deps --no-build-isolation
```

4. Copiez la calibration des deux bras utilisée à l'enregistrement.

```bash
C=~/.cache/huggingface/lerobot/calibration
mkdir -p $C/robots/so_follower $C/teleoperators/so_leader
cp calibration/my_awesome_follower_arm.json $C/robots/so_follower/
cp calibration/my_awesome_leader_arm.json $C/teleoperators/so_leader/
```

5. Téléchargez les deux modèles.

```bash
hf download Bixymax/act_so101_masque_echange_toutes_formes
hf download Bixymax/act_so101_masque_poubelle_complet
```

Utilisez seulement l'environnement conda `lerobot`. N'activez pas de `.venv` par-dessus : les commandes ne seraient plus trouvées.

### 2.4 Vérifier l'installation

1. Vérifiez que le modèle peut utiliser la carte graphique. *Résultat attendu : `True`.*

```bash
python -c "import torch; print(torch.cuda.is_available())"
```

2. Lancez les tests du code, sans matériel. *Résultat attendu : `passed`, aucun `failed`.*

```bash
cd ~/projetIArobot
python -m pytest -q
```

3. Chargez les deux modèles. *Résultat attendu : `modèles chargés`.*

```bash
python -c "
from lerobot.policies.act.modeling_act import ACTPolicy
for nom in ('echange_toutes_formes', 'poubelle_complet'):
    ACTPolicy.from_pretrained('Bixymax/act_so101_masque_' + nom)
print('modèles chargés')"
```

4. Branchez les bras et les caméras, puis contrôlez le poste. *Résultat attendu : les trois caméras et les deux bras sont cochés en vert.*

```bash
./setup_local.sh
```

Sur un nouveau PC, les lignes `✗ fonds/…` sont normales : elles disparaissent après la section 3.3. La ligne `✗ token…` concerne le compte Hugging Face : elle ne gêne pas la production.

## 3. Calibrage

Toutes les commandes se lancent depuis `~/projetIArobot`, avec l'environnement `lerobot` actif.

À chaque nouveau terminal, chargez l'environnement et les numéros de la séance :

```bash
cd ~/projetIArobot
conda activate lerobot
source local.env
```

Le fichier `local.env` contient les numéros des caméras (`SIDE`, `TOP`, `ANGLE45`), les ports des bras (`PORT_FOLLOWER`, `PORT_LEADER`), la hauteur de `top` et l'épaisseur des pièces. Ces numéros changent à chaque branchement. Pour les relever :

1. Lancez `./setup_local.sh`. *Résultat attendu : la liste des caméras et des ports `/dev/ttyACM*`.*
2. Si vous ne savez pas quel port est le follower, lancez `lerobot-find-port` et suivez les messages.
3. Reportez les valeurs dans le fichier avec `nano local.env`, puis rechargez-le avec `source local.env`.

### 3.1 Calibrage du bras SO-101

**Quand le refaire :** bras démonté, moteur remplacé ou mouvements décalés. Sur un PC neuf, la copie de la section 2.3 suffit.

**Appliquer la calibration enregistrée** (bras neuf ou PC neuf) :

1. Lancez la commande du follower.

```bash
lerobot-calibrate --robot.type=so101_follower --robot.port=$PORT_FOLLOWER \
  --robot.id=my_awesome_follower_arm
```

2. Appuyez sur **Entrée** à la question posée. *Résultat attendu : la calibration du fichier est écrite dans les moteurs.*
3. Faites de même pour le leader.

```bash
lerobot-calibrate --teleop.type=so101_leader --teleop.port=$PORT_LEADER \
  --teleop.id=my_awesome_leader_arm
```

**Remplacer un moteur :**

1. Montez un moteur de même référence.
2. Redonnez leur numéro aux moteurs. À chaque message, branchez à la carte **uniquement** le moteur nommé, puis appuyez sur Entrée.

```bash
lerobot-setup-motors --robot.type=so101_follower --robot.port=$PORT_FOLLOWER
```

3. Rebranchez la chaîne des moteurs, puis faites un nouveau calibrage.

**Nouveau calibrage** :

1. Sauvegardez l'ancien fichier.

```bash
cp ~/.cache/huggingface/lerobot/calibration/robots/so_follower/*.json ~/
```

2. Lancez la commande `lerobot-calibrate` du follower ci-dessus.
3. Tapez **c** puis Entrée.
4. Placez chaque articulation au milieu de sa course, puis appuyez sur Entrée.
5. Déplacez chaque articulation d'une butée à l'autre, puis appuyez sur Entrée. *Résultat attendu : `Calibration saved to …`.*

**Vérifier** avec la téléopération. *Résultat attendu : le follower suit le leader et atteint les trois rectangles.*

```bash
lerobot-teleoperate \
  --robot.type=so101_follower --robot.port=$PORT_FOLLOWER \
  --robot.id=my_awesome_follower_arm \
  --teleop.type=so101_leader --teleop.port=$PORT_LEADER \
  --teleop.id=my_awesome_leader_arm
```

Les modèles ont appris avec la calibration d'origine. Après un nouveau calibrage, testez la prise des quatre formes. Si le bras vise à côté, refaites le calibrage avec la même position du milieu.

### 3.2 Remettre les caméras en place

**Quand le faire :** à l'arrivée au local et dès qu'une caméra a bougé. Un décalage d'une quinzaine de pixels suffit à faire rater la prise.

1. Videz la table et mettez le bras au repos.
2. Lancez l'outil de recadrage. Les caméras sont placées comme pendant l'enregistrement du triangle, la forme la plus difficile à prendre.

```bash
pia-recadrage --cams side=$SIDE top=$TOP angle45=$ANGLE45 --ref triangle
```

3. Déplacez chaque caméra jusqu'à superposer les contours magenta et l'image. Suivez la consigne affichée. *Résultat attendu : `OK` sur les trois caméras (écart de 3 px au maximum).*
4. Appuyez sur `s` pour comparer avec l'image d'origine. *Résultat attendu : les traits des rectangles se confondent.*
5. Vérifiez que l'image de `top` est grise, comme l'image d'origine. Si elle est rose, quittez avec `q` et relancez.
6. Appuyez sur `q` pour quitter.
7. Fixez les pieds et les câbles des caméras au ruban adhésif.

Touches : `1` `2` `3` affichent une caméra en grand, `0` les trois. Si les trois affichent `INCERTAIN`, les numéros sont sans doute inversés dans `local.env`.

### 3.3 Calibrage de la vision et des zones

Faites les étapes suivantes **dans la même heure et la même lumière**, sans toucher aux caméras. Comptez environ 45 minutes avec le recadrage. Il n'y a pas de stores au local : dressez la plaque blanche côté fenêtre et allumez l'éclairage.

1. Réglez les curseurs `exposition` et `balance K` de chaque fenêtre. Partez des valeurs du tableau ci-dessous, utilisées pendant le projet. Posez une feuille blanche au centre : le blanc doit être neutre et non saturé. Appuyez sur `s` puis `q`. *Résultat enregistré dans `fonds/reglages.json`.*

```bash
pia-masquage reglages --cams side=$SIDE top=$TOP angle45=$ANGLE45 --out fonds/
```

| Caméra | Exposition | Balance des blancs |
| --- | --- | --- |
| `side` | 86 | 2800 |
| `top` | 86 | 2705 |
| `angle45` | 86 | 2705 |

2. Retirez la feuille. Photographiez la table vide, bras au repos. *Résultat attendu : `fond enregistré` pour les trois caméras (`fonds/fond_*.png`).*

```bash
pia-masquage capture --cams side=$SIDE top=$TOP angle45=$ANGLE45 --out fonds/
```

3. Cliquez les coins demandés sur chaque image. Touches : `n` coin invisible, `z` annuler, Entrée terminer. *Résultat attendu : écart moyen inférieur à 3 mm (`fonds/calibration.json`).*

```bash
pia-calibration cliquer --cams top=$TOP side=$SIDE angle45=$ANGLE45
```

4. Contrôlez la calibration. *Résultat attendu : la grille colle aux traits de la plaque sur les trois images.*

```bash
pia-calibration voir --cams top=$TOP side=$SIDE angle45=$ANGLE45
```

5. Contrôlez l'effacement : posez quelques pièces. *Résultat attendu : en bas de la fenêtre, les pièces disparaissent et le bras reste.*

```bash
pia-masquage voir --cams side=$SIDE top=$TOP angle45=$ANGLE45
```

6. Archivez les anciennes références (rien à faire sur un PC neuf).

```bash
mkdir -p ~/sauvegardes_pia
mv fonds/references.json ~/sauvegardes_pia/references_$(date +%F_%H%M).json
```

7. Apprenez les quatre formes, une commande à la fois. Posez 1 à 4 pièces conformes dans le rectangle rouge, appuyez sur `espace`, déplacez-les et recommencez : 10 à 15 positions réparties dans tout le rectangle. Appuyez sur `q` pour sauver (`fonds/references.json`).

```bash
pia-conformite apprendre --cam top=$TOP --forme triangle
pia-conformite apprendre --cam top=$TOP --forme rond
pia-conformite apprendre --cam top=$TOP --forme hexagone
pia-conformite apprendre --cam top=$TOP --forme etoile
```

8. Vérifiez avec des pièces conformes et défectueuses. *Résultat attendu : conformes en vert, défectueuses en rouge ou orange.*

```bash
pia-conformite verifier --cam top=$TOP
```

9. Sauvegardez la calibration du jour.

```bash
cp -r fonds ~/sauvegardes_pia/fonds_$(date +%F_%H%M)
```

**Contrôler la position envoyée au Stäubli** (sans mouvement de robot) :

1. Posez une étoile conforme dans le rectangle bleu.
2. Dans un premier terminal, lancez la cellule en mode manuel.

```bash
pia-cellule --manuel --cams side=$SIDE top=$TOP angle45=$ANGLE45
```

3. Dans un second terminal, lancez le faux Stäubli.

```bash
python scripts/faux_staubli.py
```

4. Tapez `o` dans la cellule, puis `e` dans le faux Stäubli, puis `v` dans la cellule. *Résultat attendu : `envoyé : Etoile X=… Y=… RZ=…`.*
5. Mesurez à la règle depuis le coin bas gauche du rectangle bleu (figure 2). *Résultat attendu : écart de 5 mm au maximum.*
6. Tapez `d` puis `q` dans le faux Stäubli, et `q` dans la cellule.

**Modifier les zones.** Elles sont décrites en mm dans `fonds/points_table.json`. L'origine est le coin haut gauche du rectangle vert vu par `top`, x vers la droite, y vers le SO-101. Modifiez les points des rectangles, `zone_alimentation` et `zones_pieces`, puis refaites les étapes 3 à 8. Si la hauteur de `top` change, modifiez `HAUTEUR_CAMERA` dans `local.env`.

### 3.4 Quand refaire quel calibrage ?

| Situation | Calibrage à refaire |
| --- | --- |
| Nouvelle séance au local | 3.2 puis 3.3 |
| Une caméra a été déplacée | 3.2 puis 3.3 (étapes 2 à 5) |
| Une caméra a été remplacée | 3.2 puis 3.3 en entier |
| Le bras a été démonté ou un moteur remplacé | 3.1, puis test de prise |
| La base du bras a été déplacée | remettre dans le trait (1.3), puis 3.3 étape 2 |
| L'éclairage a changé, ou après environ 2 heures | 3.3 en entier |
| Le masquage laisse des traces pâles | 3.3 étape 2 |
| Les zones ont été retracées | modifier `points_table.json`, puis 3.3 étapes 2 à 8 |

## 4. Lancer le code

### 4.1 Check-list avant démarrage

- [ ] Plaque blanche dressée côté fenêtre, éclairage artificiel allumé.
- [ ] PC sur secteur, alimentations des bras branchées.
- [ ] Caméras fixées, câbles bien enfoncés.
- [ ] Recadrage, fond, calibration et références faits dans les deux dernières heures (section 3).
- [ ] `local.env` à jour et chargé avec `source local.env`.
- [ ] `./setup_local.sh` sans ligne `✗` (sauf le jeton Hugging Face, inutile en production).
- [ ] Bras replié en position de repos.
- [ ] Aucun programme `lerobot-…` en cours.
- [ ] Zone d'échange vide et Stäubli hors de la zone.
- [ ] Rectangle vert vidé.

Travaillez de préférence entre le début et le milieu de l'après-midi : la lumière y est plus stable.

### 4.2 Ordre de lancement

| Étape | Programme | Commande | Résultat attendu |
| --- | --- | --- | --- |
| 1 | contrôle du poste | `./setup_local.sh` | caméras, bras et fichiers en `✓` |
| 2 | cellule (vision, modèles et serveur) | `pia-cellule …` | `modèles chargés, bras prêt` |
| 3 | confirmation de l'opérateur | touche `o` | bandeau vert `LIBRE` |
| 4 | programme du Stäubli (P-Robo) | côté robot | `robot connecté` |

1. Préparez le terminal et contrôlez le poste. Cette commande charge aussi les caméras virtuelles.

```bash
cd ~/projetIArobot
conda activate lerobot
source local.env
./setup_local.sh
```

2. Lancez la cellule. **Le bras bougera seul.** N'oubliez pas `--pas-max 45` : sans lui, le bras est trop bridé.

```bash
pia-cellule --cams side=$SIDE top=$TOP angle45=$ANGLE45 --pas-max 45
```

*Résultat attendu :*

```text
[cellule] zone d'échange : 148 x 210 mm
[cellule] AUTOMATIQUE : le bras bougera seul (max_relative_target=45). …
[cellule] serveur TCP sur 0.0.0.0:5000 | caméras virtuelles : side -> /dev/video10, …
[cellule] modèles chargés, bras prêt
```

3. Vérifiez que le Stäubli est hors de la zone, puis appuyez sur `o`. *Résultat attendu : le bandeau passe au vert, `LIBRE`.*

Sans demande en cours, la cellule jette seule les pièces défectueuses, après un compte à rebours de 3 s. Ajoutez `--sans-tri-auto` pour l'empêcher.

4. Faites lancer le programme du Stäubli (section 4.3). *Résultat attendu : `robot connecté`.*
5. Laissez travailler la cellule. Pour chaque demande, elle affiche :

```text
reçu : GET-Query,Etoile@
départ dans 3 s (ESPACE = annuler)
modèle echange en cours (ESPACE = arrêt)
pièce déposée : fin du geste, retour au repos
envoyé : GET-Respond,Etoile,X,Y,RZ@
reçu : ACK-Done,Etoile@
envoyé : ACK-End@
```

Pendant que le Stäubli a la zone, le bandeau est rouge et le SO-101 reste immobile.

![Fenêtre de la cellule dans ses deux états courants](images/fenetres_etats.jpg)

*Figure 8 - Fenêtre de la cellule. À gauche, photo de l'écran en attente ; à droite, reconstitution de l'affichage quand le Stäubli a la zone. En haut : l'état et les touches. En dessous : les images vues par le modèle.*

| Touche (fenêtre, ou lettre puis Entrée dans le terminal) | Effet |
| --- | --- |
| ESPACE, ou Entrée seul dans le terminal | **arrêt du bras**, couple maintenu |
| `h` | après un arrêt : retour lent au repos (passage libre) |
| `g` | reprendre le mode automatique |
| `o` | confirmer que le Stäubli est hors de la zone |
| `v` | mesurer la pièce et envoyer les coordonnées |
| `n` | choisir une autre pièce (second essai) |
| `x` | répondre `NONE` (pas de pièce) |
| `r` | recommencer la détection |
| `p` | avec `--sans-tri-auto` : jeter une pièce défectueuse |
| `q` | quitter |

### 4.3 Connecter la partie robot (P-Robo)

Le PC est le **serveur**, le Stäubli est le **client**. Le serveur démarre donc en premier. La liaison se fait en Wi-Fi, en TCP, sur le port **5000**.

1. Relevez l'adresse IP du PC. Elle change d'une séance à l'autre.

```bash
hostname -I
```

2. Si le pare-feu est actif (`sudo ufw status`), ouvrez le port.

```bash
sudo ufw allow 5000/tcp
```

3. Faites saisir cette adresse et le port 5000 dans la configuration du socket `ProjetIA` du contrôleur Stäubli.
4. **Premier essai, mouvement du Stäubli désactivé** : lancez le serveur à coordonnées fictives.

```bash
pia-echange
```

5. Tapez `o`. Le robot envoie une demande, puis tapez `v`. Le robot répond par son accusé. *Résultat attendu :*

```text
[echange] … robot connecté
[echange] … reçu : GET-Query,Etoile@
[echange] … envoyé : GET-Respond,Etoile,130.5,46.2,30.0@
[echange] … reçu : ACK-Done,Etoile@
[echange] … envoyé : ACK-End@
```

6. Tapez `q`, puis lancez la cellule (section 4.2).

Sans robot, testez la liaison avec `python scripts/faux_staubli.py` dans un second terminal. Ne le lancez jamais pendant que le robot est connecté : la nouvelle connexion le remplace et la cellule se bloque.

Pour changer de port, ajoutez `--port` à la commande et changez aussi la valeur côté robot. Le format des messages et le repère des coordonnées sont décrits dans `docs/protocole_tcp.md`, le document commun avec P-Robo.

| Situation | Que fait la cellule | Que faire |
| --- | --- | --- |
| Bandeau `BLOQUE` | aucun mouvement, aucune réponse | vérifier que le Stäubli est hors de la zone, puis `o` |
| Message mal formé | ignoré et signalé | vérifier le programme du robot |
| Liaison perdue pendant la préparation | demande annulée | rétablir la liaison |
| Liaison perdue pendant que le Stäubli a la zone | bloquée | sortir le Stäubli, puis `o` |

### 4.4 Arrêter la pipeline

1. Attendez que le Stäubli ait quitté la zone (`ACK-End@` affiché).
2. Attendez que le bras soit au repos. S'il a été arrêté ailleurs, libérez le passage et appuyez sur `h`.
3. Appuyez sur `q`. *Résultat attendu : la fenêtre se ferme.* Si le Stäubli a la zone, il faut taper `q` deux fois.
4. Arrêtez le programme du robot (P-Robo).
5. Coupez l'alimentation des bras.

Si vous quittez avec le bras hors repos, les moteurs restent sous tension. Soutenez le bras avant de couper l'alimentation.

## 5. Maintenance et sécurité

### 5.1 Remplacer un élément cassé

| Élément | Action |
| --- | --- |
| Caméra | brancher la nouvelle, relever son numéro (3), puis 3.2 et 3.3 |
| Câble USB | remplacer, puis `./setup_local.sh` : le numéro a pu changer |
| Moteur du bras | 3.1, « Remplacer un moteur » |
| Pièce imprimée du bras | remonter, puis 3.1 |
| PC | refaire la section 2, puis la section 3 |
| Plaque à rectangles | retracer (1.2), puis 3.3 |
| Lampe ou fenêtre modifiée | 3.3 |

### 5.2 Modifier les distances et les réglages de sécurité

La cellule n'a pas de capteur de présence. Sa sécurité repose sur le dialogue avec le Stäubli et sur les réglages suivants. Ajoutez l'option à la commande `pia-cellule`.

| Réglage | Valeur par défaut | Comment le modifier | Effet |
| --- | --- | --- | --- |
| Mouvement maximal par commande | 10 (utiliser 45) | `--pas-max` | plus petit : bras plus bridé |
| Délai avant le départ du bras | 3 s | `--delai-lancement` | temps pour annuler avec ESPACE |
| Durée maximale d'un geste | 30 s | `--duree` | le bras revient au repos ensuite |
| Encombrement toléré de la zone d'échange | 0,02 (2 %) | `--seuil-encombrement` | plus petit : envoi plus prudent |
| Délai avant de répondre `NONE` | 5 s (0 : jamais) | `--delai-none` | temps pour trouver une pièce |
| Tri automatique | actif | `--sans-tri-auto` | le bras ne part plus sans demande |
| Arrêt si la cellule ne répond plus | 2 s | `delai_ping` dans `src/pia/robot/bras.py` | arrêt du bras |
| Zones de travail | figure 2 | `fonds/points_table.json` | positions lues par la vision |

Après une modification, testez avec `python scripts/faux_staubli.py`, une main sur l'alimentation du bras.

### 5.3 En cas de problème

| Symptôme ou message | À faire |
| --- | --- |
| `pia-…: command not found` | `conda activate lerobot`, puis refaire 2.3 étape 3 |
| `Caméra N introuvable` | `./setup_local.sh`, corriger `local.env`, `source local.env` |
| Image noire ou figée | rebrancher le câble, puis `./setup_local.sh` |
| `Impossible d'ouvrir la caméra virtuelle` | relancer `./setup_local.sh` (caméras virtuelles non chargées) |
| `Missing motor IDs` | brancher l'alimentation du bras |
| `le bras demande une calibration` | faire 3.1 |
| `Port 5000 indisponible` | fermer l'autre programme (`pia-echange` ou `pia-cellule`) |
| Image de `top` rose | relancer la commande ; si le fond est déjà fait, refaire 3.3 |
| Bras très lent ou saccadé | vérifier `nvidia-smi` et `--pas-max 45` |
| Le bras vise à côté de la pièce | refaire 3.2, puis 3.3 |
| Des pièces restent visibles ou pâles | refaire le fond (3.3 étape 2) |
| `quelque chose est dans la zone d'échange` | écarter l'objet ; si la zone est vide, refaire le fond |
| `pas de … dans la zone d'échange` | second essai automatique ; sinon `n`, ou `x` |
| `plusieurs pièces` | ne laisser qu'une pièce de cette forme dans la zone d'échange |
| `la pièce bouge` ou `orientation instable` | attendre, vérifier la lumière, puis `v` |

### 5.4 Documents et images

- `docs/protocole_tcp.md` : protocole commun avec P-Robo.
- `docs/demarrage.md` : mise en route d'une séance, en résumé.
- `docs/flux_masque.md` : caméras virtuelles et dépannage détaillé.
- Documentation technique P-IA : fonctionnement de la vision et des modèles.
- Images et vidéos des essais : [dossier Google Drive](https://drive.google.com/drive/folders/1Owc16hNTV3bKL1pMY5umuvNMBQlUr46q?usp=sharing).
