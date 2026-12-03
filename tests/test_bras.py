"""Tests du pilote du bras (bras.py) sans matériel ni LeRobot."""
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as N

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pia.robot import bras as B  # noqa: E402


class Robot:
    def __init__(self):
        self.pos, self.envois = {"epaule": 0.0}, []
        self.bus = N(sync_read=lambda nom: dict(self.pos))
        self.config = N(disable_torque_on_disconnect=True)
        self.inner = self
        self.deconnecte = False

    def send_action(self, a):
        self.envois.append(a)
        self.pos = {k[:-4]: v for k, v in a.items()}

    def disconnect(self):
        self.deconnecte = True


class Strategie:
    """Déplace le bras à 50, puis attend l'arrêt ou la fin de `duree`."""

    def __init__(self, robot, segment, duree=0.1, erreur=None):
        self.robot, self.segment, self.duree, self.erreur = robot, segment, duree, erreur
        self.lancements = 0

    def reset_control_state(self):
        pass

    def run(self, ctx):
        self.lancements += 1
        self.robot.send_action({"epaule.pos": 50.0})
        if self.erreur:
            raise self.erreur
        self.segment.wait(self.duree)


def banc(**options):
    robot, segment, dits = Robot(), threading.Event(), []
    ctx = N(hardware=N(robot_wrapper=robot, initial_position={"epaule.pos": 0.0}),
            policy=N(inference=N(pause=lambda: None)))
    strategie = Strategie(robot, segment, **options)
    p = B.Pilote({"echange": (ctx, strategie)}, segment, dire=dits.append, duree_retour=0.1)
    return p, robot, strategie, dits


def test_geste_puis_retour_au_repos():
    p, robot, _, dits = banc()
    p.commande("go echange")
    p.commande("q")
    assert p.servir() is True
    assert dits == ["depart echange", "fini echange"] and robot.pos["epaule"] == 0
    p.deconnecter(True)
    assert robot.deconnecte and robot.config.disable_torque_on_disconnect


def test_arret_fige_le_bras_puis_repos():
    p, robot, _, dits = banc(duree=5)
    threading.Timer(0.2, p.commande, ["stop"]).start()
    t0 = time.monotonic()
    p.executer("echange", 0)
    assert time.monotonic() - t0 < 1 and p.arrete and robot.pos["epaule"] == 50
    assert dits[-1].startswith("arret")
    p.executer("echange", p._arrets)                       # refusé hors repos
    assert dits[-1].startswith("erreur")
    p.rentrer(p._arrets)
    assert not p.arrete and robot.pos["epaule"] == 0 and dits[-1] == "repos"


def test_stop_recu_apres_go_annule_le_depart():
    p, robot, strategie, _ = banc()
    p.commande("go echange")
    p.commande("stop")
    p.commande("q")
    assert p.servir() is False and strategie.lancements == 0


def test_arret_pendant_le_retour():
    p, robot, _, dits = banc()
    p.duree_retour = 2.0
    threading.Timer(0.5, p.commande, ["stop"]).start()
    p.executer("echange", 0)
    assert p.arrete and 0 < robot.pos["epaule"] < 50 and dits[-1].startswith("arret")


def test_homme_mort():
    p, robot, _, dits = banc(duree=5)
    p.delai_ping = 0.2

    def garde():
        for _ in range(30):
            p.surveiller()
            time.sleep(0.05)

    threading.Thread(target=garde, daemon=True).start()
    p.commande("ping")
    p.executer("echange", 0)
    assert p.arrete and "plus de nouvelles" in dits[-1]


def test_erreur_du_modele_et_couple_maintenu():
    p, robot, _, dits = banc(erreur=RuntimeError("camera"))
    p.executer("echange", 0)
    assert p.arrete and dits[-1].startswith("erreur")
    p.deconnecter(False)
    assert robot.config.disable_torque_on_disconnect is False


def test_processus_distant():
    code = ("import sys\nprint('@bras pret', flush=True)\n"
            "for l in sys.stdin:\n"
            "    l = l.strip()\n"
            "    if l.startswith('go'): print('@bras fini echange', flush=True)\n"
            "    if l == 'q': break\n")
    d = B.BrasDistant(commande=[sys.executable, "-c", code])
    def attendre(etat):
        fin = time.monotonic() + 5
        while d.etat != etat and time.monotonic() < fin:
            time.sleep(0.02)
        assert d.etat == etat
    attendre("pret")
    assert d.lancer("echange")
    attendre("pret")
    assert ("fini", "echange") in d.lire_evenements()
    d.fermer()
    attendre("mort")



def test_finir_termine_le_geste_et_rentre():
    p, robot, _, dits = banc(duree=5)
    threading.Timer(0.2, p.commande, ["finir"]).start()
    t0 = time.monotonic()
    p.executer("echange", 0)
    assert time.monotonic() - t0 < 1 and not p.arrete and robot.pos["epaule"] == 0
    assert dits == ["depart echange", "fini echange"]


def test_cameras_virtuelles_transmises_au_modele():
    texte = B.config_cameras(["side=20", "top=21"])
    assert "side: {type: opencv, index_or_path: 20" in texte and "index_or_path: 21" in texte
    with pytest.raises(SystemExit):
        B.config_cameras(["top"])
