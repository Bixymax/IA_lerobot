"""
cellule.py - communication avec le Stäubli, flux masqué, modèle et mesure. Automatique par défaut
(le bras bouge seul, voir plus bas) ; --manuel pour lancer le modèle à la main.

  1. Le Stäubli demande une forme (GET-Query) : le flux masqué montre une pièce conforme de cette
     forme.
  2. Le modèle « échange » dépose la pièce et le bras revient au repos (avec --manuel :
     ./scripts/rollout_echange.sh dans le terminal 2, bras au repos).
  3. La pièce est mesurée dans la zone d'échange avec `top` (touche v avec --manuel) et les
     coordonnées sont envoyées (GET-Respond). Le SO-101 ne doit plus bouger.
  4. ACK du Stäubli : la cellule répond ACK-End et redevient libre.

Lancement (remplace pia-flux, qui ne doit pas tourner en même temps) :
    source local.env
    pia-cellule --cams side=$SIDE top=$TOP angle45=$ANGLE45 --pas-max 45

Touches (dans la fenêtre d'aperçu, ou lettre + Entrée dans ce terminal) :
    o = j'ai vérifié : le Stäubli est hors de la zone (au démarrage ou après un blocage)
    v = le bras est au repos, la pièce est posée : mesurer et envoyer
    n = nouvelle cible (second essai)        x = répondre NONE (pas de pièce)
    r = rafraîchir la vue (détection refaite de zéro, refusé pendant que le modèle tourne)
    q = quitter

Avec --manuel, la cellule NE COMMANDE PAS le SO-101 : elle refuse d'envoyer des coordonnées tant
qu'un programme LeRobot tourne, et alerte s'il en démarre un pendant que le Stäubli a la zone.

Mode automatique (PAR DÉFAUT ; ajouter --pas-max 45), bras AU REPOS au lancement : les deux
modèles sont chargés une fois (bras.py) ; demande -> cible -> compte à rebours -> modèle « échange » -> retour au repos
-> mesure -> envoi. Second essai automatique si la pièce n'est pas arrivée.
    ESPACE (fenêtre) ou Entrée seul (terminal) = ARRÊT du bras (logiciel ; l'urgence reste
        la coupure de l'alimentation)
    h = après un arrêt, passage libre : retour au repos       g = reprendre l'automatique
    p = avec --sans-tri-auto : trier une pièce défectueuse vers la poubelle
Sans demande en cours, une pièce non conforme de l'alimentation est triée seule vers la poubelle.
Une demande reçue pendant un tri est retenue et traitée dès que le bras est revenu au repos.
"""
import argparse
import os
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from pia.cellule.echange_tcp import (BLOQUE, FORMES_ROBOT, LIBRE, NOMS_ROBOT, PORT, PREPARATION,
                                     STAUBLI, ServeurEchange)
from pia.cellule.mesure_echange import (Releve, RepereEchange, SYMETRIE, VisionEchange, correspond,
                                        orientation)
from pia.commun import affichage as aff
from pia.flux.flux_masque import FluxMasque, SORTIES_DEFAUT, verifier_sorties
from pia.vision.recadrage import corrections_par_forme
from pia.robot.bras import BrasDistant, MODELES
from pia.vision.calibration import Calibration, charger_points
from pia.vision.conformite import FORMES, References
from pia.vision.masquage import Masqueur, appliquer_reglages_dossier, executer, parse_cams
from pia.vision.selection import Selection

PROGRAMMES_BRAS = {"lerobot-rollout", "lerobot-record", "lerobot-teleoperate", "lerobot-replay",
                   "lerobot-calibrate"}
ESSAIS_DEPOT = 2          # essais de dépôt avant d'alerter l'opérateur
_A_REFAIRE = object()     # la cible du flux doit être (re)choisie


def processus_bras(racine="/proc"):
    """Programmes LeRobot en cours (ceux qui peuvent faire bouger le SO-101)."""
    trouves = set()
    for fichier in Path(racine).glob("[0-9]*/cmdline"):
        try:
            args = fichier.read_bytes().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        candidats = [os.path.basename(args[0])]
        if candidats[0].startswith("python"):
            candidats += [os.path.basename(a) for a in args[1:4]]
        for nom in candidats:
            if nom.startswith("lerobot.scripts."):          # python -m lerobot.scripts.lerobot_...
                nom = nom.rsplit(".", 1)[1].replace("_", "-")
            if nom in PROGRAMMES_BRAS:
                trouves.add(nom)
    return sorted(trouves)


