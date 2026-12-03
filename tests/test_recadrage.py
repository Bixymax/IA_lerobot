import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pia.vision import recadrage as r  # noqa: E402


def scene(graine=0):
    """Table claire avec trois cadres de couleur et un socle sombre."""
    rng = np.random.default_rng(graine)
    img = np.full((480, 640, 3), 175, np.uint8)
    cv2.rectangle(img, (20, 100), (180, 330), (60, 60, 150), 2)
    cv2.rectangle(img, (200, 50), (430, 215), (80, 140, 80), 2)
    cv2.rectangle(img, (460, 90), (620, 320), (150, 90, 60), 2)
    cv2.rectangle(img, (270, 390), (380, 479), (40, 40, 40), -1)
    return np.clip(img + rng.normal(0, 2, img.shape), 0, 255).astype(np.uint8)


@pytest.fixture(scope="module")
def repere():
    return r.contours(scene())


def deplacer(img, dx, dy, angle=0.0, echelle=1.0):
    return cv2.warpAffine(img, r.matrice(dx, dy, angle, echelle), (640, 480),
                          borderMode=cv2.BORDER_REPLICATE)


def test_camera_en_place(repere):
    res = r.estimer(repere, scene(1))
    assert res["fiable"] and res["ecart"] < 1
    assert r.verdict(res)[0].startswith("OK")


@pytest.mark.parametrize("dx,dy,angle,echelle", [(25, -12, 0, 1), (-33, 5, 2.5, 1), (4, 18, -1.5, 0.98)])
def test_decalage_retrouve_avec_autre_lumiere_et_pieces(repere, dx, dy, angle, echelle):
    img = deplacer(scene(2), dx, dy, angle, echelle)
    img = np.clip(img * np.array([0.8, 0.95, 1.15]), 0, 255).astype(np.uint8)
    for centre in [(90, 200), (110, 270), (300, 130)]:
        cv2.circle(img, centre, 13, (0, 140, 255), -1)
    res = r.estimer(repere, img)
    assert res["fiable"]
    assert res["dx"] == pytest.approx(dx, abs=1.5)
    assert res["dy"] == pytest.approx(dy, abs=1.5)
    assert res["angle"] == pytest.approx(angle, abs=0.5)
    assert res["echelle"] == pytest.approx(echelle, abs=0.008)


@pytest.mark.parametrize("img", [
    np.full((480, 640, 3), 128, np.uint8),
    np.random.default_rng(3).integers(90, 165, (480, 640, 3)).astype(np.uint8),
], ids=["uniforme", "bruit"])
def test_image_sans_rapport_non_fiable(repere, img):
    res = r.estimer(repere, img)
    assert not res["fiable"]
    assert r.verdict(res)[0] == "INCERTAIN"


def test_consigne_dit_comment_bouger_l_image():
    res = {"dx": -33.0, "dy": 5.0, "angle": 2.0, "echelle": 0.97, "ecart": 34.0, "score": 0.6,
           "fiable": True}
    consigne = r.verdict(res)[2]
    for attendu in ("droite 33px", "haut 5px", "anti-horaire 2.0deg", "grossir 3.1%"):
        assert attendu in consigne


def test_petits_fragments_non_affiches():
    img = scene()
    cv2.circle(img, (550, 420), 4, (20, 20, 20), -1)
    assert r.fantomes(img)[405:436, 535:566].sum() == 0


def test_reperes_du_depot_presents():
    for nom in ("echange", "triangle", "rond", "poubelle"):
        reperes = r.charger_reperes(nom, ["side", "top", "angle45"])
        for image, traits, affiches in reperes.values():
            assert image.shape == (480, 640, 3)
            assert (traits > 0).sum() > 500 and (affiches > 0).sum() > 500


def test_repere_inconnu():
    with pytest.raises(SystemExit):
        r.charger_reperes("inconnu", ["top"])


def test_vue_de_la_bonne_taille(repere):
    res = r.estimer(repere, deplacer(scene(), 20, 0))
    vue = r.dessiner("top", scene(), (scene(), repere, repere), res)
    assert vue.shape == (480, 640, 3)


def test_fenetre_complete(repere):
    reperes = {n: (scene(), repere, repere) for n in ("side", "top")}
    images = {"top": deplacer(scene(), 20, 0)}            # side : pas d'image
    resultats = {"top": r.estimer(repere, images["top"])}
    fen = r.composer(["side", "top"], ["side", "top"], images, reperes, resultats, "echange",
                     echelle=1.0)
    assert fen.shape[1] == 1280 and fen.shape[0] > 480
