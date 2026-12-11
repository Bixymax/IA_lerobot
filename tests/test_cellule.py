"""Tests de mesure_echange.py et cellule.py sur images synthétiques :  python -m pytest -q"""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pia.cellule import cellule as K  # noqa: E402
from pia.cellule import echange_tcp as E  # noqa: E402
from pia.cellule import mesure_echange as M  # noqa: E402
from pia.vision.calibration import Calibration  # noqa: E402
from pia.flux.flux_masque import FluxMasque  # noqa: E402
from pia.vision.masquage import Masqueur  # noqa: E402
from pia.vision.selection import Selection  # noqa: E402
from test_conformite import OK, H, W, _scene, _table, refs  # noqa: E402,F401

# caméra « top » synthétique à 1 mm par pixel (comme au local) ; pièces de 28 mm
R = 14
ZONE = (400, 130, 548, 340)             # x gauche, y haut, x droite, y bas (px = mm) : 148 x 210
ALIMENTATION = [(20, 40), (250, 40), (250, 440), (20, 440)]
POINTS = {"bleu_bas_gauche": [ZONE[0], ZONE[3]], "bleu_bas_droite": [ZONE[2], ZONE[3]],
          "bleu_haut_gauche": [ZONE[0], ZONE[1]]}


def calib():
    return Calibration({"top": {"H": np.eye(3), "taille": (W, H)}}, zone=ALIMENTATION)


def repere():
    return M.RepereEchange.depuis_points(POINTS)


def vision(refs_, **options):
    return M.VisionEchange(Masqueur({"top": _table(0)}), calib(), refs_, repere(), **options)


@pytest.fixture(scope="module")
def refs_1mm():
    """Références apprises à 1 mm/px, pièces de la taille réelle."""
    from pia.vision import conformite as C
    r = C.References()
    m = Masqueur({"top": _table(0)})
    for k, (x, y) in enumerate([(60, 80), (200, 90), (120, 200), (60, 330), (220, 360),
                                (130, 400), (180, 250), (90, 140)]):
        for forme, couleur in OK.items():
            mes = C.analyser(m, "top", _scene([(forme, couleur, x, y, R, 0.4 * k)], seed=k + 10),
                             calib())
            r.ajouter(forme, [mes[0][1]])
    return r


def piece(forme, x_ech, y_ech, angle=0.0, couleur=None):
    """Pièce posée à (x, y) dans fEchange."""
    return (forme, couleur or OK[forme], ZONE[0] + x_ech, ZONE[3] - y_ech, R, angle)


def releve(v, forme, scenes):
    r = M.Releve(forme, n=len(scenes))
    for s in scenes:
        r.ajouter(v.observer(s))
    return r.resultat()


def images(pieces, n=6):
    return [_scene(pieces, seed=40 + k) for k in range(n)]


# --------------------------------------------------------------------------- #
# Repère et orientation
# --------------------------------------------------------------------------- #
def test_repere_direct_origine_en_bas_a_gauche():
    r = repere()
    assert (r.largeur, r.hauteur) == (148, 210)
    assert r.vers_echange([(400, 340)])[0] == pytest.approx([0, 0])
    assert r.vers_echange([(410, 320)])[0] == pytest.approx([10, 20])    # Y vers le haut de l'image
    assert r.vers_table([(10, 20)])[0] == pytest.approx([410, 320])
    # repère direct vu de dessus : la table a y vers le bas, donc déterminant négatif
    assert np.linalg.det(np.stack([r.ex, r.ey])) == pytest.approx(-1)


def test_repere_incline_et_coins_inverses():
    a = np.radians(5)
    o = np.array([232.0, 250.0])
    x = o + 148 * np.array([np.cos(a), np.sin(a)])
    y = o + 210 * np.array([np.sin(a), -np.cos(a)])
    r = M.RepereEchange(o, x, y)
    assert r.vers_echange([x, y]) == pytest.approx(np.array([[148, 0], [0, 210]]), abs=1e-9)
    with pytest.raises(ValueError):
        M.RepereEchange((0, 0), (100, 0), (0, 100))          # « haut » placé en bas
    with pytest.raises(ValueError, match="manquants"):
        M.RepereEchange.depuis_points({})


def test_points_du_projet():
    import json
    f = Path(__file__).resolve().parents[1] / "fonds" / "points_table.json"
    if not f.exists():
        pytest.skip("pas de points_table.json")
    r = M.RepereEchange.depuis_points(json.loads(f.read_text())["points"])
    assert r.largeur > 100 and r.hauteur > 100