class Cellule:
    """Enchaîne demande, cible du flux, validation de l'opérateur, mesure et réponse. Sans
    fenêtre ni caméra propre : tick() est appelé en boucle (testable sans matériel).

    flux   : FluxMasque (choisir_forme, nouvelle_cible, image_brute, selection)
    vision : mesure_echange.VisionEchange"""

    def __init__(self, echange, flux, vision, processus=processus_bras, horloge=time.monotonic,
                 delai_none=5.0, n_mesures=8, intervalle_mesure=0.1, duree_releve=6.0,
                 periode_observation=0.33, seuil_encombrement=0.02, bras=None,
                 delai_lancement=3.0, delai_depose=1.0, tri_auto=True, vision_poubelle=None):
        self.bras = bras               # None : le modèle est lancé à la main
        self.delai_lancement = delai_lancement
        self.delai_depose = delai_depose
        self.vision_poubelle = vision_poubelle      # zone verte ; None : tri arrêté à la durée
        self._bac_avant, self._depot_tri, self._fin_tri = [], [], False
        self.suspendu = ""             # raison : plus rien d'automatique jusqu'à g
        self._tri = False              # tri d'une pièce défectueuse demandé (auto ou touche p)
        self.tri_auto = tri_auto       # sans demande : trier les pièces non conformes
        self._tentatives_tri = []      # positions (mm) des pièces dont le tri a été lancé
        self._blocage_dit = False
        self._t_invalide = None
        self._modele_en_cours = None
        self._image_prec, self._t_bouge = None, -1e9
        self._depart = None            # compte à rebours : (clé, début)
        self.echange, self.flux, self.vision = echange, flux, vision
        self.processus, self.horloge = processus, horloge
        self.delai_none, self.n_mesures = delai_none, n_mesures
        self.intervalle_mesure, self.duree_releve = intervalle_mesure, duree_releve
        self.periode_observation = periode_observation
        self.seuil = seuil_encombrement
        self.observation = None        # dernière observation de la zone (aperçu)
        self.dernier_envoi = None      # (forme, x, y, rz)
        self.message = ""              # résultat de la dernière action
        self.alerte = ""
        self._messages = deque(maxlen=100)
        self._numero = 0
        self._forme_flux = None
        self._t_cible = 0.0
        self._releve = None
        self._seq = 0
        self._t_image = -1e9
        self._t_observation = -1e9
        self._procs, self._t_procs = [], -1e9
        self._nouvelle_demande()

    def _nouvelle_demande(self):
        self._essais = 0
        self._releve = None
        self._cible_vue = False        # une cible a été trouvée : plus de NONE automatique
        self._zone_examinee = False
        self.deja_dans_zone = False
        self.message = ""
        self._lance = False            # le geste de cette demande a déjà été lancé
        self._numero_geste = None
        self._t_mesure_auto = None
        self._depart = None
        self._depose = []              # pendant le geste : (heure, x, y) de la pièce posée
        self._fin_demandee = False

    def _dire(self, message):
        self.message = message
        self._messages.append(message)

    def lire_messages(self):
        ev = list(self._messages)
        self._messages.clear()
        return ev

    def _processus(self, maintenant_obligatoire=False):
        t = self.horloge()
        if maintenant_obligatoire or t - self._t_procs >= 0.5:
            self._procs, self._t_procs = self.processus(), t
        if self.bras is not None and self.bras.en_mouvement:
            return self._procs + ["le modèle"]
        return self._procs

    @property
    def mesure_en_cours(self):
        return self._releve is not None

    # ---- actions de l'opérateur ---------------------------------------------
    def touche(self, t):
        photo = self.echange.photo()
        if t == " ":
            rien_en_cours = (self.bras is not None and self.bras.etat in ("pret", "chargement")
                             and not self._tri and self._depart is None and self._releve is None
                             and photo["etat"] != PREPARATION)
            if rien_en_cours:
                self._dire("rien à arrêter")
            else:
                self.arret_urgence("touche d'arrêt")
            return
        if t in ("h", "g", "p"):
            self._touche_auto(t, photo)
            return
        if t == "o":
            if not self.echange.confirmer_zone_libre():
                self._dire("o : rien à confirmer, la cellule n'est pas bloquée")
            return
        if t == "r":
            self._rafraichir()
            return
        if t not in ("v", "x", "n"):
            return
        if photo["etat"] != PREPARATION or photo["numero"] != self._numero:
            self._dire(f"{t} : aucune demande en préparation")
            return
        if t == "x":
            self._releve = None
            if self.echange.envoyer_none(self._numero):
                self._dire("NONE envoyé")
        elif t == "n":
            if self.bras is not None and self.bras.en_mouvement:
                self._dire("n REFUSÉ : le bras est en mouvement")
                return
            self._releve = None
            self._lance, self._t_mesure_auto, self.deja_dans_zone = False, None, False
            self.flux.nouvelle_cible()
            self._dire("nouvelle cible : vérifiez l'aperçu, puis relancez le modèle")
        elif self.bras is not None and not self.bras.pret:
            self._dire(f"v REFUSÉ : bras « {self.bras.etat} », il doit être au repos")
        elif self._releve is None:
            procs = self._processus(True)
            if procs:
                self._dire(f"REFUSÉ : {', '.join(procs)} tourne encore. Attendre la fin (bras au "
                           f"repos), puis v")
                return
            self._releve = Releve(FORMES_ROBOT[photo["forme"]], n=self.n_mesures,
                                  seuil_encombrement=self.seuil)
            self._debut_releve = self.horloge()
            self._t_mesure = -1e9
            # seules les images prises APRÈS la touche comptent
            self._seq = self.flux.image_brute(self.vision.camera)[0]
            self._dire("mesure en cours...")

    def _rafraichir(self):
        procs = self._processus(True)
        if procs:                      # on ne change pas les images pendant que le modèle les regarde
            self._dire(f"r REFUSÉ : {', '.join(procs)} tourne encore")
            return
        self._releve = None
        self.flux.rafraichir()
        self._t_cible = self.horloge()           # le délai avant NONE repart
        self._zone_examinee = self.deja_dans_zone = False
        self.observation, self._t_observation = None, -1e9
        self._dire("vue rafraîchie : vérifiez l'aperçu")

    # ---- mode automatique ------------------------------------------------------
    def arret_urgence(self, raison):
        if self.bras is None:
            self._dire("ARRÊT : la cellule ne pilote pas le bras (Ctrl+C terminal 2 ou "
                       "couper l'alimentation)")
            return
        self.bras.arreter()
        self.suspendu = raison
        self._releve, self._t_mesure_auto, self._depart, self._tri = None, None, None, False
        self._dire(f"ARRÊT ({raison}). h = retour au repos si le passage est libre, g = reprendre")

    def _touche_auto(self, t, photo):
        if self.bras is None:
            self._dire(f"{t} : indisponible avec --manuel")
        elif t == "h":
            if not photo["mouvement_autorise"]:
                self._dire("h REFUSÉ : le SO-101 ne doit pas bouger maintenant")
            elif not self.bras.repos():
                self._dire("h : le bras n'est pas arrêté hors repos")
            else:
                self._dire("retour au repos...")
        elif t == "g":
            if not self.bras.pret:
                self._dire(f"g REFUSÉ : bras « {self.bras.etat} » (h = retour au repos)")
                return
            self.suspendu = ""
            self._lance, self._essais, self._depart = False, 0, None
            self._tentatives_tri, self._blocage_dit = [], False
            self.deja_dans_zone = self._zone_examinee = False
            self._dire("automatique repris")
        elif self.suspendu:
            self._dire("p REFUSÉ : automatique suspendu, taper g d'abord")
        elif photo["etat"] != LIBRE:
            self._dire("p REFUSÉ : demande en cours ou cellule bloquée (o)")
        elif not self.bras.pret:
            self._dire(f"p REFUSÉ : bras « {self.bras.etat} »")
        else:
            self._tri, self._depart = True, None
            self._tentatives_tri, self._blocage_dit = [], False
            self._dire("tri : recherche d'une pièce défectueuse")

    def _suivre_bras(self, photo, t):
        for nom, detail in self.bras.lire_evenements():
            if nom == "pret":
                self._dire("modèles chargés, bras prêt")
            elif nom == "depart":
                self._dire(f"modèle {detail} en cours (ESPACE = arrêt)")
            elif nom == "repos":
                self._dire("bras au repos : g = reprendre l'automatique")
            elif nom == "fini" and detail == "poubelle":
                self._tri = False
                self._dire("tri terminé")
            elif nom == "fini":
                if (not self.suspendu and photo["etat"] == PREPARATION
                        and self._numero_geste == photo["numero"]):
                    self._t_mesure_auto = t + 1.0          # laisse la pièce et le bras se poser
                    self._dire("geste terminé : mesure dans 1 s")
            elif nom == "alerte":
                self._dire(f"ALERTE bras : {detail}")
            else:                                          # arret, erreur, mort
                self.suspendu = self.suspendu or detail or nom
                self._tri, self._t_mesure_auto = False, None
                self._dire(f"bras {nom} : {detail}")

    def _decompte(self, cle, t):
        """True quand la situation `cle` dure depuis delai_lancement."""
        if self._depart is None or self._depart[0] != cle:
            self._depart = (cle, t)
            self._dire(f"départ dans {self.delai_lancement:.0f} s (ESPACE = annuler)")
        if t - self._depart[1] < self.delai_lancement:
            return False
        self._depart = None
        return True

    def _automatiser(self, photo, voulue, t):
        if self.bras.en_mouvement:
            if not photo["mouvement_autorise"]:
                self.arret_urgence("la cellule interdit tout mouvement")
            elif t - self._t_image > 2.0:
                self.arret_urgence("caméra top figée")
            return
        if self.suspendu or self._releve is not None or self._processus():
            self._depart = None
            return
        etat = photo["etat"]
        verrou = self._forme_flux == voulue and self.flux.selection.verrouille
        libre = self.observation is not None and self.observation.encombrement <= self.seuil
        if etat == PREPARATION:
            if self._t_mesure_auto is not None:
                if t >= self._t_mesure_auto:
                    self._t_mesure_auto = None
                    self.touche("v")
            elif self._lance or self._essais >= ESSAIS_DEPOT or not self.bras.pret:
                self._depart = None
            elif self.deja_dans_zone:
                self._lance = True
                self.touche("v")
            elif verrou and libre and self._zone_examinee:
                if self._decompte((self._numero, self.flux.selection.cible_id), t):
                    if self.bras.lancer("echange"):
                        self._modele_en_cours = "echange"
                        self._lance, self._numero_geste = True, self._numero
                        self._depose, self._fin_demandee = [], False
            else:
                self._depart = None
        elif etat == LIBRE and self.bras.pret:
            if self.tri_auto:
                self._tri = True       # le flux passe en mode « défaut » au tour suivant
            if self._tri:
                self._trier(t)

    def _trier(self, t):
        """Aucune demande : lancer le modèle « poubelle » sur une pièce non conforme de la zone
        d'alimentation, quand rien n'y bouge. Deux essais au plus par pièce."""
        selection = self.flux.selection
        pret = self._forme_flux == "defaut" and t - self._t_cible >= 1.0
        if pret and t - self._t_cible >= 2.0:          # pièce partie : ses essais sont oubliés
            defauts = [(p["x"], p["y"]) for p in selection.inventaire() if not p["conforme"]]
            self._tentatives_tri = [q for q in self._tentatives_tri
                                    if any(np.hypot(q[0] - x, q[1] - y) <= 20 for x, y in defauts)]
        if not pret or not selection.verrouille:
            self._depart = None
            if not self.tri_auto and t - self._t_cible >= max(self.delai_none, 5.0):
                self._tri = False
                self._dire("tri abandonné : aucune pièce défectueuse trouvée")
            return
        cible = selection.cible()
        valable = (cible is not None and not cible["conforme"]
                   and self.vision.calib.dans_zone((cible["x"], cible["y"])))
        if valable:
            essais = sum(np.hypot(x - cible["x"], y - cible["y"]) <= 20
                         for x, y in self._tentatives_tri)
            if essais >= ESSAIS_DEPOT:
                valable = False
                if not self._blocage_dit:
                    self._blocage_dit = True
                    self._dire(f"ALERTE tri : pièce toujours là après {essais} essais, laissée "
                               f"(la déplacer, ou g)")
        if not valable:                        # pièce disparue ou refusée : en choisir une autre
            self._depart = None
            if self._t_invalide is None:
                self._t_invalide = t
            elif t - self._t_invalide >= 2.0:
                self._t_invalide = None
                self.flux.nouvelle_cible()
            return
        self._t_invalide = None
        if t - self._t_bouge < 1.0:            # une main dans l'alimentation : on attend
            self._depart = None
        elif self._decompte(("tri", selection.cible_id), t):
            avant = self._voir_poubelle()          # pièces déjà jetées, bras encore au repos
            if self.bras.lancer("poubelle"):
                self._bac_avant, self._depot_tri, self._fin_tri = avant, [], False
                self._modele_en_cours, self._blocage_dit = "poubelle", False
                self._tentatives_tri.append((cible["x"], cible["y"]))

    def _voir_poubelle(self):
        image = self.flux.image_brute(self.vision.camera)[1]
        if self.vision_poubelle is None or image is None:
            return []
        return [(p["x"], p["y"]) for p in self.vision_poubelle.observer(image).pieces]

    def _guetter_tri(self, image, t):
        """Pendant le geste « poubelle » : une NOUVELLE pièce est dans la zone verte, immobile, et
        le bras n'y est plus -> fin du geste. Sinon le geste va jusqu'à sa durée maximale."""
        if (self.vision_poubelle is None or self._fin_tri or self.suspendu
                or not self.bras.en_mouvement or self._modele_en_cours != "poubelle"):
            return
        obs = self.vision_poubelle.observer(image)
        neuves = [(p["x"], p["y"]) for p in obs.pieces
                  if all(np.hypot(p["x"] - x, p["y"] - y) > 15 for x, y in self._bac_avant)]
        if obs.encombrement > self.seuil or not neuves:
            self._depot_tri = []
            return
        x, y = neuves[0]
        if self._depot_tri and np.hypot(x - self._depot_tri[0][1], y - self._depot_tri[0][2]) > 3:
            self._depot_tri = []
        self._depot_tri.append((t, x, y))
        if len(self._depot_tri) >= 3 and t - self._depot_tri[0][0] >= self.delai_depose:
            self._fin_tri = True
            self.bras.terminer()
            self._dire("pièce jetée : fin du geste, retour au repos")

    def _guetter_mouvement(self, image, t):
        """Note l'heure du dernier changement dans la zone d'alimentation (main, pièce posée)."""
        calib = self.vision.calib
        if calib.zone is None:
            return
        floue = cv2.GaussianBlur(image, (5, 5), 0)
        coins = calib.vers_image(self.vision.camera, calib.zone, (image.shape[1], image.shape[0]))
        zone = np.zeros(image.shape[:2], np.uint8)
        cv2.fillPoly(zone, [np.round(coins).astype(np.int32)], 255)
        if self._image_prec is not None and zone.any():
            change = (cv2.absdiff(floue, self._image_prec).max(axis=2) > 25) & (zone > 0)
            if change.sum() > 0.004 * (zone > 0).sum():
                self._t_bouge = t
        self._image_prec = floue

    def _guetter_depose(self, forme, t):
        """Pendant le geste « échange » : la pièce demandée est dans la zone, immobile, et le bras
        n'y est plus -> fin du geste. La mesure et l'envoi suivent le retour au repos."""
        photo = self.echange.photo()
        if (self._fin_demandee or self.suspendu or not self.bras.en_mouvement
                or photo["etat"] != PREPARATION or photo["numero"] != self._numero_geste):
            return
        obs = self.observation
        vues = [p for p in obs.pieces if correspond(p, forme)]
        if obs.encombrement > self.seuil or len(vues) != 1:
            self._depose = []
            return
        x, y = vues[0]["x"], vues[0]["y"]
        if self._depose and np.hypot(x - self._depose[0][1], y - self._depose[0][2]) > 3:
            self._depose = []
        self._depose.append((t, x, y))
        if len(self._depose) >= 3 and t - self._depose[0][0] >= self.delai_depose:
            self._fin_demandee = True
            self.bras.terminer()
            self._dire("pièce déposée : fin du geste, retour au repos")

    # ---- boucle ----------------------------------------------------------------
    def tick(self):
        photo = self.echange.photo()
        etat, t = photo["etat"], self.horloge()
        if self.bras is not None:
            self._suivre_bras(photo, t)
        procs = self._processus()
        if etat == PREPARATION and photo["numero"] != self._numero:
            self._numero = photo["numero"]
            self._nouvelle_demande()
            self._forme_flux = _A_REFAIRE
            if self.bras is None:
                self._dire(f"demande {photo['forme']} : lancer ./scripts/rollout_echange.sh, puis v")
            else:
                self._tri = False
                if self.bras.en_mouvement and self._modele_en_cours == "poubelle":
                    self._dire(f"demande {photo['forme']} retenue : lancée après le tri en cours")
                else:
                    self._dire(f"demande {photo['forme']}")
        if etat != PREPARATION:
            self._releve = None
        if etat == PREPARATION:
            voulue = FORMES_ROBOT[photo["forme"]]
        else:
            voulue = "defaut" if self._tri and etat == LIBRE else None
        # on ne change pas les images pendant que le modèle les regarde
        if voulue != self._forme_flux and not procs:
            self.flux.choisir_forme(voulue)
            self._forme_flux, self._t_cible = voulue, t

        alerte = ""
        if procs and not photo["mouvement_autorise"]:
            alerte = (f"ARRÊTEZ LE SO-101 : {', '.join(procs)} tourne alors que "
                      + ("le Stäubli a la zone" if etat == STAUBLI else "la cellule est bloquée"))
        if alerte and alerte != self.alerte:
            self._messages.append(alerte)
        self.alerte = alerte

        seq, image = self.flux.image_brute(self.vision.camera)
        nouvelle = seq != self._seq
        if nouvelle:
            self._seq, self._t_image = seq, t

        if self._releve is not None:
            self._mesurer(nouvelle, image, t, procs)
        elif nouvelle and t - self._t_observation >= self.periode_observation:
            self._observer(image, t)
            if self.bras is not None:
                self._guetter_tri(image, t)
            if etat == PREPARATION:
                self._examiner(voulue, t, procs)
                if self.bras is not None:
                    self._guetter_depose(voulue, t)
        if self.bras is not None:
            self._automatiser(self.echange.photo(), voulue, t)

    def _observer(self, image, t):
        if self.bras is not None:
            self._guetter_mouvement(image, t)
        self.observation = self.vision.observer(image)
        self._t_observation = t

    def _examiner(self, forme, t, procs):
        """Pendant la préparation : pièce déjà dans la zone ? aucune pièce disponible (NONE) ?"""
        obs = self.observation
        presente = any(correspond(p, forme) for p in obs.pieces)
        if not self._zone_examinee and obs.encombrement <= self.seuil:
            self._zone_examinee = True
            if presente:
                self.deja_dans_zone = self._cible_vue = True
                self._dire(f"{NOMS_ROBOT[forme]} déjà dans la zone : NE PAS lancer le modèle, "
                           f"bras au repos puis v")
        if self._forme_flux != forme or self._cible_vue:
            return
        if self.flux.selection.verrouille:
            self._cible_vue = True
        elif (self.delai_none > 0 and t - self._t_cible >= self.delai_none and not procs
              and self._zone_examinee and obs.encombrement <= self.seuil and not presente):
            vues = ", ".join(f"{p['forme']} {p['couleur']}" + ("" if p["conforme"] else " (défaut)")
                             for p in self.flux.selection.inventaire()) or "aucune pièce"
            if self.echange.envoyer_none(self._numero):
                self._dire(f"NONE envoyé : pas de {NOMS_ROBOT[forme]} conforme disponible "
                           f"(vu : {vues})")

    def _mesurer(self, nouvelle, image, t, procs):
        if procs:
            self._releve = None
            self._dire(f"mesure abandonnée : {', '.join(procs)} vient de démarrer")
        elif nouvelle and t - self._t_mesure >= self.intervalle_mesure:
            self._t_mesure = t
            self._observer(image, t)
            self._releve.ajouter(self.observation)
            if self._releve.complet:
                self._conclure()
        elif t - self._debut_releve > self.duree_releve:
            self._releve = None
            self._dire("mesure abandonnée : pas assez d'images (caméra top figée ?)")

    def _conclure(self):
        releve, self._releve = self._releve, None
        r = releve.resultat()
        if r.ok:
            procs = self._processus(True)
            if procs:
                self._dire(f"REFUSÉ : {', '.join(procs)} tourne encore")
            elif self.echange.envoyer_coordonnees(self._numero, r.x, r.y, r.rz):
                self.dernier_envoi = (NOMS_ROBOT[releve.forme], r.x, r.y, r.rz)
                self._dire(f"envoyé : {NOMS_ROBOT[releve.forme]} X={r.x:.1f} Y={r.y:.1f} "
                           f"RZ={r.rz:.1f}" + "".join(f" [{m}]" for m in r.remarques))
        elif r.absente:
            self._essais += 1
            if self._essais < ESSAIS_DEPOT and self.bras is not None and not self.suspendu:
                self._lance, self.deja_dans_zone = False, False
                self.flux.nouvelle_cible()
                self._dire(f"{r.raison}. Second essai automatique")
            elif self._essais < ESSAIS_DEPOT:
                self._dire(f"{r.raison}. Second essai : n (nouvelle cible), relancer le modèle, v")
            else:
                self._dire(f"ALERTE : {self._essais} essais ratés, rien n'est envoyé. {r.raison}. "
                           f"Vérifier la zone puis v, ou x = NONE")
        else:
            self._dire(f"mesure refusée : {r.raison}. Corriger puis v")

    # ---- texte de l'aperçu ----------------------------------------------------
    def consigne(self):
        photo = self.echange.photo()
        etat = photo["etat"]
        if etat == BLOQUE:
            return f"{photo['raison']}. Taper o si le Stäubli est hors de la zone"
        if etat == STAUBLI:
            return f"Le Stäubli a la zone ({photo['forme']}) : NE PAS BOUGER LE SO-101"
        bras_a_signaler = self.bras is not None and (        # tri : départ, mouvement, arrêt
            self.bras.en_mouvement or self.suspendu or self._depart is not None)
        if etat == LIBRE and not bras_a_signaler:
            return "En attente d'une demande" if photo["connecte"] else "Robot non connecté"
        if self.mesure_en_cours:
            return "Mesure en cours : ne rien toucher"
        if self.bras is not None:
            if self.bras.en_mouvement:
                if etat == PREPARATION and self._modele_en_cours == "poubelle":
                    return f"TRI EN COURS, demande {photo['forme']} retenue : ESPACE = arrêt"
                return "BRAS EN MOUVEMENT : ESPACE = arrêt"
            if self.suspendu:
                return f"ARRÊT ({self.suspendu}) : h = retour au repos, g = reprendre"
            if self.bras.etat == "chargement":
                return "Chargement des modèles..."
            if self._depart is not None:
                reste = max(self.delai_lancement - (self.horloge() - self._depart[1]), 0)
                return f"DÉPART DU BRAS dans {reste:.0f} s : ESPACE = annuler"
            return f"Demande {photo['forme']} : automatique"
        if self._procs:
            return "Modèle en cours : attendre la fin (bras au repos), puis v"
        if self.deja_dans_zone:
            return f"{photo['forme']} déjà dans la zone : bras au repos, taper v"
        return f"Demande {photo['forme']} : lancer le modèle, puis v quand le bras est au repos"


