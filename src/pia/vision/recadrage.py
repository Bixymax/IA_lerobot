"""
recadrage.py - replacer les caméras comme pendant l'entraînement d'un modèle.

Outil de contrôle, à lancer AVANT les réglages, le fond et la calibration (flux masqué arrêté).
Il affiche en direct chaque caméra avec les contours fantômes (magenta) de la position
d'entraînement, et estime l'écart restant. Il ne touche ni aux réglages des caméras, ni à
fonds/, ni au masquage.

  pia-recadrage --cams side=$SIDE top=$TOP angle45=$ANGLE45
  pia-recadrage --cams side=$SIDE top=$TOP angle45=$ANGLE45 --ref triangle

Touches (fenêtre au premier plan) :
  s        contours seuls <-> superposition transparente de l'image d'entraînement
  1 2 3    une seule caméra en grand (dans l'ordre de --cams) ; 0 : toutes
  q        quitter

Les images de repère sont dans reperes/<ref>/<camera>.png (créées par scripts/creer_reperes.py).
Elles ne servent qu'au cadrage : jamais comme fond de masquage, la lumière ayant changé.

L'écart est estimé en superposant les contours (translation, rotation, échelle). Il ne remplace
pas le contrôle à l'oeil : une caméra inclinée différemment ne se corrige pas entièrement par
ces trois mouvements. Les cadres de la nappe sont les repères les plus fiables (le bras, lui,
ne reprend pas exactement la même position de repos).
"""
import argparse
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from pia import RACINE
from pia.commun import affichage as aff
from pia.vision.masquage import HAUTEUR, LARGEUR, executer, ouvrir_camera, parse_cams

DOSSIER_REPERES = RACINE / "reperes"
MARGE = 80                    # décalage maximal cherché (px)
ANGLES = range(-4, 5)         # rotations essayées (degrés)
ECHELLES = (0.97, 0.98, 0.99, 1.0, 1.01, 1.02, 1.03)
SCORE_MIN = 0.25              # en dessous : estimation non fiable
SEUIL_OK = 3.0                # écart moyen (px) accepté
LONGUEUR_MIN = 25             # contours affichés plus courts (grain du sol, bruit) masqués
# points répartis dans l'image, pour résumer translation + rotation + échelle en un écart en px
_GRILLE = np.float32([[x, y] for x in (80, 320, 560) for y in (60, 240, 420)])


def contours(image, part=0.05, plancher=22.0):
    """Contours (Canny) sur le canal le plus contrasté en chaque point : les cadres de couleur
    pâle restent visibles. `part` = fraction des pixels les plus contrastés servant de seuil."""
    f = cv2.GaussianBlur(image, (0, 0), 1.2)
    dx = cv2.Sobel(f, cv2.CV_16S, 1, 0)
    dy = cv2.Sobel(f, cv2.CV_16S, 0, 1)
    force = np.abs(dx.astype(np.int32)) + np.abs(dy.astype(np.int32))
    canal = force.argmax(2)[..., None]
    gx = np.take_along_axis(dx, canal, 2)[..., 0]
    gy = np.take_along_axis(dy, canal, 2)[..., 0]
    haut = max(plancher, float(np.quantile(force.max(2), 1 - part)))
    return cv2.Canny(gx, gy, haut * 0.4, haut)


def fantomes(image):
    """Contours AFFICHÉS de l'image d'entraînement : seuil bas (la médiane est sans bruit) pour
    montrer aussi les cadres pâles, petits fragments (grain du sol) retirés. L'estimation, elle,
    utilise contours(), qui donne des écarts plus précis."""
    c = contours(image, part=0.075, plancher=12.0)
    n, etiquettes, stats, _ = cv2.connectedComponentsWithStats(c, connectivity=8)
    garde = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) >= LONGUEUR_MIN
    garde[0] = False
    return np.where(garde[etiquettes], 255, 0).astype(np.uint8)


def _proximite(c, sigma):
    """1 sur un contour, décroît avec la distance."""
    d = cv2.distanceTransform(255 - c, cv2.DIST_L2, 3)
    return np.exp(-((np.minimum(d, 100) / sigma) ** 2) / 2).astype(np.float32)


def matrice(dx, dy, angle, echelle):
    """Similitude autour du centre ; angle en degrés, positif = sens horaire à l'écran."""
    M = cv2.getRotationMatrix2D((LARGEUR / 2, HAUTEUR / 2), -angle, echelle)
    M[:, 2] += (dx, dy)
    return M


_REDUCTION = 2
_CACHE_GABARITS = {}


