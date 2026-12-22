# Documentation technique - Cellule de conditionnement P-IA

Dec 11, 2026 · @Maxime Bourguignon @Nicolas Bonafede

## Page de garde

| Champ | Contenu |
| --- | --- |
| Titre | Documentation technique - Cellule de conditionnement P-IA |
| Membres | Maxime Bourguignon, Nicolas Bonafede |
| Dates | Décembre 2026 |
| Dépôt Git | [github.com/Bixymax/IA\_lerobot](https://github.com/Bixymax/IA_lerobot) |
| Équipe P-Robo partenaire | Baptiste Plusquin, Philip Schmetz, Dalyan Virzi|

## 1. Introduction

Nous avons une base, quatre plaquettes et quatre formes (étoile, cercle, triangle, hexagone). La fabrication des pièces est automatisée, mais le conditionnement et l'assemblage restent manuels et freinent la production. Le projet automatise ces deux étapes avec deux cellules.

- **P-IA (ce document)** : un bras SO-101 piloté par IA détecte, classe et trie les pièces de la zone d'alimentation. Les pièces conformes vont dans la zone d'échange, les défectueuses à la poubelle.
- **P-Robo** : un robot Stäubli reprend les pièces dans la zone d'échange et assemble le puzzle.

Les pièces arrivent à des positions aléatoires. Une pièce est défectueuse si sa taille ou sa couleur est anormale.

| Pièce conforme | Couleur | Taille nominale indicative |
| --- | --- | --- |
| Étoile | verte | 28 mm |
| Hexagone | jaune | 25 mm |
| Triangle | rouge | 28 mm |
| Cercle | orange | 30 mm |

### Comment juger si la cellule fonctionne


| Critère | Cible |
| --- | --- |
| Détection de la forme et de la conformité | aucune pièce défectueuse envoyée en zone d'échange |
| Prise et dépôt par le SO-101 | au moins 8 réussites sur 10, en 2 essais au maximum par pièce |
| Position transmise au Stäubli | erreur de 5 mm au maximum en X et en Y |
| Sécurité de la zone d'échange | jamais les deux robots ensemble dans la zone |
| Communication | cycle complet demande → coordonnées → accusé sans intervention sur le réseau |

## 2. Architecture globale du projet (IA + robot)

La chaîne compte trois zones. Le P-IA gère l'alimentation, le P-Robo l'assemblage, et la zone d'échange est la seule ressource partagée.

### 2.1 Vue d'ensemble de l'installation

![Table P-IA annotée vue du côté de l'alimentation](images/table_vue_annotee.jpg)

*Figure 1 - Table P-IA vue du côté de l'alimentation : alimentation (rouge), poubelle (verte), échange (bleu), SO-101, caméra `side` et bloc-notes qui cache la lumière du Stäubli.*

![Table P-IA vue depuis la caméra side](images/20261208_082057.jpg)

*Figure 2 - Table P-IA vue depuis la caméra `side` : le SO-101, les trois zones et la plaque blanche.*

![Installation vue du côté du SO-101](images/20261208_082131.jpg)

*Figure 3 - Installation vue du côté du SO-101 : zone d'assemblage et Stäubli de P-Robo, caméras `top` et `angle45`.*

![Table annotée staubli vue du côté de l'alimentation](images/staubli_annote.png)

*Figure 4 - Installation complète annotée : zones d'alimentation, poubelle, échange et assemblage, avec le SO-101 (P-IA) et le Stäubli (P-Robo).*


### 2.2 Répartition des tâches

| Tâche | Pôle | Matériel utilisé |
| --- | --- | --- |
| Détection des pièces | P-IA | caméra `top`, PC de la cellule |
| Classification (forme, conforme ou non) | P-IA | caméra `top`, PC |
| Tri des défectueuses vers la poubelle | P-IA | SO-101, 3 caméras |
| Dépôt d'une conforme en zone d'échange | P-IA | SO-101, 3 caméras |
| Mesure et envoi des coordonnées | P-IA | caméra `top`, liaison TCP/IP |
| Prise dans la zone d'échange | P-Robo | Stäubli |
| Assemblage du puzzle | P-Robo | Stäubli |

### 2.3 Fonctionnement de la pipeline

1. Le Stäubli demande une forme au PC P-IA.
2. La vision choisit une pièce conforme de cette forme dans l'alimentation.
3. Le logiciel efface les autres pièces des images vues par le modèle.
4. Le SO-101 dépose la pièce dans la zone d'échange et revient au repos.
5. La caméra `top` mesure la position et l'orientation de la pièce.
6. Le PC envoie les coordonnées au Stäubli ; la zone est alors à lui.
7. Le Stäubli prend la pièce, sort du plan de travail et accuse réception.
8. Le Stäubli place la forme dans sa plaquette.

Les pièces sont déposées à la demande, une seule à la fois : la zone d'échange n'a pas d'emplacements à gérer. Sans demande en cours, le SO-101 porte les pièces défectueuses à la poubelle.

![Ordinogramme du cycle de la cellule](images/ordinogramme_cycle.png)

*Figure 5 - Pipeline de bout en bout, P-IA et P-Robo.*

### 2.4 Communication entre le P-IA et le P-Robo

Le PC P-IA est le **serveur** et le contrôleur Stäubli le **client**. La liaison se fait en Wi-Fi, sans câble entre les deux, en TCP sur le port 5000. Les trames sont du texte ASCII : champs séparés par `,`, fin par `@`, sans retour à la ligne.

| Message | Sens | Format |
| --- | --- | --- |
| Demande | Robot → Vision | `GET-Query,Forme@` |
| Pièce disponible | Vision → Robot | `GET-Respond,Forme,X,Y,RZ@` |
| Pas de pièce | Vision → Robot | `GET-Respond,Forme,NONE@` |
| Prise réussie | Robot → Vision | `ACK-Done,Forme@` |
| Prise ratée | Robot → Vision | `ACK-NotDone,Forme@` |
| Fin de cycle | Vision → Robot | `ACK-End@` |

Les formes s'écrivent `Etoile`, `Cercle`, `Triangle`, `Hexagone`. X et Y sont en mm depuis le coin bas gauche de la zone d'échange vu par `top`. RZ est en degrés, sens horaire vu de dessus. La hauteur n'est pas transmise : elle est constante.

**Règle de sécurité.** Aucun message de verrou n'est nécessaire : la zone appartient au Stäubli entre l'envoi des coordonnées et son accusé. Le PC n'envoie les coordonnées que si le SO-101 est au repos, la zone dégagée et la mesure stable. Principe : message douteux, personne ne bouge.

| Anomalie | Comportement du serveur P-IA |
| --- | --- |
| Démarrage | bloqué jusqu'à ce que l'opérateur confirme la zone libre (touche `o`) |
| Trame inconnue ou mal formée | ignorée et signalée |
| Liaison perdue pendant la préparation | demande annulée |
| Liaison perdue quand le Stäubli a la zone | bloqué ; la reconnexion ne débloque pas |
| Accusé d'une autre forme, ou nouvelle demande sans accusé | bloqué |
| Échec d'envoi des coordonnées | bloqué |

Document commun de référence : docs/protocole_tcp.md, établi avec P-Robo d'après leur cahier des charges du 27/09/2026. Il a été utilisé sans aucun problème pendant tous nos essais, dont un cycle complet avec le Stäubli. Côté P-Robo, l'accusé n'est envoyé qu'une fois le Stäubli sorti du plan de travail P-IA. L'adresse IP du PC est variable (Wi-Fi) : relevez-la à chaque séance et saisissez-la côté robot, sur le port 5000.

## 3. Architecture de la partie IA

La cellule P-IA sépare deux rôles : le logiciel de vision **décide** quelle pièce déplacer et où, le modèle d'imitation **exécute** le geste.

### 3.1 Design physique

Trois zones sont tracées sur une plaque blanche, à portée du SO-101 fixé sur le côté de la table. Le matériel, les cotes et le montage pas à pas sont décrits dans le manuel d'intégration (section 1).

| Élément | Disposition | Raison |
| --- | --- | --- |
| Zone d'alimentation | rectangle rouge, 148 × 210 mm | pièces à positions aléatoires, à côté du bras |
| Zone poubelle | rectangle vert, 210 × 148 mm, au centre | à portée sans croiser la zone d'échange |
| Zone d'échange | rectangle bleu, 148 × 210 mm | du côté accessible au Stäubli ; la poubelle la sépare de l'alimentation |
| Caméra `top` | au-dessus, sur profilé aluminium et statif Manfrotto, objectif à environ 735 mm | mesure en mm des trois zones |
| Caméra `side` | au ras de la table, sur un bloc métallique au bout de la zone d'échange | donne la hauteur au modèle |
| Caméra `angle45` | oblique, sur le second statif | vue complémentaire quand le bras masque une pièce |
| Éclairage et fond | pas de stores aux fenêtres : une plaque blanche dressée côté fenêtre, éclairage artificiel | cache l'environnement et limite la lumière venant de la fenêtre ; des restes lumineux subsistent |


![Table P-IA annotée](images/table_annotee.jpg)

*Figure 6 - Cellule vue de dessus, zones et caméra latérale.*

![Position des trois caméras](images/cameras_annotees.jpg)

*Figure 7 - Position des trois caméras (`top`, `side`, `angle45`) autour des zones.*

![Images des trois caméras](images/vues_cameras.jpg)

*Figure 8 - Ce que voit chaque caméra (`top`, `side`, `angle45`).*

### 3.2 Architecture logicielle

Tout tourne sur le PC de la cellule (Ubuntu, GPU RTX 3050 Ti). Le serveur GPU de l'école sert uniquement à l'entraînement.

| Module (`src/pia/`) | Rôle | Reçoit | Produit |
| --- | --- | --- | --- |
| `vision/conformite.py` | forme, taille, couleur, verdict | images `top` | pièces classées |
| `vision/selection.py` | choix et verrouillage de la cible | pièces classées | cible sur les 3 caméras |
| `vision/masquage.py` | efface les autres pièces | images, fond, cible | images masquées |
| `vision/calibration.py` | pixels ↔ mm | clics sur la nappe | homographies |
| `vision/recadrage.py` | replacer les caméras, recalage logiciel | images de référence | décalage en pixels |
| `robot/bras.py` | exécute les modèles ACT, arrêt et repos | images masquées, ordres | commandes moteurs |
| `cellule/cellule.py` | enchaîne le cycle | demandes, détections | ordres au bras |
| `cellule/mesure_echange.py` | X, Y, RZ de la pièce déposée | images `top` | coordonnées |
| `cellule/echange_tcp.py` | serveur TCP et état de la zone | trames Stäubli | trames de réponse |

![Architecture logicielle et flux de données](images/architecture_logicielle.png)

*Figure 9 - Architecture logicielle et flux de données.*

### 3.3 Algorithmes choisis et justification

**Vision classique** (différence avec une photo de la table vide, mesures de contour, de taille en mm et de couleur Lab) plutôt qu'un détecteur de type YOLO :

- un défaut de taille subtil se mesure, mais se voit mal sur la seule apparence ;
- les références s'apprennent avec quelques pièces conformes, sans annoter un jeu de données ;
- chaque rejet s'explique par une mesure.

**Imitation learning avec ACT** (Action Chunking with Transformers, bibliothèque LeRobot) : le geste s'apprend par téléopération, sans programmer de trajectoire, et le modèle est assez léger pour le GPU du portable. SmolVLA a été envisagé, car il peut recevoir une instruction textuelle, mais il a été écarté : trop complexe à mettre en œuvre dans le temps du projet. ACT est plus simple à entraîner et assez léger pour le PC de la cellule. Le choix de la pièce, qu'une instruction aurait pu porter, est assuré par la vision et le masquage, avec un modèle par destination.

**Masquage des pièces** plutôt que réentraînement sur des scènes encombrées : le premier modèle, entraîné avec une seule pièce, visait « au milieu » quand il y en avait plusieurs.

## 4. Computer vision

La vision est entièrement classique (OpenCV) : elle ne demande aucun entraînement de réseau, seulement un fond, une calibration et des pièces conformes de référence.

### 4.1 Détection et classification des formes

1. Les pièces sont détectées par différence entre l'image et la photo de la table vide.
2. La **forme** est lue sur le contour, pas sur la couleur : une étoile rouge reste une étoile défectueuse.
3. La **taille** est mesurée en mm et comparée à la taille attendue à cet endroit de la table.
4. La **couleur** est comparée en espace Lab à celle des pièces conformes.
5. Le verdict porte sur la médiane des 7 dernières mesures.

Six mesures décrivent le contour : solidité, remplissage, régularité radiale et harmoniques 3, 5 et 6.

| Contrôle | Seuil d'acceptation |
| --- | --- |
| Couleur | écart Lab ≤ max(10 ; 3 × dispersion des pièces conformes) |
| Teinte (canaux a et b) | chaque canal ≤ 3 × sa dispersion |
| Taille | écart ≤ max(2,5 % ; 3 × dispersion) dans la zone apprise |

Une pièce proche d'une limite est « incertaine » et n'est jamais choisie.

**Données de référence :** 10 à 15 positions par forme dans la zone d'alimentation (commande `pia-conformite apprendre`). Aucune annotation manuelle. **Sorties :** forme, verdict, position en mm et couleur de chaque pièce.

### 4.2 Calibration et passage aux coordonnées

1. L'exposition et la balance des blancs sont figées (`pia-masquage reglages`).
2. La table vide est photographiée (`pia-masquage capture`).
3. L'opérateur clique les coins des rectangles tracés sur la nappe (`pia-calibration cliquer`).
4. Une homographie par caméra relie les pixels aux millimètres de la table (`fonds/calibration.json`).
5. La grille de contrôle doit coller à la nappe (`pia-calibration voir`) ; écart moyen attendu inférieur à 3 mm.

Les coordonnées envoyées sont exprimées dans le repère de la zone d'échange. Le centre mesuré est corrigé de la hauteur de la pièce (caméra à environ 735 mm, pièce de 15 mm). RZ vient de la phase du moment d'ordre n du contour, moyennée sur plusieurs images.

| Précision | Valeur mesurée |
| --- | --- |
| Position X, Y | erreur moyenne 2,5 mm, maximum 3 mm |
| Orientation RZ sur les vraies pièces | erreur maximum 2,5° |

Méthode : la pièce est posée à plat contre les axes X et Y, près de l'origine (0 ; 0) de la zone d'échange. Le centre de la pièce est mesuré à la règle, puis comparé aux coordonnées calculées par le programme. L'écart moyen est de 2,5 mm, et le plus grand écart mesuré est de 3 mm.

### 4.3 Intégration avec l'imitation learning

La vision ne transmet au modèle **que des images** : ni coordonnées ni classe. Avant chaque geste, elle choisit la cible et la verrouille. Pendant tout le geste, les trois caméras montrent cette seule pièce, les autres étant remplacées par le fond.

La destination est choisie par le logiciel : pièce conforme → modèle « échange », pièce défectueuse → modèle « poubelle ». Une instruction texte fixe accompagne chaque modèle, mais ACT ne s'en sert pas pour décider.

![Fenêtre de la cellule P-IA](images/fenetre_cellule.png)

*Figure 10 - Interface de la cellule : vues du modèle, mesure dans la zone d'échange et trames.*

## 5. Imitation learning

Deux modèles ACT sont utilisés, un par destination, entraînés sur 633 épisodes téléopérés au total.

### 5.1 Modèle(s) utilisé(s)

ACT prédit une suite d'actions d'un coup au lieu d'une action à la fois, ce qui rend le geste plus régulier. Un encodeur-décodeur Transformer lit les images (encodées par un ResNet-18 pré-entraîné) et la position des articulations.

| Élément | Valeur |
| --- | --- |
| Entrées | 3 images 640 × 480 (`top`, `side`, `angle45`) et 6 positions articulaires |
| Sorties | 100 actions successives pour les 6 moteurs (environ 3,3 s à 30 images/s) |
| Modèle « échange » | `Bixymax/act_so101_masque_echange_toutes_formes` |
| Modèle « poubelle » | `Bixymax/act_so101_masque_poubelle_complet` |

### 5.2 Collecte des données

Les démonstrations sont faites en téléopération : l'opérateur bouge le bras leader, le follower suit. L'enregistrement passe par le flux masqué, le modèle apprend donc sur les mêmes images qu'à l'exécution.

| Jeu de données | Épisodes | Images | Contenu |
| --- | --- | --- | --- |
| `so101_masque_echange_toutes_formes` | 400 | 154 546 | 100 par forme, dépôt en zone d'échange |
| `so101_masque_poubelle_complet` | 233 | 91 097 | pièces défectueuses vers la poubelle |

Il n'y a pas de répartition imposée : les formes et leurs positions dans la zone d'alimentation varient de façon aléatoire d'un épisode à l'autre.

Un épisode dure en moyenne 13 s, à 30 images/s. Les jeux de données sont sur Hugging Face, sous le compte `Bixymax`. Les différentes positions de la pièce dans la zone d'échange ont été enregistrées à différentes heures de la journée, donc avec une lumière variable. De fausses pièces masquées ont aussi été ajoutées pour que le modèle s'habitue.

### 5.3 Entraînement

| Paramètre | Valeur (identique pour les deux modèles) |
| --- | --- |
| Pas d'entraînement | 100 000 |
| Taille de lot | 8 |
| Taux d'apprentissage (AdamW) | 1e-5 |
| Taille de bloc d'actions | 100 |
| Couches encodeur / décodeur | 4 / 1, dimension 512 |
| VAE | activé, poids KL 10 |
| Augmentation d'images | désactivée |

Commande pour reproduire le modèle « échange » (d'après `train_config.json`) :

```bash
lerobot-train \
  --dataset.repo_id=Bixymax/so101_masque_echange_toutes_formes \
  --policy.type=act --policy.device=cuda \
  --policy.repo_id=Bixymax/act_so101_masque_echange_toutes_formes \
  --steps=100000 --batch_size=8 \
  --job_name=act_so101_masque_echange_toutes_formes \
  --output_dir=outputs/train/act_so101_masque_echange_toutes_formes
```

Pour le modèle « poubelle », remplacer `echange_toutes_formes` par `poubelle_complet`. Les GPU de l'école ont été utilisés pour l'entrainement.

### 5.4 Historique des essais

| Date (2026) | Changement | Résultat | Conclusion |
| --- | --- | --- | --- |
| 19/10 | premier modèle, une seule pièce visible | vise « au milieu » avec plusieurs pièces | ne montrer qu'une pièce au modèle |
| 09/11 | flux masqué, 2 tampons caméra | de 15 à 30 images/s | enregistrement fluide possible |
| 16/11 | deux modèles selon la destination, conformité au contour | 0 erreur sur 79 mesures étiquetées | le logiciel peut choisir la cible |
| 16 au 26/11 | enregistrement des 633 épisodes | caméras déplacées entre séries | scotcher et vérifier le cadrage |
| 26/11 | premier test sur le PC sans GPU | 2,4 Hz, inutilisable | le GPU est indispensable |
| avant le 03/12 | essai sur le bras | prise parfois à côté, surtout les triangles | écart de cadrage soupçonné |
| 07 et 08/12 | recalage logiciel des images au cadrage d'entraînement | visée jugée meilleure, sans comptage | le recadrage logiciel a amélioré la précision du modèle « poubelle » |
| 08/12 | limite de déplacement par commande (max_relative_target) portée de 10 à 45 unités moteur | seul le poignet reste bridé | 39 % des images d'entraînement dépassaient un écart de 10 unités |

## 6. Organisation du code

Le code Python est un paquet installable (`pip install -e .`) qui fournit les commandes `pia-*`.

### 6.1 Arborescence du dépôt

```text
IA_lerobot/
├── src/pia/
│   ├── vision/     masquage, calibration, conformité, sélection, recadrage
│   ├── flux/       caméras virtuelles masquées pour LeRobot
│   ├── cellule/    cycle complet, mesure dans la zone, serveur TCP
│   ├── robot/      pilote du SO-101 (modèles, arrêt, repos)
│   └── commun/     style des fenêtres
├── scripts/        essai du modèle, faux Stäubli, test de connexion, bilan des formes
├── tests/          tests sans matériel (pytest)
├── reperes/        images de référence pour replacer les caméras
├── fonds/          fond, calibration, références (propre au poste)
├── docs/           protocole, démarrage, conformité, manuel
├── consignes/      cahiers des charges
├── livrables/      documentation technique et manuel d'intégration
├── local.env       ports des bras et index des caméras (non versionné)
├── setup_local.sh  contrôle du poste à l'arrivée au local
├── pyproject.toml  paquet Python et commandes pia-*
└── README.md
```

| Pour modifier… | Aller dans |
| --- | --- |
| les tolérances de conformité | `fonds/references.json`, clé `tolerances` |
| la forme des zones | `fonds/points_table.json` |
| les réglages d'effacement | haut de `src/pia/vision/masquage.py` |
| les modèles utilisés | `MODELES` dans `src/pia/robot/bras.py`, ou `--modele-echange` et `--modele-poubelle` |
| le protocole | `src/pia/cellule/echange_tcp.py` et `docs/protocole_tcp.md` |
| le calcul des coordonnées | `src/pia/cellule/mesure_echange.py` |

Versions utilisées : Ubuntu 26.04, Python 3.12, LeRobot 0.6.2, PyTorch 2.11, OpenCV 5.0.

## 7. Résultats, limitations et améliorations

La chaîne de vision et le geste du SO-101 fonctionnent, avec des limites. Le masquage réussit dans environ 80 % des cas, et le SO-101 prend la pièce dans 60 à 70 % des cas. Ces taux sont des estimations faites pendant les essais. Ils n'ont pas été comptés essai par essai, faute d'accès à la cellule avant la remise.

### 7.1 Résultats

| Mesure | Résultat | Conditions |
| --- | --- | --- |
| Forme et conformité | 0 erreur sur 79 mesures | 16/11, éclairage du jour |
| Position transmise | 2,5 mm en moyenne, 3 mm au maximum | voir §4.2 |
| Masquage des pièces non ciblées | environ 80 % des cas, en baisse quand la luminosité change | estimation d'après les essais |
| Prise de la pièce par le SO-101 | 60 à 70 % des essais, plus difficile pour le triangle | estimation, caméras placées comme à l'enregistrement du triangle |
| Cadence du modèle sur le PC | 29,8 Hz | 08/12, GPU RTX 3050 Ti |
| Cycle en mode automatique | demande, choix de la cible et geste enchaînés | 08/12, faux Stäubli, filmé |
| Cycle complet avec le Stäubli | un test complet réalisé | P-IA et P-Robo ensemble, une pièce rapprochée du robot pour faciliter la prise |


**Comparaison aux critères de l'introduction**

| Critère | Cible | Résultat | Atteint |
| --- | --- | --- | --- |
| Détection de la forme et de la conformité | aucune pièce défectueuse envoyée en zone d'échange | 0 erreur sur 79 mesures (16/11) | oui |
| Prise et dépôt par le SO-101 | au moins 8 réussites sur 10, en 2 essais au maximum par pièce | prise réussie dans 60 à 70 % des cas | non démontré |
| Position transmise au Stäubli | erreur de 5 mm au maximum en X et en Y | 3 mm au maximum | oui |
| Sécurité de la zone d'échange | jamais les deux robots ensemble dans la zone | 31 tests automatiques du protocole réussis, et un cycle complet sans incident | oui |
| Communication | cycle complet demande → coordonnées → accusé sans intervention sur le réseau | un test complet réalisé | oui |

### 7.2 Limitations

- **Triangle** : c'est la forme où le SO-101 a le plus de mal à prendre la pièce. Les caméras sont placées comme lors de l'enregistrement du triangle, ce qui améliore la prise sur cette forme.
- **Position dans la zone d'alimentation** : le modèle prend mieux la pièce à certains endroits de la zone qu'à d'autres.
- **Cadrage des caméras** : un déplacement d'une quinzaine de pixels fait rater la prise à côté de la pièce.
- **Lumière** : la plaque blanche ne bloque pas toute la lumière de la fenêtre, des restes lumineux subsistent ; la luminosité change au fil du temps, et les performances du masquage baissent ; un changement d'éclairage invalide le fond et les références.
- **Pièces qui se touchent** : elles forment une seule tache et ne sont pas mesurables.
- **Petits défauts** : sous environ 3 fois la dispersion de mesure (≈ 1 px par mm), ils ne sont pas détectés.
- **Cercle et hexagone** : leurs contours se ressemblent. Le 09/11, 4 hexagones sur 69 étaient classés cercle. Après l'ajout de nouvelles mesures du contour et un nouvel apprentissage des références, aucune erreur sur 79 mesures le 16/11. Les références doivent être réapprises si la lumière change.
- **Pièces alignées avec la caméra `side`** : si deux pièces sont alignées par rapport à cette caméra, le masquage se fait mal et le bras va chercher entre les deux pièces. Il faut éviter de les aligner.
- **Pièces effacées** : elles sont toujours là physiquement, le bras peut les heurter.

Exemples concrets :

1. Le 08/12, le bras prenait à côté du triangle selon sa position, avec un cadrage décalé de 14,5 px sur `side` et 12,4 px sur `angle45` par rapport à l'entraînement.
2. Deux heures suffisent pour que le masquage ne soit plus fiable, car la lumière change. Le mieux est de travailler entre le début et le milieu de l'après-midi, pour de meilleures performances.

### 7.3 Pistes d'amélioration

Classées par priorité, de l'effet le plus important au moins important :

1. **Fixer les caméras sur un support rigide commun**, pour ne plus avoir à recadrer : un décalage d'une quinzaine de pixels suffit à faire rater la prise.
2. **Stabiliser la lumière** : mettre un rideau à la fenêtre, ajouter un éclairage dédié et régler aussi le gain des caméras, pour que le masquage reste fiable plus de deux heures.
3. **Réentraîner avec augmentation d'images** (décalage, luminosité) pour que le modèle tolère ces écarts.
4. **Ajouter des démonstrations de triangles**, la forme la plus difficile à prendre.
5. **Rapprocher la caméra `top` ou augmenter sa résolution**, pour détecter de plus petits défauts.

## 8. Annexes

### Sources

- [LeRobot, imitation learning sur robots réels](https://huggingface.co/docs/lerobot/en/il_robots)
- Cahiers des charges : `consignes/` (UE, alimentation et échange, communication TCP/IP)
- Zhao et al. (2023), Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware (ACT), arXiv:2304.13705.

### Documents du dépôt

- `docs/protocole_tcp.md` : protocole commun
- `docs/conformite.md` : mesures et tolérances
- `docs/demarrage.md` : mise en route d'une séance
- `docs/flux_masque.md` : caméras virtuelles et dépannage
- Manuel d'intégration P-IA : montage, installation, calibrage, lancement et maintenance de la cellule

### Images et vidéos

Toutes les images et vidéos des essais sont dans ce dossier : [dossier Google Drive](https://drive.google.com/drive/folders/1Owc16hNTV3bKL1pMY5umuvNMBQlUr46q?usp=sharing).