# --------------------------------------------------------------------------- #
# Aperçu
# --------------------------------------------------------------------------- #
COULEURS_ETAT = {BLOQUE: aff.ROUGE, STAUBLI: aff.ROUGE, PREPARATION: aff.ORANGE, LIBRE: aff.VERT}
TITRES_ETAT = {STAUBLI: "STAUBLI DANS LA ZONE", PREPARATION: "DEMANDE {forme}", LIBRE: "LIBRE",
               BLOQUE: "BLOQUE"}
N_EVENEMENTS = 2           # lignes d'historique dans le bandeau (hauteur fixe : pas de saut)


def dessiner_zone(image, vision, observation):
    """Sur une image BRUTE de `top` : zone d'échange, axes de fEchange et pièces mesurées."""
    img = image.copy()
    calib, repere, cam = vision.calib, vision.repere, vision.camera
    taille = (img.shape[1], img.shape[0])

    def px(points_table):
        return np.round(calib.vers_image(cam, points_table, taille)).astype(int)

    cv2.polylines(img, [px(repere.coins_table()).reshape(-1, 1, 2)], True, aff.BLEU, 2)
    for bout, nom, couleur in (((40, 0), "X", aff.ROUGE), ((0, 40), "Y", aff.VERT)):
        o, b = px(repere.vers_table([(0, 0), bout]))
        cv2.arrowedLine(img, o.tolist(), b.tolist(), couleur, 2, tipLength=0.2)
        aff.etiquette(img, nom, (b[0] + 4, b[1]), couleur)
    if observation is None:
        return img
    for p in observation.pieces:
        c = px([p["table"]])[0]
        cv2.drawMarker(img, c.tolist(), aff.NOIR, cv2.MARKER_CROSS, 10, 1)
        nom = NOMS_ROBOT.get(p["forme"], p["forme"])
        rz = orientation(p["forme"], p["points"])
        if p["forme"] in SYMETRIE:
            a = np.radians(90 - rz)              # RZ est horaire, 0 = vers +Y
            bout = p["table"] + 28 * (np.cos(a) * repere.ex + np.sin(a) * repere.ey)
            cv2.arrowedLine(img, c.tolist(), px([bout])[0].tolist(), aff.NOIR, 2, tipLength=0.25)
        aff.etiquette(img, f"{nom} X={p['x']:.1f} Y={p['y']:.1f} RZ={rz:.0f}",
                      (c[0] - 110, c[1] + 40), aff.BLEU)
    aff.etiquette(img, f"zone encombree : {observation.encombrement:.1%}", (8, img.shape[0] - 8),
                  aff.BLEU)
    return img