def _gabarits(repere):
    """Contours de référence tournés et mis à l'échelle, à mi-résolution. Calculés une fois par
    référence (ils ne dépendent pas de l'image en direct)."""
    cle = hash(repere.tobytes())
    if cle not in _CACHE_GABARITS:
        liste = []
        for angle in ANGLES:
            for echelle in ECHELLES:
                t = cv2.warpAffine(repere, matrice(0, 0, angle, echelle), (LARGEUR, HAUTEUR))
                t = cv2.resize((t > 60).astype(np.float32), None, fx=1 / _REDUCTION,
                               fy=1 / _REDUCTION, interpolation=cv2.INTER_AREA)
                liste.append((angle, echelle, t, max(float(t.sum()), 1e-6)))
        if len(_CACHE_GABARITS) > 16:
            _CACHE_GABARITS.clear()
        _CACHE_GABARITS[cle] = liste
    return _CACHE_GABARITS[cle]


def estimer(repere, image):
    """Cherche la similitude qui amène les contours `repere` sur ceux de `image`.
    Renvoie {"dx", "dy", "angle", "echelle", "ecart", "score", "fiable"} : position de l'image
    actuelle par rapport à celle d'entraînement. score : 0 = hasard, 1 = superposition parfaite."""
    actuels = contours(image)
    # 1) recherche grossière, à mi-résolution (4 fois moins de calcul) : toutes les translations,
    #    quelques rotations et échelles. L'affinage rattrape le pixel perdu.
    m = MARGE // _REDUCTION
    proche = cv2.resize(_proximite(actuels, 3.0), None, fx=1 / _REDUCTION, fy=1 / _REDUCTION,
                        interpolation=cv2.INTER_AREA)
    large = cv2.copyMakeBorder(proche, m, m, m, m, cv2.BORDER_CONSTANT)
    meilleur = (-1.0, 0, 0, 0, 1.0)
    for angle, echelle, gabarit, somme in _gabarits(repere):
        r = cv2.matchTemplate(large, gabarit, cv2.TM_CCORR) / somme
        _, valeur, _, pos = cv2.minMaxLoc(r)
        if valeur > meilleur[0]:
            meilleur = (valeur, (pos[0] - m) * _REDUCTION, (pos[1] - m) * _REDUCTION, angle, echelle)
    # 2) affinage, paramètre par paramètre, avec un pas de plus en plus petit
    points = np.argwhere(repere > 0)[:, ::-1].astype(np.float32)
    if len(points) == 0:
        raise ValueError("Image de repère sans contour")
    fine = _proximite(actuels, 1.5)

    def noter(p):
        M = matrice(*p)
        q = (points @ M[:, :2].T + M[:, 2]).astype(np.float32)
        return float(cv2.remap(fine, q[None, :, 0], q[None, :, 1], cv2.INTER_LINEAR).mean())

    p = [float(v) for v in meilleur[1:]]
    note = noter(p)
    pas = [1.0, 1.0, 0.4, 0.004]
    for _ in range(6):
        for _ in range(10):
            progres = False
            for i in range(4):
                for signe in (1, -1):
                    q = list(p)
                    q[i] += signe * pas[i]
                    n = noter(q)
                    if n > note:
                        p, note, progres = q, n, True
                        break
            if not progres:
                break
        pas = [v / 2 for v in pas]
    # une image pleine de contours donne une bonne note par hasard : on retire cette part
    hasard = float(fine.mean())
    score = max(0.0, (note - hasard) / max(1.0 - hasard, 1e-6))
    dx, dy, angle, echelle = p
    M = matrice(*p)
    ecart = float(np.linalg.norm(_GRILLE @ M[:, :2].T + M[:, 2] - _GRILLE, axis=1).mean())
    dans_la_plage = abs(dx) <= MARGE and abs(dy) <= MARGE
    return {"dx": dx, "dy": dy, "angle": angle, "echelle": echelle, "ecart": ecart,
            "score": score, "fiable": score >= SCORE_MIN and dans_la_plage}


def corrections_logicielles(reference, fonds, dossier=DOSSIER_REPERES):
    """{camera: matrice 2x3} qui ramène l'image actuelle au cadrage de `reference` (provisoire,
    à la place d'un déplacement des caméras). Estimée sur les fonds {camera: image} ; une caméra
    sans estimation fiable n'est pas corrigée."""
    matrices = {}
    for nom, (_, traits, _) in charger_reperes(reference, list(fonds), dossier).items():
        r = estimer(traits, fonds[nom])
        if not r["fiable"]:
            print(f"[recalage] {nom} : estimation non fiable, caméra NON corrigée")
            continue
        matrices[nom] = matrice(r["dx"], r["dy"], r["angle"], r["echelle"])
        print(f"[recalage] {nom} : corrigée de {r['ecart']:.1f} px pour « {reference} »")
    return matrices


