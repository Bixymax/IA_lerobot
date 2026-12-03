import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pia.commun import affichage as aff  # noqa: E402


def test_accents_retires():
    assert aff.ascii_("écart élevé à côté") == "ecart eleve a cote"


def test_texte_tronque_a_la_largeur():
    court = aff.tronquer("x" * 300, 200)
    assert court.endswith("...") and len(court) < 300
    assert aff.tronquer("court", 200) == "court"


def test_mosaique_complete_les_cases_vides():
    vues = [np.full((48, 64, 3), i * 50, np.uint8) for i in range(3)]
    g = aff.mosaique(vues, colonnes=2)
    assert g.shape == (96, 128, 3) and g[60:, 70:].max() == 0
    assert aff.mosaique(vues, echelle=0.5).shape == (24, 96, 3)


def test_hauteur_du_bandeau_fixe_quel_que_soit_le_texte():
    a = aff.bandeau(640, "titre", aff.VERT, ["ligne", ("pastille", aff.ROUGE)], ["[q] quitter"])
    b = aff.bandeau(640, "autre titre bien plus long " * 5, aff.ROUGE,
                    ["x" * 500, ("y", aff.VERT)], ["[espace] arret " * 20])
    assert a.shape == b.shape and a.shape[1] == 640


def test_fenetre_bandeau_au_dessus():
    vue = np.full((480, 640, 3), 200, np.uint8)
    f = aff.fenetre([vue, vue], "t", touches="[q] quitter")
    assert f.shape[1] == 1280 and f.shape[0] > 480
    assert (f[-480:] == 200).all()


@pytest.mark.parametrize("pos", [(-50, -50), (10_000, 10_000)])
def test_etiquette_reste_dans_l_image(pos):
    img = np.zeros((100, 120, 3), np.uint8)
    aff.etiquette(img, "étiquette assez longue", pos, aff.VERT)
    assert img.any()