def composer(flux, cellule, evenements, echelle=0.7):
    """Image de l'aperçu : bandeau d'état, caméras masquées (ce que voit le modèle) et vue `top`
    brute avec la zone d'échange."""
    vues = []
    for nom, _ in flux.cams:
        image = flux.etat[nom]["image"]
        vues.append(aff.vue_vide(f"{nom} : pas d'image") if image is None
                    else aff.nommer_vue(image.copy(), nom, "vu par le modele"))
    brute = flux.image_brute(cellule.vision.camera)[1]
    vues.append(aff.vue_vide("top : pas d'image") if brute is None else aff.nommer_vue(
        dessiner_zone(brute, cellule.vision, cellule.observation), "top brute", "zone d'echange",
        aff.BLEU))

    photo = cellule.echange.photo()
    lignes = [(cellule.alerte, aff.ROUGE) if cellule.alerte else (cellule.message or " ", None)]
    historique = list(evenements)[-N_EVENEMENTS:]
    lignes += [(l, None) for l in [" "] * (N_EVENEMENTS - len(historique)) + historique]
    touches = ["[o] zone libre   [v] mesurer et envoyer   [n] nouvelle cible   [x] NONE   "
               "[r] rafraichir   [q] quitter"]
    if cellule.bras is not None:
        touches.insert(0, "[espace] ARRET DU BRAS   [h] retour au repos   [g] reprendre   "
                          "[p] poubelle")
    return aff.fenetre(vues, TITRES_ETAT[photo["etat"]].format(forme=photo["forme"]),
                       COULEURS_ETAT[photo["etat"]], lignes, touches, cellule.consigne(),
                       colonnes=2, echelle=echelle)