# cadrage des épisodes d'entraînement de chaque mode du flux : les caméras ont bougé entre les séries
REFERENCE_PAR_FORME = {"triangle": "triangle", "rond": "rond", "etoile": "echange",
                       "hexagone": "echange", "defaut": "poubelle"}


def corrections_par_forme(fonds, echange=False, poubelle=False, dossier=DOSSIER_REPERES):
    """{forme: {camera: matrice}} pour les modèles à recaler (« echange » et/ou « poubelle »)."""
    formes = {f: ref for f, ref in REFERENCE_PAR_FORME.items()
              if (poubelle if f == "defaut" else echange)}
    par_reference = {ref: corrections_logicielles(ref, fonds, dossier)
                     for ref in dict.fromkeys(formes.values())}
    return {f: par_reference[ref] for f, ref in formes.items()}


def recaler(image, M):
    """Applique une matrice de corrections_logicielles ; les bords sans image sont noirs."""
    return cv2.warpAffine(image, M, (image.shape[1], image.shape[0]),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)


def verdict(resultat, seuil=SEUIL_OK):
    """(texte, couleur BGR, consigne). La consigne dit comment l'IMAGE doit bouger."""
    if resultat is None:
        return "calcul...", aff.GRIS, ""
    if not resultat["fiable"]:
        return "INCERTAIN", aff.GRIS, "trop loin ou image differente : aligner a l'oeil"
    if resultat["ecart"] <= seuil:
        return f"OK  ecart {resultat['ecart']:.1f} px", aff.VERT, ""
    couleur = aff.ORANGE if resultat["ecart"] <= 3 * seuil else aff.ROUGE
    consignes = []
    if abs(resultat["dx"]) >= 1:
        consignes.append(f"{'gauche' if resultat['dx'] > 0 else 'droite'} {abs(resultat['dx']):.0f}px")
    if abs(resultat["dy"]) >= 1:
        consignes.append(f"{'haut' if resultat['dy'] > 0 else 'bas'} {abs(resultat['dy']):.0f}px")
    if abs(resultat["angle"]) >= 0.3:
        sens = "anti-horaire" if resultat["angle"] > 0 else "horaire"
        consignes.append(f"tourner {sens} {abs(resultat['angle']):.1f}deg")
    zoom = (1 / resultat["echelle"] - 1) * 100
    if abs(zoom) >= 0.5:
        consignes.append(f"{'grossir' if zoom > 0 else 'reduire'} {abs(zoom):.1f}%")
    return f"ecart {resultat['ecart']:.1f} px", couleur, "image: " + ", ".join(consignes)


def charger_reperes(reference, noms, dossier=DOSSIER_REPERES):
    """{camera: (image d'entraînement, contours pour l'estimation, contours affichés)}"""
    reperes = {}
    for nom in noms:
        fichier = Path(dossier) / reference / f"{nom}.png"
        image = cv2.imread(str(fichier))
        if image is None:
            dispo = sorted(p.name for p in Path(dossier).iterdir() if p.is_dir()) \
                if Path(dossier).is_dir() else []
            raise SystemExit(f"Repère absent : {fichier} (références disponibles : {dispo or 'aucune'})")
        reperes[nom] = (image, contours(image), fantomes(image))
    return reperes


