"""
bras.py - pilote du SO-101 pour la cellule automatique (lancé par pia-cellule).

Un processus à part garde le robot connecté et les DEUX modèles chargés sur le GPU, puis exécute un
modèle à la demande (au lieu de relancer lerobot-rollout, long à charger). La cellule le lance et
lui parle par son entrée standard :
    go echange | go poubelle     exécuter le modèle puis revenir au repos
    finir                        la pièce est déposée : fin normale du geste, retour au repos
    stop                         ARRÊT : le bras se fige où il est (couple maintenu)
    repos                        après un arrêt : retour lent à la position de départ
    ping                         « la cellule vit encore » (sans lui, le mouvement s'arrête)
    q                            quitter
Il répond par des lignes « @bras <événement> ».

L'arrêt est LOGICIEL : l'arrêt d'urgence reste la coupure de l'alimentation du bras.
Lancer la cellule BRAS AU REPOS : la position au lancement est la position de repos.
"""
import argparse
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

PREFIXE = "@bras "
MODELES = {
    "echange": ("Bixymax/act_so101_masque_echange_toutes_formes",
                "Prendre la pièce visible et la mettre dans la zone d'échange"),
    "poubelle": ("Bixymax/act_so101_masque_poubelle_complet",
                 "Prendre la pièce défectueuse visible et la mettre dans la zone poubelle"),
}