# --------------------------------------------------------------------------- #
def lancer(args):
    # Par défaut OpenCV lance un fil par cœur pour chaque petite opération : trois flux caméra
    # occupaient ~5 cœurs en attente et ralentissaient la boucle du bras. 2 fils : même durée.
    cv2.setNumThreads(2)
    cams = parse_cams(args.cams)
    sorties = dict(parse_cams(args.sorties))
    if args.camera_ref not in dict(cams):
        raise SystemExit(f"La caméra '{args.camera_ref}' (vue de dessus) doit être dans --cams")
    verifier_sorties(cams, sorties)
    if args.auto:
        if not args.port_bras:
            raise SystemExit("mode auto : port du bras absent (source local.env ou --port-bras ; "
                             "--manuel pour ne pas piloter le bras)")
        if processus_bras():
            raise SystemExit(f"mode auto : {', '.join(processus_bras())} tourne déjà, l'arrêter")
    appliquer_reglages_dossier(args.fonds, dict(cams))
    masqueur = Masqueur.charger(args.fonds)
    calib = Calibration.charger(args.fonds)
    refs = References.charger(args.fonds)
    try:
        repere = RepereEchange.depuis_points(charger_points(args.fonds)["points"])
        vision = VisionEchange(masqueur, calib, refs, repere, args.camera_ref,
                               args.hauteur_camera, args.epaisseur)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    try:
        bac = RepereEchange.depuis_points(charger_points(args.fonds)["points"], "vert")
        vision_poubelle = VisionEchange(masqueur, calib, refs, bac, args.camera_ref,
                                        args.hauteur_camera, args.epaisseur)
    except ValueError as e:
        vision_poubelle = None
        print(f"[ATTENTION] zone verte inutilisable ({e}) : le tri durera --duree secondes")
    print(f"[cellule] zone d'échange : {repere.largeur:.0f} x {repere.hauteur:.0f} mm")
    if args.hauteur_camera is None:
        print("[ATTENTION] pas de correction de hauteur (--hauteur-camera et --epaisseur) : "
              "positions décalées de quelques mm")
    manquantes = [f for f in FORMES if refs.modele(f) is None]
    if manquantes:
        print(f"[ATTENTION] formes non apprises : {', '.join(manquantes)} (pia-conformite apprendre)")
    selection = Selection(masqueur, calib, refs, camera_ref=args.camera_ref)
    flux = FluxMasque(masqueur, cams, sorties, forme=None, detection_hz=args.detection_hz,
                      selection=selection, asynchrone=True)
    flux.corrections = corrections_par_forme({nom: masqueur.fonds[nom] for nom, _ in cams},
                                             args.recaler_echange, args.recaler_poubelle)
    try:
        serveur = ServeurEchange(args.host, args.port)
    except OSError as e:
        raise SystemExit(f"Port {args.port} indisponible ({e}) : un autre serveur tourne ?") from e
    try:
        flux.demarrer()
    except BaseException:
        serveur.server_close()
        raise
    serveur.demarrer()
    bras = None
    if args.auto:
        bras = BrasDistant(["--port", args.port_bras, "--pas-max", str(args.pas_max),
                            "--duree", str(args.duree), "--modele-echange", args.modele_echange,
                            "--modele-poubelle", args.modele_poubelle,
                            "--cameras", *(f"{nom}={i}" for nom, i in sorties.items())])
        print(f"[cellule] AUTOMATIQUE : le bras bougera seul (max_relative_target="
              f"{args.pas_max:g}). ESPACE ou Entrée seul = arrêt")
    cellule = Cellule(serveur.echange, flux, vision, delai_none=args.delai_none,
                      seuil_encombrement=args.seuil_encombrement, bras=bras,
                      vision_poubelle=vision_poubelle,
                      delai_lancement=args.delai_lancement, tri_auto=not args.sans_tri_auto)
    print(f"[cellule] serveur TCP sur {args.host}:{args.port} | caméras virtuelles : "
          + ", ".join(f"{nom} -> /dev/video{sorties[nom]}" for nom, _ in cams))
    print("[cellule] touches (+ Entrée) : o v n x r q" + (" h g p" if args.auto else ""))

    touches = queue.Queue()

    def lire_terminal():
        for ligne in sys.stdin:
            t = ligne.strip().lower()[:1] or " "          # Entrée seul = arrêt
            if t == " " and bras is not None:
                bras.arreter()                            # sans attendre la boucle
            touches.put(t)

    threading.Thread(target=lire_terminal, daemon=True).start()
    evenements = deque(maxlen=3)
    quitter_demande, t_rendu, flux_mort, t_ping = -1e9, 0.0, False, 0.0
    try:
        while True:
            if bras is not None and time.monotonic() - t_ping >= 0.4:
                t_ping = time.monotonic()
                bras.ping()
            while not touches.empty():
                t = touches.get()
                if t == "q":
                    if (serveur.echange.photo()["etat"] == STAUBLI
                            and time.monotonic() - quitter_demande > 5):
                        quitter_demande = time.monotonic()
                        print("[cellule] le Stäubli a la zone : retaper q pour quitter quand même")
                        continue
                    return
                cellule.touche(t)
            cellule.tick()
            for ligne in serveur.echange.lire_evenements():
                evenements.append(ligne)
                print(f"[echange] {ligne}")
            for ligne in cellule.lire_messages():
                print(f"[cellule] {ligne}")
            for ligne in selection.lire_evenements():
                print(f"[flux] {ligne}")
            if not flux_mort and not flux.complet():
                flux_mort = True
                print("[ALERTE] un flux caméra s'est arrêté (voir l'erreur ci-dessus) : relancer "
                      "la cellule quand le Stäubli est hors de la zone")
                if bras is not None:
                    cellule.arret_urgence("un flux caméra s'est arrêté")
            if args.sans_apercu:
                time.sleep(0.03)
                continue
            if time.monotonic() - t_rendu >= 0.1:        # 10 img/s : le flux garde le processeur
                t_rendu = time.monotonic()
                cv2.imshow("cellule P-IA", composer(flux, cellule, evenements, args.echelle))
            t = cv2.waitKey(30) & 0xFF
            if t in (10, 13) and not (bras is not None and bras.en_mouvement):
                pass                                      # Entrée après une lettre : sans effet
            elif t in (10, 13, 27, 32):                   # Entrée, Échap, Espace
                if bras is not None:
                    bras.arreter()
                touches.put(" ")
            elif t != 255:
                touches.put(chr(t).lower())
    except KeyboardInterrupt:
        pass
    finally:
        if bras is not None:
            bras.fermer()                  # avant le flux : le pilote lit les caméras virtuelles
        serveur.arreter()
        flux.arreter()
        if not args.sans_apercu:
            cv2.destroyAllWindows()


