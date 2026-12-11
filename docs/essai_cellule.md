# Essai de la cellule (communication et modèles)

La cellule reçoit la demande, montre la cible, lance le modèle, mesure la pièce et répond : c'est le
mode automatique, par défaut. Pour un premier essai, `--manuel` vous laisse lancer le modèle (§2).
Protocole : `docs/protocole_tcp.md`.

## À la maison (sans matériel)

```bash
pia-echange                  # terminal 1 : serveur à coordonnées fictives
python scripts/faux_staubli.py         # terminal 2 : joue le robot
```

Terminal 1 : `o` (zone libre), puis `v` (coordonnées) ou `x` (NONE).

## Au local

### 1. Préparation (checklist A à F)
- [ ] `./setup_local.sh`, `local.env` à jour, conda `lerobot` seul
- [ ] Fond, calibration (**coins bleus cliqués sur `top`**) et références dans la même lumière
- [ ] Rectangle **bleu** mesuré à la règle (`fonds/points_table.json` : 148 × 210 mm supposés) :
      ses coins définissent le repère envoyé au Stäubli
- [ ] Hauteur de l'objectif de `top` au-dessus de la table, épaisseur des pièces

### 2. Essai du modèle seul en `--manuel`, sans le Stäubli

```bash
# terminal 1 (remplace flux_masque.py, qui ne doit pas tourner en même temps)
source local.env
pia-cellule --manuel --cams side=$SIDE top=$TOP angle45=$ANGLE45 \
    --hauteur-camera <mm> --epaisseur <mm>
# terminal 3
python scripts/faux_staubli.py
```

1. Taper `o` dans la cellule (zone libre), puis `e` dans le faux Stäubli.
2. Aperçu : une seule étoile visible dans les vues « vu par le modèle ».
3. **Bras au repos**, terminal 2 : `source local.env && ./scripts/rollout_echange.sh`
   (30 s ; `DUREE=45 …` pour plus long).
4. Quand la commande est finie et le bras au repos : `v`.
5. La cellule envoie les coordonnées ; **contrôler à la règle** X et Y depuis le coin bas gauche
   bleu, et le sens de la flèche sur la vue « top brute ».
6. Répondre `d` ou `n` dans le faux Stäubli.

| Touche | Effet |
|---|---|
| `o` | le Stäubli est hors de la zone (démarrage, blocage) |
| `v` | mesurer et envoyer les coordonnées |
| `n` | nouvelle cible (second essai) |
| `x` | répondre `NONE` |
| `r` | rafraîchir la vue : détection et cible refaites de zéro (refusé pendant le modèle) |
| `q` | quitter |

À noter pour chaque essai : forme, pièce prise (oui/non), pièce dans la zone (oui/non), écart X/Y.

### Mode automatique (par défaut ; `--manuel` pour le désactiver)

Bras **au repos** au lancement (cette position sert de repos), aucun `lerobot-*` en cours.

```bash
pia-cellule --cams side=$SIDE top=$TOP angle45=$ANGLE45 \
    --hauteur-camera <mm> --epaisseur <mm> --pas-max 45
```

Les deux modèles restent chargés (`bras.py`). Après `o`, chaque demande s'enchaîne seule : cible,
compte à rebours de 3 s, modèle, retour au repos, mesure, envoi. Le geste s'arrête dès que la pièce
demandée est immobile dans la zone et que le bras en est sorti (au plus tard après 30 s). Second essai automatique ; ensuite
l'opérateur décide. **Les coordonnées partent sans validation** : mouvement du Stäubli désactivé
tant que X / Y n'ont pas été contrôlés.