def dessiner(nom, image, repere, resultat, superposer=False, seuil=SEUIL_OK):
    """Vue d'une caméra : image + fantômes (ou superposition), cadre et flèche de la couleur
    du verdict. La flèche (grossie 3 fois) montre le sens dans lequel l'image doit bouger."""
    reference, _, traits = repere
    vue = cv2.addWeighted(image, 0.5, reference, 0.5, 0) if superposer else image.copy()
    if not superposer:
        vue[cv2.dilate(traits, np.ones((2, 2), np.uint8)) > 0] = aff.MAGENTA
    texte, couleur, consigne = verdict(resultat, seuil)
    if consigne.startswith("image:"):
        centre = np.array([LARGEUR // 2, HAUTEUR // 2])
        bout = centre - 3 * np.array([resultat["dx"], resultat["dy"]])
        cv2.arrowedLine(vue, tuple(map(int, centre)), tuple(map(int, bout)), couleur, 3,
                        cv2.LINE_AA, tipLength=0.25)
    return aff.cadre(aff.nommer_vue(vue, nom, texte, couleur), couleur)


def composer(noms, affichees, images, reperes, resultats, reference, superposer=False,
             seuil=SEUIL_OK, echelle=0.6):
    """Fenêtre : bandeau (une ligne par caméra : verdict et consigne) et vues `affichees`."""
    verdicts = {nom: verdict(resultats.get(nom), seuil) for nom in noms}
    if all(v[1] == aff.VERT for v in verdicts.values()):
        titre, couleur = f"recadrage {reference} : OK, fixer les cameras", aff.VERT
    else:
        titre, couleur = f"recadrage {reference} : deplacer les cameras", aff.ORANGE
    lignes = [(f"{nom} : {texte}" + (f"   ({consigne})" if consigne else ""), c)
              for nom, (texte, c, consigne) in verdicts.items()]
    vues = [dessiner(nom, images[nom], reperes[nom], resultats.get(nom), superposer, seuil)
            if nom in images else aff.vue_vide(f"{nom} : pas d'image") for nom in affichees]
    sous_titre = ("superposition : image d'entrainement en transparence" if superposer else
                  "magenta = position a l'entrainement : bouger la camera pour superposer")
    touches = (f"[s] contours / superposition   [1-{len(noms)}] une camera en grand   "
               f"[0] toutes   [q] quitter")
    return aff.fenetre(vues, titre, couleur, lignes, touches, sous_titre,
                       echelle=1.5 if len(affichees) == 1 and len(noms) > 1 else echelle)


def afficher(args):
    cams = parse_cams(args.cams)
    noms = [nom for nom, _ in cams]
    reperes = charger_reperes(args.ref, noms)
    caps = {nom: ouvrir_camera(i) for nom, i in cams}
    images, moyennes, resultats = {}, {}, {}
    seule = [None]                 # caméra affichée en grand (None = toutes)
    verrou, fin = threading.Lock(), threading.Event()

    def calculer():
        """Estime l'écart à part, pour que la vidéo reste fluide pendant qu'on règle."""
        while not fin.is_set():
            for nom in ([seule[0]] if seule[0] else noms):
                with verrou:
                    image = None if nom not in moyennes else moyennes[nom].astype(np.uint8)
                if image is not None:
                    resultats[nom] = estimer(reperes[nom][1], image)
            time.sleep(0.05)

    fil = threading.Thread(target=calculer, daemon=True)
    fil.start()
    superposer = False
    titre = "recadrage"
    print(f"Référence « {args.ref} ». s : superposition ; 1-{len(noms)} : une caméra ; 0 : toutes ; "
          "q : quitter.")
    try:
        while True:
            for nom, cap in caps.items():
                ok, image = cap.read()
                if not ok or image.shape[:2] != (HAUTEUR, LARGEUR):
                    images.pop(nom, None)
                    with verrou:
                        moyennes.pop(nom, None)
                    resultats.pop(nom, None)
                    continue
                images[nom] = image
                with verrou:
                    if nom not in moyennes:
                        moyennes[nom] = image.astype(np.float32)
                    else:                      # moyenne glissante : moins de bruit
                        cv2.accumulateWeighted(image, moyennes[nom], 0.25)
            cv2.imshow(titre, composer(noms, [seule[0]] if seule[0] else noms, images, reperes,
                                       resultats, args.ref, superposer, args.seuil, args.echelle))
            touche = aff.lire_touche(1)
            if touche == "q":
                break
            if touche == "s":
                superposer = not superposer
            elif touche == "0":
                seule[0] = None
            elif touche and touche.isdigit() and 1 <= int(touche) <= len(noms):
                seule[0] = noms[int(touche) - 1]
    finally:
        fin.set()
        fil.join(timeout=5)
        for cap in caps.values():
            cap.release()
        cv2.destroyAllWindows()
    for nom in noms:
        print(f"{nom:8} {verdict(resultats.get(nom), args.seuil)[0]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cams", nargs="+", required=True, help="nom=index, ex. side=4 top=2 angle45=0")
    ap.add_argument("--ref", default="echange",
                    help="position visée : echange (défaut), triangle, rond, poubelle")
    ap.add_argument("--seuil", type=float, default=SEUIL_OK, help="écart accepté en pixels")
    ap.add_argument("--echelle", type=float, default=0.6, help="taille d'affichage des 3 caméras")
    ap.add_argument("--verbeux", action="store_true", help="afficher les messages du décodeur JPEG")
    executer(afficher, ap.parse_args())


if __name__ == "__main__":
    main()