@pytest.mark.parametrize("forme", ["etoile", "hexagone"])
def test_orientation_et_position(refs_1mm, forme):
    """_polygone : angle 0 = une pointe vers le haut de l'image (+Y), angle positif horaire."""
    v = vision(refs_1mm)
    periode = 360 / M.SYMETRIE[forme]
    for angle in (0.0, 0.3, 1.0, 2.2, 4.0):
        r = releve(v, forme, images([piece(forme, 70.0, 110.0, angle)]))
        assert r.ok, (forme, angle, r.raison)
        attendu = np.degrees(angle) % periode              # RZ horaire
        ecart = (r.rz - attendu + periode / 2) % periode - periode / 2
        assert abs(ecart) < 2.5 and 0 <= r.rz < periode, (forme, angle, r.rz, attendu)
        assert (r.x, r.y) == (pytest.approx(70, abs=1), pytest.approx(110, abs=1))


@pytest.mark.parametrize("rz", [0, 37, 119, 121, 200, 241, 359])
def test_triangle_pointe_distincte(rz):
    """Isocèle 34 / 34 / 30 mm : RZ (0-360) désigne la pointe entre les deux grands côtés."""
    h = np.hypot(34, 0) * np.cos(np.arcsin(15 / 34))
    sommets = np.array([[0, 2 * h / 3], [-15, -h / 3], [15, -h / 3]])        # pointe vers +Y
    a = np.radians(rz)
    sommets = sommets @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + 60
    masque = np.zeros((480, 480), np.uint8)
    cv2.fillPoly(masque, [np.round(sommets * 4).astype(np.int32)], 1)
    ys, xs = np.nonzero(masque)
    obtenu = M.orientation("triangle", np.stack([xs, ys], 1) / 4)
    assert abs((obtenu + rz + 180) % 360 - 180) < 2        # rz tourne en antihoraire, RZ horaire


def test_rond_rz_nul(refs_1mm):
    r = releve(vision(refs_1mm), "rond", images([piece("rond", 40, 60, 0.7)]))
    assert r.ok and r.rz == 0.0


@pytest.mark.parametrize("forme", ["rond", "etoile", "hexagone", "triangle"])
def test_correction_de_hauteur(refs_1mm, forme):
    """Caméra à 500 mm, pièce de 10 mm : on voit son dessus, décalé vers l'extérieur, et son flanc
    jusqu'à la base. La position envoyée est celle de la base."""
    x, y = 140, 200
    base = np.array([ZONE[0] + x, ZONE[3] - y], float)
    dessus = base + (base - (W / 2, H / 2)) * (1 / 0.98 - 1)
    silhouette = [(forme, OK[forme], *(base + t * (dessus - base)), R, 0.3)
                  for t in np.linspace(0, 1, 5)]
    v = vision(refs_1mm, hauteur_camera=500, epaisseur=10)
    pieces = v.observer(_scene(silhouette, seed=40)).pieces
    assert len(pieces) == 1
    assert (pieces[0]["x"], pieces[0]["y"]) == pytest.approx((x, y), abs=0.7)
    with pytest.raises(ValueError):
        vision(refs_1mm, epaisseur=10)


# --------------------------------------------------------------------------- #
# Refus de mesure
# --------------------------------------------------------------------------- #
def test_zone_vide_ou_mauvaise_piece(refs_1mm):
    v = vision(refs_1mm)
    r = releve(v, "etoile", images([]))
    assert not r.ok and r.absente
    r = releve(v, "etoile", images([piece("triangle", 70, 100)]))
    assert not r.ok and r.absente and "triangle" in r.raison
    # étoile rouge (défectueuse) : pas la pièce demandée
    assert not releve(v, "etoile", images([piece("etoile", 70, 100, couleur="rouge")])).ok
    # étoile restée dans l'alimentation : elle n'est pas dans la zone
    assert releve(v, "etoile", images([("etoile", "vert", 100, 200, R, 0)])).absente


def test_bras_au_dessus_de_la_zone(refs_1mm):
    scenes = images([piece("etoile", 40, 60)])
    for s in scenes:
        cv2.rectangle(s, (470, 140), (540, 230), (40, 40, 40), -1)       # bras (non coloré)
    r = releve(vision(refs_1mm), "etoile", scenes)
    assert not r.ok and not r.absente and "zone" in r.raison