def analyseur():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cams", nargs="+", required=True,
                    help="VRAIES caméras, nom=index (ex. side=2 top=4 angle45=6)")
    ap.add_argument("--sorties", nargs="+", default=SORTIES_DEFAUT,
                    help="caméras VIRTUELLES (lues aussi par le modèle), nom=index")
    ap.add_argument("--fonds", default="fonds/")
    ap.add_argument("--camera-ref", default="top")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--detection-hz", type=float, default=3.0)
    ap.add_argument("--delai-none", type=float, default=5.0,
                    help="secondes sans pièce disponible avant d'envoyer NONE (0 = jamais, touche x)")
    ap.add_argument("--seuil-encombrement", type=float, default=0.02,
                    help="part de la zone d'échange pouvant différer du fond (bras au-dessus ?)")
    ap.add_argument("--hauteur-camera", type=float, default=os.environ.get("HAUTEUR_CAMERA") or None,
                    help="mm, de la table à l'objectif de top (défaut : $HAUTEUR_CAMERA)")
    ap.add_argument("--epaisseur", type=float, default=os.environ.get("EPAISSEUR") or None,
                    help="mm, épaisseur des pièces (défaut : $EPAISSEUR)")
    ap.add_argument("--echelle", type=float, default=0.7, help="taille de l'aperçu")
    ap.add_argument("--sans-apercu", action="store_true")
    ap.add_argument("--recaler-echange", action=argparse.BooleanOptionalAction, default=True,
                    help="pendant l'échange, décaler les images au cadrage d'entraînement de la "
                         "forme demandée (défaut : oui)")
    ap.add_argument("--recaler-poubelle", action=argparse.BooleanOptionalAction, default=True,
                    help="pendant le tri, décaler les images au cadrage « poubelle » (défaut : oui)")
    ap.add_argument("--verbeux", action="store_true", help="messages du décodeur JPEG")
    ap.add_argument("--auto", action="store_true", default=True,
                    help="(par défaut) la cellule pilote le bras : tout s'enchaîne seul "
                         "(ESPACE = arrêt)")
    ap.add_argument("--manuel", dest="auto", action="store_false",
                    help="le modèle est lancé à la main ; la cellule ne commande pas le bras")
    ap.add_argument("--port-bras", default=os.environ.get("PORT_FOLLOWER"),
                    help="port du follower (défaut : $PORT_FOLLOWER)")
    ap.add_argument("--pas-max", type=float, default=10.0, help="max_relative_target (mode auto)")
    ap.add_argument("--duree", type=float, default=30.0, help="durée d'un geste en s (mode auto)")
    ap.add_argument("--sans-tri-auto", action="store_true",
                    help="ne pas trier seul les pièces non conformes quand rien n'est demandé "
                         "(touche p à la place)")
    ap.add_argument("--delai-lancement", type=float, default=3.0,
                    help="secondes entre cible choisie et départ du bras (mode auto)")
    ap.add_argument("--modele-echange", default=MODELES["echange"][0])
    ap.add_argument("--modele-poubelle", default=MODELES["poubelle"][0])
    return ap


def main():
    executer(lancer, analyseur().parse_args())


if __name__ == "__main__":
    main()