| Touche | Effet |
|---|---|
| ESPACE (fenêtre) ou Entrée seul (terminal) | arrêt : le bras se fige, couple maintenu |
| `h` | retour lent au repos (vérifier d'abord que le passage est libre) |
| `g` | reprendre l'automatique |
| `p` | avec `--sans-tri-auto` : trier une pièce défectueuse vers la poubelle |

**Tri automatique** : sans demande en cours, une pièce non conforme de l'alimentation est portée à la
poubelle (compte à rebours de 3 s, rien ne bougeant dans la zone ; deux essais au plus par pièce).
Une demande reçue pendant un tri est retenue et lancée au retour au repos. `--sans-tri-auto` pour
désactiver.

L'arrêt est logiciel : **l'arrêt d'urgence reste la coupure de l'alimentation**. Le bras s'arrête
aussi si la cellule ne répond plus (2 s), si l'image de `top` se fige ou si la cellule se bloque.
Quitter avec le bras hors repos laisse le couple : le soutenir avant de couper l'alimentation.

**Tri vers la poubelle** : le geste s'arrête dès qu'une nouvelle pièce est immobile dans le rectangle
**vert** et que le bras en est sorti (sinon au bout de `--duree`). Vider le rectangle de temps en temps.

**Recalage logiciel** (actif par défaut) : les caméras n'avaient pas la même place pendant les
différentes séries d'enregistrement. Les images envoyées au modèle sont décalées au cadrage de la
forme demandée (triangle, rond ; étoile et hexagone : `echange` ; tri : `poubelle`), avec des bords
noirs. La détection et les mesures gardent l'image d'origine. Le décalage est estimé au démarrage sur
le fond : refaire le fond après tout déplacement de caméra. Pour le couper : `--no-recaler-echange`,
`--no-recaler-poubelle`. `pia-flux` (enregistrement) ne recale rien sans qu'on le demande.

`--hauteur-camera` et `--epaisseur` sont lus dans `local.env` (`HAUTEUR_CAMERA`, `EPAISSEUR`).

### 3. Liaison Wi-Fi avec le Stäubli

L'adresse IP du PC est **variable** : la relever à chaque séance et la saisir côté robot
(port 5000).

```bash
hostname -I                                   # adresse du PC sur le Wi-Fi
sudo ufw status                               # si actif : sudo ufw allow 5000/tcp
```

Premier essai avec le robot : `pia-echange` (coordonnées fictives, **mouvement du Stäubli
désactivé**), puis la cellule complète.

Le serveur écoute sur toutes les interfaces et toute nouvelle connexion remplace celle du robot
(la cellule se bloque s'il a la zone) : ne lancer aucun autre client (`faux_staubli.py`,
`test_connexion.py`) pendant que le robot est connecté.

## Limites

- Aperçu et modèle tournent en même temps : si `lerobot-rollout` signale une boucle trop lente,
  réduire `--detection-hz` ou `--echelle`, ou lancer avec `--sans-apercu`.
- Avec `--manuel`, la cellule **ne commande pas le SO-101**. Elle refuse d'envoyer tant qu'un programme
  `lerobot-*` tourne et affiche « ARRÊTEZ LE SO-101 » s'il en démarre un pendant que le Stäubli a
  la zone, mais elle ne l'arrête pas.
- Avec `--manuel`, lancer `rollout_echange.sh` bras au repos : LeRobot revient à la position de départ.
- Réglages au besoin : `--seuil-encombrement` (la valeur courante est affichée sur la vue brute),
  `--delai-none` (0 = jamais de `NONE` automatique), `--echelle`, `--sans-apercu`.

## Messages de refus

| Message | Que faire |
|---|---|
| `REFUSÉ : lerobot-rollout tourne encore` | attendre la fin, puis `v` |
| `quelque chose est dans la zone d'échange` | écarter le bras ; zone vide mais valeur élevée : fond à refaire |
| `pas de … dans la zone d'échange` | pièce non déposée : `n`, relancer le modèle, `v` |
| `la pièce bouge` / `orientation instable` | attendre, vérifier la lumière, `v` |
| `plusieurs pièces` | n'en laisser qu'une de cette forme |
