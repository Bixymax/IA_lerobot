import numpy as np

from pia.vision.recadrage import matrice, recaler


def test_recaler_ramene_au_cadrage_de_reference():
    reference = np.zeros((480, 640, 3), np.uint8)
    reference[200:220, 300:320] = 255
    actuelle = np.zeros_like(reference)
    actuelle[205:225, 312:332] = 255          # image décalée de +12, +5
    M = matrice(12, 5, 0, 1.0)                # référence -> actuelle, comme estimer()
    sortie = recaler(actuelle, M)
    assert np.array_equal(sortie[:470, :620], reference[:470, :620])