def test_piece_qui_bouge_ou_en_double(refs_1mm):
    v = vision(refs_1mm)
    r = releve(v, "etoile", [_scene([piece("etoile", 40 + 3 * k, 60)], seed=k) for k in range(6)])
    assert not r.ok and "bouge" in r.raison
    r = releve(v, "etoile", [_scene([piece("etoile", 70, 100, 0.1 * k)], seed=k)
                             for k in range(6)])
    assert not r.ok and "orientation" in r.raison
    r = releve(v, "rond", images([piece("rond", 40, 60), piece("rond", 100, 150)]))
    assert not r.ok and "plusieurs" in r.raison


def test_moyenne_des_angles_autour_de_zero(refs_1mm):
    # hexagone à cheval sur 0 / 60 degrés : la moyenne ne doit pas tomber à 30
    scenes = [_scene([piece("hexagone", 70, 100, a)], seed=k)
              for k, a in enumerate((0.012, -0.012, 0.012, -0.012))]
    r = releve(vision(refs_1mm), "hexagone", scenes)
    assert r.ok and min(r.rz, 60 - r.rz) < 2


# --------------------------------------------------------------------------- #
# Programmes LeRobot en cours
# --------------------------------------------------------------------------- #
def test_processus_bras(tmp_path):
    lignes = {1: ["/env/bin/python3.12", "/env/bin/lerobot-rollout", "--x"],
              2: ["nano", "lerobot-record"],
              3: ["python", "-m", "lerobot.scripts.lerobot_teleoperate"],
              4: ["/usr/bin/bash", "-c", "echo lerobot-record"],
              5: ["lerobot-record"]}
    for pid, args in lignes.items():
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "cmdline").write_bytes("\0".join(args).encode() + b"\0")
    assert K.processus_bras(tmp_path) == ["lerobot-record", "lerobot-rollout", "lerobot-teleoperate"]


# --------------------------------------------------------------------------- #
# Cellule complète : vrai flux, vraie vision, vrai dialogue ; caméra et robot simulés
# --------------------------------------------------------------------------- #
class Banc:
    def __init__(self, refs_, pieces, **options):
        m = Masqueur({"top": _table(0)})
        cal = calib()
        sel = Selection(m, cal, refs_)
        self.flux = FluxMasque(m, [("top", 0)], {"top": 11}, forme=None, detection_hz=0,
                               selection=sel)
        self.echange = E.Echange(confirmer_au_demarrage=False)
        self.recu, self.procs, self.t, self.seq = [], [], 0.0, 0
        self.jeton = self.echange.connexion(lambda b: self.recu.append(b.decode()) or True)
        self.cellule = K.Cellule(self.echange, self.flux, vision(refs_, ),
                                 processus=lambda: list(self.procs), horloge=lambda: self.t,
                                 **options)
        self.pieces = pieces

    def tourner(self, secondes):
        for _ in range(int(round(secondes / 0.2))):
            self.t += 0.2
            self.seq += 1
            image = _scene(self.pieces, seed=self.seq % 7)
            self.flux.etat["top"]["brute"] = (self.seq, image)
            self.flux.etat["top"]["image"] = self.flux.traiter("top", image)
            self.cellule.tick()

    def robot(self, texte):
        self.echange.recevoir(self.jeton, texte)


ALIM = ("etoile", "vert", 100, 200, R, 0.0)


def test_cycle_en_deux_etapes(refs_1mm):
    b = Banc(refs_1mm, [ALIM])
    b.tourner(1)
    b.robot("GET-Query,Etoile")
    b.tourner(2)
    assert b.flux.forme == "etoile" and b.flux.selection.verrouille and b.recu == []
    # le modèle tourne : v est refusé
    b.procs = ["lerobot-rollout"]
    b.tourner(1)
    b.cellule.touche("v")
    assert "REFUSÉ" in b.cellule.message and not b.cellule.mesure_en_cours
    # le modèle a posé la pièce dans la zone et s'est arrêté
    b.pieces = [piece("etoile", 70, 110, 0.3)]
    b.procs = []
    b.tourner(1)
    assert b.recu == []                                   # rien sans la validation
    b.cellule.touche("v")
    b.tourner(3)
    assert len(b.recu) == 1, b.cellule.message
    champs = b.recu[0].rstrip("@").split(",")
    assert champs[:2] == ["GET-Respond", "Etoile"]
    x, y, rz = map(float, champs[2:])
    assert x == pytest.approx(70, abs=1) and y == pytest.approx(110, abs=1)
    assert rz == pytest.approx(np.degrees(0.3) % 72, abs=2.5)
    assert b.echange.photo()["etat"] == E.STAUBLI and b.flux.forme is None
    assert b.cellule.alerte == ""
    b.procs = ["lerobot-teleoperate"]                     # interdit maintenant
    b.tourner(1)
    assert "ARRÊTEZ" in b.cellule.alerte
    b.procs = []
    b.robot("ACK-Done,Etoile")
    b.tourner(1)
    assert b.recu[-1] == "ACK-End@" and b.echange.photo()["etat"] == E.LIBRE
    # l'aperçu se compose sans erreur
    assert K.composer(b.flux, b.cellule, ["une ligne"]).ndim == 3


