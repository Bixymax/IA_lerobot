"""
affichage.py - style commun des fenêtres (cellule, flux, recadrage, masquage, calibration,
conformité).

Chaque fenêtre suit la même mise en page :
  - en haut, un BANDEAU noir : liseré de la couleur d'état, titre, lignes d'information, puis la
    ligne des touches (toujours visible) ;
  - dessous, les vues caméra en mosaïque, chacune avec son nom en haut à gauche.
Couleurs d'état : VERT = bon / libre, ORANGE = en cours / limite, ROUGE = défaut / danger,
GRIS = inactif. OpenCV n'affiche pas les accents : ils sont retirés automatiquement.
"""
import unicodedata

import cv2
import numpy as np

LARGEUR, HAUTEUR = 640, 480       # taille des images caméra (comme masquage.py)

# couleurs BGR
VERT = (0, 200, 0)
ORANGE = (0, 165, 255)
ROUGE = (0, 0, 230)
BLEU = (255, 160, 0)
JAUNE = (0, 230, 255)
GRIS = (150, 150, 150)
GRIS_FONCE = (90, 90, 90)
BLANC = (255, 255, 255)
NOIR = (0, 0, 0)
MAGENTA = (255, 0, 255)

POLICE = cv2.FONT_HERSHEY_SIMPLEX
_MARGE = 12


def ascii_(texte):
    """« écart » -> « ecart » (OpenCV n'a pas les accents)."""
    return unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode()


def _epaisseur(taille):
    return 2 if taille >= 0.6 else 1


def tronquer(texte, largeur, taille=0.5):
    """Coupe le texte (avec ...) pour qu'il tienne dans `largeur` pixels."""
    texte, ep = ascii_(texte), _epaisseur(taille)
    if cv2.getTextSize(texte, POLICE, taille, ep)[0][0] <= largeur:
        return texte
    while len(texte) > 4 and cv2.getTextSize(texte + "...", POLICE, taille, ep)[0][0] > largeur:
        texte = texte[:-1]
    return texte + "..."


def ecrire(img, texte, pos, couleur=BLANC, taille=0.5):
    """Texte simple (sans fond), anticrénelé, tronqué au bord droit de l'image."""
    x, y = int(pos[0]), int(pos[1])
    texte = tronquer(texte, img.shape[1] - x - 4, taille)
    cv2.putText(img, texte, (x, y), POLICE, taille, couleur, _epaisseur(taille), cv2.LINE_AA)


def etiquette(img, texte, pos, couleur=BLANC, taille=0.45):
    """Texte blanc sur fond noir, liseré `couleur` : lisible sur la table claire comme sur le
    bras. Reste dans l'image."""
    texte, ep = ascii_(texte), _epaisseur(taille)
    (w, h), base = cv2.getTextSize(texte, POLICE, taille, ep)
    x = int(max(3, min(pos[0], img.shape[1] - w - 6)))
    y = int(max(h + 5, min(pos[1], img.shape[0] - base - 4)))
    cv2.rectangle(img, (x - 3, y - h - 4), (x + w + 3, y + base + 2), NOIR, -1)
    cv2.rectangle(img, (x - 3, y - h - 4), (x + w + 3, y + base + 2), couleur, 1)
    cv2.putText(img, texte, (x, y), POLICE, taille, BLANC, ep, cv2.LINE_AA)


def nommer_vue(img, nom, detail="", couleur=BLANC):
    """Nom de la caméra (et détail) en haut à gauche d'une vue."""
    etiquette(img, f"{nom}  {detail}" if detail else nom, (8, 22), couleur, 0.55)
    return img


def badge(img, numero, boite, couleur):
    """Numéro collé au-dessus du cadre d'une pièce : rien ne masque la pièce elle-même."""
    texte = str(numero)
    (w, h), _ = cv2.getTextSize(texte, POLICE, 0.7, 2)
    x, y = int(max(boite[0], 0)), int(max(boite[1] - h - 8, 0))
    cv2.rectangle(img, (x, y), (x + w + 8, y + h + 8), NOIR, -1)
    cv2.rectangle(img, (x, y), (x + w + 8, y + h + 8), couleur, 2)
    cv2.putText(img, texte, (x + 4, y + h + 3), POLICE, 0.7, BLANC, 2, cv2.LINE_AA)