# --------------------------------------------------------------------------- #
# Côté cellule : le processus pilote vu de loin
# --------------------------------------------------------------------------- #
class BrasDistant:
    """etat : chargement, pret (au repos), mouvement, arrete (figé hors repos), mort."""

    def __init__(self, arguments=(), commande=None):
        commande = commande or [sys.executable, "-m", "pia.robot.bras", *arguments]
        # src/ en tête du chemin : le pilote trouve le paquet pia même sans `pip install -e .`
        src = str(Path(__file__).resolve().parents[2])
        chemin = os.pathsep.join(p for p in (src, os.environ.get("PYTHONPATH")) if p)
        self.etat = "chargement"
        self._evenements = deque(maxlen=100)
        self._verrou = threading.RLock()
        # session séparée : un Ctrl+C dans le terminal ne tue pas le pilote en plein mouvement,
        # c'est la cellule (ou la fermeture du tube) qui l'arrête proprement
        self.processus = subprocess.Popen(
            commande, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, start_new_session=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONPATH": chemin})
        threading.Thread(target=self._lire, daemon=True).start()

    @property
    def en_mouvement(self):
        return self.etat == "mouvement"

    @property
    def pret(self):
        return self.etat == "pret"

    def _lire(self):
        for ligne in self.processus.stdout:
            if not ligne.startswith(PREFIXE):
                print(f"[bras] {ligne.rstrip()}", flush=True)
                continue
            nom, _, detail = ligne[len(PREFIXE):].strip().partition(" ")
            with self._verrou:
                if nom in ("pret", "fini", "repos"):
                    self.etat = "pret"
                elif nom in ("arret", "erreur"):
                    self.etat = "arrete"
                self._evenements.append((nom, detail))
        with self._verrou:
            self.etat = "mort"
            self._evenements.append(("mort", "le pilote du bras s'est arrêté"))

    def _envoyer(self, texte):
        with self._verrou:
            try:
                self.processus.stdin.write(texte + "\n")
                self.processus.stdin.flush()
                return True
            except (OSError, ValueError):
                return False

    def lancer(self, modele):
        with self._verrou:
            if not self.pret:
                return False
            self.etat = "mouvement"          # avant l'envoi : les images ne doivent plus changer
            return self._envoyer(f"go {modele}")

    def repos(self):
        with self._verrou:
            if self.etat != "arrete":
                return False
            self.etat = "mouvement"
            return self._envoyer("repos")

    def terminer(self):
        """Fin normale du geste en cours (sans attendre la durée prévue)."""
        return self.en_mouvement and self._envoyer("finir")

    def arreter(self):
        self._envoyer("stop")

    def ping(self):
        self._envoyer("ping")

    def lire_evenements(self):
        with self._verrou:
            ev = list(self._evenements)
            self._evenements.clear()
        return ev

    def fermer(self, attente=10.0):
        self._envoyer("stop")
        self._envoyer("q")
        try:
            self.processus.wait(attente)
        except subprocess.TimeoutExpired:
            self.processus.terminate()


# --------------------------------------------------------------------------- #
# Côté pilote : exécution, arrêt, retour au repos
# --------------------------------------------------------------------------- #
def dire(texte):
    print(PREFIXE + texte, flush=True)


class Pilote:
    """contextes : {nom: (ctx LeRobot, stratégie)} partageant le même robot et le même événement
    d'arrêt de segment (`segment`)."""

    def __init__(self, contextes, segment, dire=dire, horloge=time.monotonic, delai_ping=2.0,
                 duree_retour=3.0, images_s=50):
        self.contextes, self.segment = contextes, segment
        self.dire, self.horloge = dire, horloge
        self.delai_ping, self.duree_retour, self.images_s = delai_ping, duree_retour, images_s
        self.arrete = False            # figé hors de la position de repos
        self.en_mouvement = False
        self._arrets = 0               # +1 à chaque demande d'arrêt
        self._raison = ""
        self._t_ping = horloge()
        self._file = queue.Queue()
        self._verrou = threading.Lock()

    @property
    def materiel(self):
        return next(iter(self.contextes.values()))[0].hardware

    # ---- appelés depuis d'autres fils ---------------------------------------
    def commande(self, ligne):
        mots = ligne.split()
        if not mots:
            return
        if mots[0] == "ping":
            self._t_ping = self.horloge()
        elif mots[0] == "finir":
            if self.en_mouvement:
                self.segment.set()     # pas un arrêt : le retour au repos suit
        elif mots[0] == "stop":
            self.arreter("demande d'arrêt")
        elif mots[0] in ("go", "repos", "q"):
            self._t_ping = self.horloge()
            self._file.put((mots, self._arrets))   # un stop reçu ensuite annulera la commande

    def arreter(self, raison):
        with self._verrou:
            self._arrets += 1
            self._raison = raison
            self.segment.set()

    def surveiller(self):
        """Homme mort : sans nouvelles de la cellule pendant un mouvement, on arrête."""
        if self.en_mouvement and self.horloge() - self._t_ping > self.delai_ping:
            self._t_ping = self.horloge()
            self.arreter("plus de nouvelles de la cellule")

    # ---- fil principal -------------------------------------------------------
    def figer(self):
        """Consigne = position actuelle : sinon le bras finit d'aller à la dernière consigne."""
        robot = self.materiel.robot_wrapper
        try:
            positions = robot.inner.bus.sync_read("Present_Position")
            robot.send_action({f"{moteur}.pos": v for moteur, v in positions.items()})
        except Exception as e:  # noqa: BLE001
            self.dire(f"alerte impossible de figer le bras ({e}) : coupez l'alimentation")

    def _stopper(self, evenement, raison):
        self.figer()
        self.arrete, self.en_mouvement = True, False
        self.dire(f"{evenement} {raison}")

    def retour(self, depuis):
        """Retour progressif à la position de départ, interruptible. True si arrivé."""
        robot, cible = self.materiel.robot_wrapper, self.materiel.initial_position
        positions = robot.inner.bus.sync_read("Present_Position")
        depart = {f"{m}.pos": v for m, v in positions.items() if f"{m}.pos" in cible}
        pas = max(int(self.duree_retour * self.images_s), 1)
        for i in range(1, pas + 1):
            self.surveiller()
            if self._arrets != depuis:
                return False
            a = i / pas
            robot.send_action({k: v * (1 - a) + cible[k] * a for k, v in depart.items()})
            time.sleep(1 / self.images_s)
        return True

    def executer(self, nom, depuis):
        if self.arrete:
            self.dire("erreur bras figé hors repos : retour au repos d'abord")
            return
        if nom not in self.contextes:
            self.dire(f"erreur modèle inconnu : {nom}")
            return
        ctx, strategie = self.contextes[nom]
        self.segment.clear()             # effacer AVANT de vérifier qu'aucun arrêt n'est arrivé
        if self._arrets != depuis:
            self._stopper("arret", self._raison)
            return
        self.en_mouvement = True
        try:
            strategie.reset_control_state()
            self.dire(f"depart {nom}")
            strategie.run(ctx)
            if self._arrets != depuis or not self.retour(depuis):
                self._stopper("arret", self._raison)
                return
        except Exception as e:  # noqa: BLE001 - tout échec fige le bras
            self._stopper("erreur", repr(e))
            return
        finally:
            ctx.policy.inference.pause()
        self.en_mouvement = False
        self.dire(f"fini {nom}")

    def rentrer(self, depuis):
        self.en_mouvement = True
        try:
            arrive = self.retour(depuis)
        except Exception as e:  # noqa: BLE001
            self._stopper("erreur", repr(e))
            return
        if not arrive:
            self._stopper("arret", self._raison)
            return
        self.arrete, self.en_mouvement = False, False
        self.dire("repos")

    def servir(self):
        """Traite les commandes jusqu'à « q ». Renvoie True si le bras est au repos."""
        while True:
            mots, depuis = self._file.get()
            if mots[0] == "q":
                return not self.arrete
            if mots[0] == "repos":
                self.rentrer(depuis)
            elif len(mots) > 1:
                self.executer(mots[1], depuis)

    def deconnecter(self, au_repos):
        robot = self.materiel.robot_wrapper.inner
        if not au_repos:
            robot.config.disable_torque_on_disconnect = False
            self.dire("alerte bras hors repos : couple MAINTENU, soutenez-le avant de couper "
                      "l'alimentation")
        robot.disconnect()


# --------------------------------------------------------------------------- #
# Chargement LeRobot
# --------------------------------------------------------------------------- #
def _repondre_calibration(invite=""):
    """Seule question acceptée : réutiliser la calibration du PC (celle de l'entraînement)."""
    if "provided calibration file" in invite:
        print("calibration du bras : fichier du PC réutilisé")
        return ""
    raise RuntimeError("le bras demande une calibration : lancer lerobot-calibrate d'abord")


def config_cameras(cameras):
    """["side=10", "top=11"] -> texte --robot.cameras de LeRobot (caméras VIRTUELLES, sans fourcc)."""
    entrees = []
    for c in cameras:
        nom, _, index = c.partition("=")
        if not nom or not index.isdigit():
            raise SystemExit(f"caméra '{c}' invalide : nom=index attendu (ex. top=11)")
        entrees.append(f"{nom}: {{type: opencv, index_or_path: {index}, width: 640, height: 480, "
                       f"fps: 30}}")
    return "{ " + ", ".join(entrees) + " }"


def charger(args, segment):
    """Connecte le robot et charge les deux modèles. Renvoie {nom: (ctx, stratégie)}."""
    import builtins
    from dataclasses import replace

    import lerobot.scripts.lerobot_rollout  # noqa: F401 - enregistre robots et caméras
    from lerobot.configs import parser
    from lerobot.policies import make_pre_post_processors
    from lerobot.rollout import RolloutConfig, build_rollout_context, create_strategy
    from lerobot.rollout.context import PolicyContext, _load_pretrained_policy
    from lerobot.rollout.inference import create_inference_engine
    from lerobot.utils.constants import OBS_STR
    from lerobot.utils.feature_utils import build_dataset_frame

    cameras = config_cameras(args.cameras)

    @parser.wrap()
    def lire(cfg: RolloutConfig):
        return cfg

    def configuration(chemin, tache):
        sys.argv = [sys.argv[0], "--strategy.type=base", f"--policy.path={chemin}",
                    "--robot.type=so101_follower", f"--robot.port={args.port}",
                    f"--robot.id={args.id}", f"--robot.cameras={cameras}",
                    f"--robot.max_relative_target={args.pas_max}", f"--task={tache}",
                    f"--duration={args.duree}"]
        if os.environ.get("GAIN_P"):     # gain P des moteurs (LeRobot : 16) ; plus bas = plus doux
            sys.argv.append(f"--robot.position_p_coefficient={int(os.environ['GAIN_P'])}")
        return lire()

    chemins = {"echange": args.modele_echange, "poubelle": args.modele_poubelle}
    cfgs = {nom: configuration(chemins[nom], tache) for nom, (_, tache) in MODELES.items()}

    vrai_input, builtins.input = builtins.input, _repondre_calibration
    try:
        base = build_rollout_context(cfgs["echange"], segment)
    finally:
        builtins.input = vrai_input

    contextes = {"echange": base}
    try:
        cfg = cfgs["poubelle"]
        cfg.policy.device = cfg.device
        modele = _load_pretrained_policy(cfg.policy).to(cfg.device)
        modele.eval()
        avant, apres = make_pre_post_processors(
            policy_cfg=cfg.policy, pretrained_path=cfg.policy.pretrained_path,
            pretrained_revision=cfg.policy.pretrained_revision,
            preprocessor_overrides={"device_processor": {"device": cfg.device},
                                    "rename_observations_processor": {"rename_map": {}}})
        moteur = create_inference_engine(
            cfg.inference, policy=modele, preprocessor=avant, postprocessor=apres,
            robot_wrapper=base.hardware.robot_wrapper, hw_features=base.data.hw_features,
            dataset_features=base.data.dataset_features,
            ordered_action_keys=base.data.ordered_action_keys, task=cfg.task, fps=cfg.fps,
            device=cfg.device, shutdown_event=segment)
        contextes["poubelle"] = replace(base, policy=PolicyContext(modele, avant, apres, moteur))

        resultat = {}
        for nom, ctx in contextes.items():
            strategie = create_strategy(cfgs[nom].strategy)
            strategie.setup(ctx)
            # première inférence à blanc (lente sur GPU) : rien n'est envoyé au robot
            obs = ctx.processors.robot_observation_processor(
                ctx.hardware.robot_wrapper.get_observation())
            ctx.policy.inference.get_action(
                build_dataset_frame(ctx.data.dataset_features, obs, prefix=OBS_STR))
            strategie.reset_control_state()
            resultat[nom] = (ctx, strategie)
            print(f"modèle {nom} prêt : {chemins[nom]}")
        return resultat
    except BaseException:
        base.hardware.robot_wrapper.inner.disconnect()      # bras encore au repos
        raise


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True, help="port du bras follower")
    ap.add_argument("--id", default="my_awesome_follower_arm")
    ap.add_argument("--cameras", nargs="+", default=["side=10", "top=11", "angle45=12"],
                    help="caméras virtuelles du flux masqué, nom=index")
    ap.add_argument("--modele-echange", default=MODELES["echange"][0])
    ap.add_argument("--modele-poubelle", default=MODELES["poubelle"][0])
    ap.add_argument("--duree", type=float, default=30.0, help="durée d'un geste (s)")
    ap.add_argument("--pas-max", type=float, default=10.0, help="max_relative_target")
    args = ap.parse_args()

    from lerobot.rollout import LinkedEvent
    from lerobot.utils.utils import init_logging

    init_logging()
    segment = LinkedEvent(threading.Event())
    entree = sys.stdin
    pilote = Pilote(charger(args, segment), segment)

    def lire():
        for ligne in entree:
            pilote.commande(ligne)
        pilote.arreter("la cellule a disparu")
        pilote.commande("q")

    def garde():
        while True:
            pilote.surveiller()
            time.sleep(0.1)

    threading.Thread(target=lire, daemon=True).start()
    threading.Thread(target=garde, daemon=True).start()
    dire("pret")
    au_repos = False
    try:
        au_repos = pilote.servir()
    finally:
        pilote.deconnecter(au_repos)


if __name__ == "__main__":
    main()