def test_modele_demarre_pendant_la_mesure(refs_1mm):
    b = Banc(refs_1mm, [piece("etoile", 70, 110)])
    b.robot("GET-Query,Etoile")
    b.tourner(1)
    b.cellule.touche("v")
    b.tourner(0.4)
    b.procs = ["lerobot-rollout"]
    b.tourner(3)
    assert b.recu == [] and not b.cellule.mesure_en_cours


def test_none_automatique_si_aucune_piece(refs_1mm):
    b = Banc(refs_1mm, [("triangle", "rouge", 100, 200, R, 0)], delai_none=3.0)
    b.robot("GET-Query,Etoile")
    b.tourner(2)
    assert b.recu == []
    b.tourner(3)
    assert b.recu == ["GET-Respond,Etoile,NONE@"] and "triangle" in b.cellule.message


def test_none_desactive_ou_manuel(refs_1mm):
    b = Banc(refs_1mm, [], delai_none=0)
    b.robot("GET-Query,Etoile")
    b.tourner(8)
    assert b.recu == []
    b.cellule.touche("x")
    assert b.recu == ["GET-Respond,Etoile,NONE@"]


def test_piece_deja_dans_la_zone(refs_1mm):
    b = Banc(refs_1mm, [piece("etoile", 70, 110)], delai_none=2.0)
    b.robot("GET-Query,Etoile")
    b.tourner(5)
    assert b.recu == [] and b.cellule.deja_dans_zone       # pas de NONE, pas d'envoi seul
    assert "déjà dans la zone" in b.cellule.consigne()
    b.cellule.touche("v")
    b.tourner(3)
    assert b.recu[0].startswith("GET-Respond,Etoile,")