def cadre(img, couleur, epaisseur=4):
    """Bordure de couleur d'état autour d'une vue."""
    cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1), couleur, epaisseur)
    return img


def vue_vide(texte="pas d'image", largeur=LARGEUR, hauteur=HAUTEUR):
    img = np.zeros((hauteur, largeur, 3), np.uint8)
    (w, _), _ = cv2.getTextSize(ascii_(texte), POLICE, 0.8, 2)
    ecrire(img, texte, ((largeur - w) // 2, hauteur // 2), ROUGE, 0.8)
    return img


def mosaique(vues, colonnes=None, echelle=1.0):
    """Assemble des vues de même taille en grille (cases vides en noir), puis met à l'échelle."""
    if not vues:
        return vue_vide()
    colonnes = colonnes or len(vues)
    h, w = vues[0].shape[:2]
    vues = [v if v.shape[:2] == (h, w) else cv2.resize(v, (w, h)) for v in vues]
    vues = vues + [np.zeros_like(vues[0])] * (-len(vues) % colonnes)
    grille = np.vstack([np.hstack(vues[i:i + colonnes]) for i in range(0, len(vues), colonnes)])
    if echelle != 1.0:
        interp = cv2.INTER_AREA if echelle < 1 else cv2.INTER_LINEAR
        grille = cv2.resize(grille, None, fx=echelle, fy=echelle, interpolation=interp)
    return grille


def bandeau(largeur, titre, couleur=BLANC, lignes=(), touches="", sous_titre=""):
    """Bandeau noir du haut de fenêtre.
    lignes  : [texte] ou [(texte, couleur)] ; une pastille de couleur précède les lignes colorées.
    touches : aide clavier (texte ou liste de lignes), en gris, toujours en bas. La première
              ligne est en rouge si elle commence par « [espace] » (arrêt du bras)."""
    lignes = [(l, None) if isinstance(l, str) else l for l in lignes]
    touches = [touches] if isinstance(touches, str) else list(touches)
    touches = [t for t in touches if t]
    hauteur = (44 + (24 if sous_titre else 0) + 22 * len(lignes)
               + (8 + 20 * len(touches) if touches else 0) + 8)
    b = np.zeros((hauteur, largeur, 3), np.uint8)
    cv2.rectangle(b, (0, 0), (largeur, 5), couleur, -1)
    ecrire(b, titre, (_MARGE, 34), couleur, 0.8)
    y = 34
    if sous_titre:
        y += 24
        ecrire(b, sous_titre, (_MARGE, y), BLANC, 0.55)
    for texte, c in lignes:
        y += 22
        if c is None:
            ecrire(b, texte, (_MARGE, y), (200, 200, 200), 0.48)
        else:
            cv2.rectangle(b, (_MARGE, y - 11), (_MARGE + 10, y - 1), c, -1)
            ecrire(b, texte, (_MARGE + 18, y), BLANC, 0.48)
    if touches:
        y += 10
        cv2.line(b, (_MARGE, y), (largeur - _MARGE, y), (50, 50, 50), 1)
        for texte in touches:
            y += 20
            urgent = texte.lower().startswith("[espace]")
            ecrire(b, texte, (_MARGE, y), ROUGE if urgent else GRIS, 0.45)
    return b


def fenetre(vues, titre, couleur=BLANC, lignes=(), touches="", sous_titre="", colonnes=None,
            echelle=1.0):
    """Image complète d'une fenêtre : bandeau + mosaïque des vues."""
    grille = mosaique(vues, colonnes, echelle)
    return np.vstack([bandeau(grille.shape[1], titre, couleur, lignes, touches, sous_titre), grille])


def lire_touche(delai_ms=1):
    """cv2.waitKey : renvoie le caractère tapé (minuscule), ou None."""
    t = cv2.waitKey(delai_ms) & 0xFF
    if t == 255:
        return None
    return chr(t).lower() if 32 <= t < 127 else chr(t)