def test_deux_essais_puis_alerte_sans_coordonnees(refs_1mm):
    b = Banc(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(2)
    b.cellule.touche("v")
    b.tourner(3)
    assert "Second essai" in b.cellule.message
    b.cellule.touche("n")
    b.tourner(1)
    b.cellule.touche("v")
    b.tourner(3)
    assert "ALERTE" in b.cellule.message
    b.tourner(10)
    assert b.recu == [] and b.echange.photo()["etat"] == E.PREPARATION


def test_images_inchangees_pendant_que_le_modele_tourne(refs_1mm):
    b = Banc(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(1)
    b.procs = ["lerobot-rollout"]
    b.tourner(1)
    b.echange.deconnexion(b.jeton)                         # liaison perdue en plein geste
    b.tourner(1)
    assert b.flux.forme == "etoile"
    b.procs = []
    b.tourner(1)
    assert b.flux.forme is None


def test_camera_figee(refs_1mm):
    b = Banc(refs_1mm, [piece("etoile", 70, 110)])
    b.robot("GET-Query,Etoile")
    b.tourner(1)
    b.cellule.touche("v")
    for _ in range(40):                                    # plus aucune image
        b.t += 0.2
        b.cellule.tick()
    assert b.recu == [] and "figée" in b.cellule.message


def test_rafraichir_la_vue(refs_1mm):
    b = Banc(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(2)
    anciennes = {p["id"] for p in b.flux.selection.pistes}
    b.procs = ["lerobot-rollout"]
    b.cellule.touche("r")                                  # images figées pendant le modèle
    assert "REFUSÉ" in b.cellule.message
    assert {p["id"] for p in b.flux.selection.pistes} == anciennes
    b.procs = []
    b.cellule.touche("r")
    assert b.flux.selection.pistes == [] and not b.flux.selection.verrouille
    b.tourner(2)
    assert b.flux.forme == "etoile" and b.flux.selection.verrouille
    assert anciennes.isdisjoint(p["id"] for p in b.flux.selection.pistes)
    assert b.recu == [] and b.echange.photo()["etat"] == E.PREPARATION


# --------------------------------------------------------------------------- #
# Mode automatique : bras simulé
# --------------------------------------------------------------------------- #
class FauxBras:
    def __init__(self):
        self.etat, self.ordres, self.ev = "pret", [], []

    en_mouvement = property(lambda self: self.etat == "mouvement")
    pret = property(lambda self: self.etat == "pret")

    def lancer(self, modele):
        self.etat = "mouvement"
        self.ordres.append(modele)
        return True

    def arreter(self):
        self.ordres.append("stop")
        if self.en_mouvement:
            self.etat = "arrete"
            self.ev.append(("arret", "demande"))

    def terminer(self):
        self.ordres.append("finir")

    def repos(self):
        if self.etat != "arrete":
            return False
        self.etat = "pret"
        self.ordres.append("repos")
        return True

    def finir(self, modele="echange"):
        self.etat = "pret"
        self.ev.append(("fini", modele))

    def lire_evenements(self):
        ev, self.ev = self.ev, []
        return ev


def banc_auto(refs_, pieces, **options):
    bras = FauxBras()
    options.setdefault("tri_auto", False)
    return Banc(refs_, pieces, bras=bras, delai_lancement=2.0, **options), bras


def test_auto_cycle_complet(refs_1mm):
    b, bras = banc_auto(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(1)
    assert bras.ordres == []                               # compte à rebours
    b.tourner(3)
    assert bras.ordres == ["echange"]
    b.pieces = [piece("etoile", 70, 110, 0.3)]
    b.tourner(2)
    assert b.recu == []                                    # rien pendant le geste
    bras.finir()
    b.tourner(5)
    assert len(b.recu) == 1 and b.recu[0].startswith("GET-Respond,Etoile,"), b.cellule.message
    b.tourner(5)
    b.cellule.touche("p")                                  # le Stäubli a la zone : refusé
    assert bras.ordres == ["echange", "finir"]
    assert K.composer(b.flux, b.cellule, ["une ligne"]).ndim == 3


def test_auto_arret_puis_reprise(refs_1mm):
    b, bras = banc_auto(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(2)
    b.cellule.touche(" ")                                  # pendant le compte à rebours
    b.tourner(8)
    assert "echange" not in bras.ordres and b.cellule.suspendu
    b.cellule.touche("g")
    b.tourner(4)
    assert bras.ordres[-1] == "echange"
    b.cellule.touche(" ")                                  # en plein geste
    b.tourner(8)
    assert bras.etat == "arrete" and bras.ordres.count("echange") == 1 and b.recu == []
    b.cellule.touche("g")
    assert "REFUSÉ" in b.cellule.message
    b.cellule.touche("v")                                  # bras figé hors repos : rien n'est envoyé
    assert "REFUSÉ" in b.cellule.message and not b.cellule.mesure_en_cours
    b.cellule.touche("h")
    b.tourner(1)
    assert bras.etat == "pret" and bras.ordres.count("echange") == 1    # attend g
    b.cellule.touche("g")
    b.tourner(4)
    assert bras.ordres.count("echange") == 2


def test_auto_deux_essais_puis_plus_rien(refs_1mm):
    b, bras = banc_auto(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    for _ in range(2):
        b.tourner(5)
        bras.finir()                                       # la pièce n'est pas arrivée
        b.tourner(4)
    b.tourner(10)
    assert bras.ordres == ["echange", "echange"] and b.recu == []
    assert "ALERTE" in " ".join(b.cellule.lire_messages())


def test_auto_ne_part_pas_sans_demande_ni_zone_bloquee(refs_1mm):
    b, bras = banc_auto(refs_1mm, [ALIM])
    b.tourner(8)
    assert bras.ordres == []
    b.robot("GET-Query,Etoile")
    b.tourner(4)
    b.echange._bloquer("essai")                            # blocage en plein geste
    b.tourner(1)
    assert bras.ordres == ["echange", "stop"] and b.cellule.suspendu
    b.cellule.touche("h")
    assert "REFUSÉ" in b.cellule.message


def test_auto_camera_figee_arrete_le_bras(refs_1mm):
    b, bras = banc_auto(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(4)
    for _ in range(20):
        b.t += 0.2
        b.cellule.tick()
    assert bras.ordres == ["echange", "stop"]


def test_auto_tri_poubelle(refs_1mm):
    b, bras = banc_auto(refs_1mm, [("etoile", "jaune", 100, 200, R, 0.0)])
    b.tourner(1)
    b.cellule.touche("p")
    b.tourner(5)
    assert bras.ordres == ["poubelle"] and b.flux.forme == "defaut", b.cellule.message
    bras.finir("poubelle")
    b.tourner(2)
    assert b.flux.forme is None and b.recu == []


def test_mode_auto_par_defaut():
    lire = lambda *a: K.analyseur().parse_args(["--cams", "top=0", *a])
    assert lire().auto and lire("--auto").auto and not lire("--manuel").auto



def test_depose_termine_le_geste(refs_1mm):
    b, bras = banc_auto(refs_1mm, [ALIM])
    b.robot("GET-Query,Etoile")
    b.tourner(4)
    assert bras.ordres == ["echange"]
    for x in (40, 60, 80, 100):                            # pièce encore en mouvement
        b.pieces = [piece("etoile", x, 110)]
        b.tourner(0.4)
    assert "finir" not in bras.ordres
    b.tourner(3)
    assert bras.ordres == ["echange", "finir"] and b.recu == []    # une seule fois, rien d'envoyé
    bras.finir()
    b.tourner(5)
    assert len(b.recu) == 1 and b.recu[0].startswith("GET-Respond,Etoile,")


DEFAUT = ("etoile", "jaune", 100, 200, R, 0.0)


def test_tri_auto_puis_demande_retenue(refs_1mm):
    bonne = ("etoile", "vert", 180, 320, R, 0.0)
    b, bras = banc_auto(refs_1mm, [DEFAUT, bonne], tri_auto=True)
    b.tourner(8)
    assert bras.ordres == ["poubelle"], b.cellule.lire_messages()
    assert "EN MOUVEMENT" in b.cellule.consigne()          # visible même sans demande
    b.robot("GET-Query,Etoile")                            # demande pendant le tri
    b.tourner(2)
    assert bras.ordres == ["poubelle"] and b.flux.forme == "defaut" and b.recu == []
    assert "retenue" in b.cellule.consigne()
    b.pieces = [bonne]
    bras.finir("poubelle")
    b.tourner(8)
    assert bras.ordres == ["poubelle", "echange"] and b.flux.forme == "etoile"


def test_tri_auto_deux_essais_au_plus(refs_1mm):
    b, bras = banc_auto(refs_1mm, [DEFAUT], tri_auto=True)
    for _ in range(2):
        b.tourner(9)
        bras.finir("poubelle")                             # la pièce n'a pas bougé
    b.tourner(25)
    assert bras.ordres == ["poubelle", "poubelle"]
    assert "ALERTE tri" in " ".join(b.cellule.lire_messages())


def test_tri_auto_seulement_si_defaut_et_rien_ne_bouge(refs_1mm):
    b, bras = banc_auto(refs_1mm, [("etoile", "vert", 100, 200, R, 0.0)], tri_auto=True)
    b.tourner(10)
    assert bras.ordres == []                               # pièce conforme
    b.echange._bloquer("essai")
    b.pieces = [DEFAUT]
    b.tourner(10)
    assert bras.ordres == []                               # cellule bloquée
    b.cellule.touche("o")
    for k in range(20):                                    # quelque chose bouge dans l'alimentation
        b.pieces = [DEFAUT, ("rond", "jaune", 60 + 30 * (k % 3), 380, R, 0.0)]
        b.tourner(0.4)
    assert bras.ordres == []


def test_depot_dans_la_poubelle_termine_le_tri(refs_1mm):
    deja = piece("etoile", 40, 50, couleur="jaune")        # jetée avant ce geste
    b, bras = banc_auto(refs_1mm, [DEFAUT, deja], vision_poubelle=vision(refs_1mm))
    b.tourner(1)
    b.cellule.touche("p")
    b.tourner(5)
    assert bras.ordres == ["poubelle"], b.cellule.lire_messages()
    b.tourner(3)
    assert bras.ordres == ["poubelle"]                     # l'ancienne pièce ne compte pas
    b.pieces = [deja, piece("etoile", 90, 130, couleur="jaune")]
    b.tourner(3)
    assert bras.ordres == ["poubelle", "finir"], b.cellule.lire_messages()
