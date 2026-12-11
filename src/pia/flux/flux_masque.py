"""
flux_masque.py - caméras virtuelles masquées pour LeRobot (téléopération, enregistrement, inférence).

Lit les vraies caméras, efface les pièces non ciblées (masquage.py) et publie le résultat sur des
caméras virtuelles v4l2loopback (/dev/video10, 11, 12...). lerobot-teleoperate et lerobot-record
lisent ces caméras virtuelles comme des webcams : rien à modifier dans LeRobot, seuls les index
changent. Le robot voit ainsi exactement les mêmes images à l'enregistrement et à l'inférence.

Prérequis (une fois par démarrage du PC pour modprobe) : voir docs/flux_masque.md
    sudo modprobe v4l2loopback devices=3 video_nr=10,11,12 \\
        card_label="side_masque,top_masque,angle45_masque" exclusive_caps=1
    pip install pyvirtualcam

Lancement (index des vraies caméras à vérifier à chaque installation) :
    pia-flux --cams side=2 top=4 angle45=6 --sorties side=10 top=11 angle45=12 \\
                          --forme triangle

Commandes pendant le flux (taper la lettre puis Entrée dans ce terminal, ou dans la fenêtre
d'aperçu avec --apercu) :
    t = triangle, r = rond, h = hexagone, e = étoile   -> une pièce CONFORME de cette forme
    d = une pièce DÉFECTUEUSE (pour le modèle « poubelle »)
    n = nouvelle cible, même mode (à faire après avoir replacé les pièces)
    a = aucune (toutes les pièces effacées)
    b = brut (flux sans masquage, pour comparer)       m = revenir au masquage
    q = quitter
"""
import argparse
import sys
import threading
import time

import cv2
import numpy as np

from pia.commun import affichage as aff
from pia.vision.calibration import Calibration
from pia.vision.conformite import FORMES as NOMS_FORMES, References
from pia.vision.masquage import (FPS, HAUTEUR, LARGEUR, Masqueur, appliquer_reglages_dossier,
                                 choisir_cible, executer, ouvrir_camera, parse_cams)
from pia.vision.recadrage import corrections_par_forme, recaler
from pia.vision.selection import Selection

FORMES = {"t": "triangle", "r": "rond", "h": "hexagone", "e": "etoile", "d": "defaut"}
SORTIES_DEFAUT = ["side=10", "top=11", "angle45=12"]


def verifier_sorties(cams, sorties):
    """Arrête si un index sert à la fois de vraie caméra et de caméra virtuelle."""
    collisions = {i for _, i in cams} & set(sorties.values())
    if collisions:
        raise SystemExit(f"Index utilisé à la fois en entrée et en sortie : {sorted(collisions)}")


# --------------------------------------------------------------------------- #
# Sortie vers une caméra virtuelle
# --------------------------------------------------------------------------- #
class SortieVirtuelle:
    """Caméra virtuelle v4l2loopback alimentée en images BGR (via pyvirtualcam)."""

    def __init__(self, index, largeur=LARGEUR, hauteur=HAUTEUR, fps=FPS):
        try:
            import pyvirtualcam
        except ImportError as e:
            raise SystemExit("pyvirtualcam manquant : pip install pyvirtualcam") from e
        device = f"/dev/video{index}"
        try:
            self.cam = pyvirtualcam.Camera(largeur, hauteur, fps, device=device,
                                           fmt=pyvirtualcam.PixelFormat.BGR)
        except Exception as e:  # noqa: BLE001 - message clair pour l'utilisateur
            raise SystemExit(
                f"Impossible d'ouvrir la caméra virtuelle {device} : {e}\n"
                f"Le module v4l2loopback est-il chargé ? (voir docs/flux_masque.md, "
                f"`sudo modprobe v4l2loopback ...`)") from e

    def envoyer(self, image_bgr):
        self.cam.send(image_bgr)

    def fermer(self):
        self.cam.close()


# --------------------------------------------------------------------------- #
# Stabilisation des détections dans le temps
# --------------------------------------------------------------------------- #
class Suivi:
    """Relie les détections d'une exécution à l'autre pour éviter les clignotements.

    Sans mémoire, une pièce ratée UNE fois par le détecteur (reflet, ombre du bras, seuil de
    teinte) réapparaît pendant 0,2 s, et une pièce dont la forme est devinée tantôt « étoile »
    tantôt « rond » est tour à tour montrée et effacée. Ici :
      - une pièce non revue reste effacée pendant `oublier` détections ;
      - sa forme est le vote majoritaire des `memoire` dernières détections ;
      - chaque pièce garde un identifiant (sert à ne pas changer de cible en cours de route).
    """

    def __init__(self, oublier=4, memoire=5, distance=30.0):
        self.oublier = oublier
        self.memoire = memoire
        self.distance = distance
        self.pistes = []
        self._prochain = 0

    @staticmethod
    def _centre(b):
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)

    def maj(self, detections):
        paires = []
        for i, p in enumerate(self.pistes):
            cp = self._centre(p["boite"])
            for j, d in enumerate(detections):
                cd = self._centre(d["boite"])
                dist = float(np.hypot(cp[0] - cd[0], cp[1] - cd[1]))
                if dist <= self.distance:
                    paires.append((dist, i, j))
        pris_p, pris_d = set(), set()
        for dist, i, j in sorted(paires):
            if i in pris_p or j in pris_d:
                continue
            pris_p.add(i)
            pris_d.add(j)
            p, d = self.pistes[i], detections[j]
            p["boite"], p["conforme"], p["conf"], p["rates"] = d["boite"], d["conforme"], d.get("conf", 1.0), 0
            p["teinte"] = d.get("teinte")
            p["formes"] = (p["formes"] + [d["forme"]])[-self.memoire:]
        for i, p in enumerate(self.pistes):
            if i not in pris_p:
                p["rates"] += 1
        for j, d in enumerate(detections):
            if j not in pris_d:
                self.pistes.append({"id": self._prochain, "boite": d["boite"],
                                    "conforme": d["conforme"], "conf": d.get("conf", 1.0),
                                    "formes": [d["forme"]], "rates": 0, "teinte": d.get("teinte")})
                self._prochain += 1
        self.pistes = [p for p in self.pistes if p["rates"] <= self.oublier]
        return [{"id": p["id"], "boite": p["boite"], "conforme": p["conforme"], "conf": p["conf"],
                 "teinte": p["teinte"], "forme": max(set(p["formes"]), key=p["formes"].count)}
                for p in self.pistes]


# --------------------------------------------------------------------------- #
# Flux masqué
# --------------------------------------------------------------------------- #
class FluxMasque:
    """Masquage en continu de plusieurs caméras.

    Utilisable depuis un autre programme (futur orchestrateur relié à P-Robo) :
        flux = FluxMasque(masqueur, cams, sorties, forme="triangle"); flux.demarrer()
        flux.choisir_forme("etoile")   # changement à chaud
        flux.arreter()

    La détection des pièces (lente) n'est refaite que `detection_hz` fois par seconde ; entre
    deux détections, les boîtes précédentes servent à l'effacement (rapide), fait sur chaque image.
    """

    def __init__(self, masqueur, cams, sorties, forme="triangle", detection_hz=5.0,
                 ouvrir=ouvrir_camera, creer_sortie=SortieVirtuelle, horloge=time.monotonic,
                 selection=None, asynchrone=False):
        """asynchrone : True = la détection (30 à 40 ms) tourne dans un fil à part ; les images
        continuent d'être effacées avec la dernière consigne (le flux garde ses 30 img/s).
        False (défaut, tests) = détection dans la boucle de l'image, ordre déterministe.
        selection : objet selection.Selection (cible choisie sur `top`, forme/taille/couleur
        jugées, correspondance entre caméras). Sans lui, ancien détecteur par couleur, caméra
        par caméra (une pièce de chaque couleur sur la table)."""
        manquants = [nom for nom, _ in cams if nom not in masqueur.fonds]
        if manquants:
            raise SystemExit(f"Pas de fond pour : {', '.join(manquants)} "
                             f"(lancez d'abord : pia-masquage capture ...)")
        sans_sortie = [nom for nom, _ in cams if nom not in sorties]
        if sans_sortie:
            raise SystemExit(f"Pas de caméra virtuelle pour : {', '.join(sans_sortie)} (--sorties)")
        self.masqueur = masqueur
        self.selection = selection
        if selection is not None:
            selection.definir(forme)
        self.cams = cams
        self.sorties = sorties
        self.periode_detection = 1.0 / detection_hz if detection_hz > 0 else 0.0
        self.asynchrone = asynchrone
        self._generation = 0       # +1 à chaque changement de forme/cible : jette les détections périmées
        self.ouvrir = ouvrir
        self.creer_sortie = creer_sortie
        self.horloge = horloge
        self.diagnostic = False                 # True : affiche dans le terminal ce que voit le détecteur
        self.corrections = {}      # {forme: {camera: matrice}}, voir corrections_par_forme
        self.verrou = threading.Lock()
        self._forme = forme
        self._brut = False
        self._stop = threading.Event()
        self._fils = []
        # état par caméra : dernières détections, date de la dernière détection, dernière image
        self.etat = {nom: {"detections": [], "t_det": -1e9, "image": None, "cible": None,
                           "cible_id": None, "suivi": Suivi(), "n": 0, "ms": 0.0}
                     for nom, _ in cams}

    # ---- commandes (thread-safe) -------------------------------------------
    def _invalider(self):
        """(verrou tenu) Détections en cours périmées, nouvelle détection à l'image suivante."""
        self._generation += 1
        for e in self.etat.values():
            e["t_det"] = -1e9

    def choisir_forme(self, forme):
        """forme : "triangle", "rond", "hexagone", "etoile", "defaut" (avec selection) ou None."""
        with self.verrou:
            self._forme = forme
            self._invalider()
        if self.selection is not None:
            self.selection.definir(forme)
        print(f"[flux] pièce visible : {forme or 'aucune'}")

    def nouvelle_cible(self):
        if self.selection is not None:
            self.selection.nouvelle_cible()
            with self.verrou:
                self._invalider()
            print(f"[flux] nouvelle cible ({self.forme or 'aucune'})")

    def rafraichir(self):
        """Repart de zéro avec la même forme : pièces oubliées, nouvelle détection immédiate."""
        if self.selection is None:
            return
        self.selection.rafraichir()
        with self.verrou:
            self._invalider()
        print("[flux] vue rafraîchie")

    def choisir_piece(self, pid):
        """Mode manuel : montre la pièce n° pid (numéros : commande l), sans jugement du logiciel."""
        if self.selection is None:
            print("[flux] choix manuel indisponible sans sélection (caméra de référence absente)")
            return
        with self.verrou:
            self._forme = "manuel"
            self._invalider()
        print(f"[flux] {self.selection.choisir_piece(pid)}")

    def lister_pieces(self):
        if self.selection is None:
            return
        lignes = self.selection.liste()
        print("[flux] pièces vues :" + ("".join("\n   " + l for l in lignes) if lignes else " aucune"))

    def mode_brut(self, actif):
        with self.verrou:
            self._brut = actif
        print(f"[flux] {'flux BRUT (sans masquage)' if actif else 'masquage actif'}")

    @property
    def forme(self):
        with self.verrou:
            return self._forme

    @property
    def brut(self):
        with self.verrou:
            return self._brut

    def image_brute(self, nom):
        """(numéro, dernière image NON masquée) de la caméra, ou (0, None). Le numéro change à
        chaque nouvelle lecture réussie : il distingue une image neuve d'une caméra figée."""
        return self.etat[nom].get("brute", (0, None))

    # ---- traitement d'une image (testable sans matériel) -------------------
    def traiter(self, nom, frame):
        """Renvoie l'image à publier pour la caméra `nom`."""
        e = self.etat[nom]
        if self.brut:
            e["cible"] = None
            return frame
        maintenant = self.horloge()
        if self.selection is not None:
            return self._traiter_selection(nom, frame, e, maintenant)
        if maintenant - e["t_det"] >= self.periode_detection:
            e["detections"] = e["suivi"].maj(self.masqueur.detecter(nom, frame))
            e["t_det"] = maintenant
            if self.diagnostic:
                sig = [(d["forme"], round(d["teinte"] or 0), d["boite"]) for d in e["detections"]]
                if [x[:2] for x in sig] != e.get("sig"):
                    e["sig"] = [x[:2] for x in sig]
                    print(f"[diag] {nom} : " + (", ".join(f"{f} h={h}" for f, h, _ in sig) or "aucune pièce"))
        forme = self.forme
        dets = e["detections"]
        cible = None
        if forme is not None:
            # on garde la même cible tant qu'elle reste valable (pas de saut entre 2 pièces
            # identiques d'une détection à l'autre)
            cible = next((d for d in dets if d["id"] == e["cible_id"]
                          and d["forme"] == forme and d["conforme"]), None)
            if cible is None:
                cible, _ = choisir_cible(dets, forme)
        e["cible_id"] = cible["id"] if cible else None
        non_cibles = [d["boite"] for d in dets if d is not cible]
        e["cible"] = cible
        protegees = [cible["boite"]] if cible else None
        return self.masqueur.effacer(nom, frame, non_cibles, boites_protegees=protegees)

    def _traiter_selection(self, nom, frame, e, maintenant):
        echu = maintenant - e["t_det"] >= self.periode_detection
        # Détection dans la boucle (donc l'image attend) : la toute première, après un changement
        # de forme ou de cible (e["t_det"] remis à -1e9 : on ne doit pas montrer l'ancien choix),
        # et toujours en mode non asynchrone.
        if "consigne" not in e or e["t_det"] < -1e8 or (echu and not self.asynchrone):
            with self.verrou:
                gen = self._generation
            e["consigne"] = self.selection.consigne(nom, frame)
            e["t_det"] = maintenant
            e["gen"] = gen
        elif echu and not e.get("en_cours"):
            e["en_cours"] = True
            e["t_det"] = maintenant
            with self.verrou:
                gen = self._generation
            threading.Thread(target=self._detecter_en_fond, args=(nom, frame.copy(), e, gen),
                             name=f"detection-{nom}", daemon=True).start()
        c = e["consigne"]
        e["cible"] = c["cible"]
        protegees = [c["cible"]] if c["cible"] else None
        return self.masqueur.effacer(nom, frame, c["effacer"], boites_protegees=protegees)

    def _detecter_en_fond(self, nom, frame, e, gen):
        try:
            consigne = self.selection.consigne(nom, frame)
            with self.verrou:
                if gen == self._generation:     # sinon forme/cible changée entre-temps : périmée
                    e["consigne"] = consigne
        except Exception as ex:  # noqa: BLE001 - un échec ne doit pas arrêter le flux
            print(f"[flux] {nom} : détection en échec ({ex!r}), on garde la précédente")
        finally:
            e["en_cours"] = False

    def publier(self, nom, frame):
        """Image envoyée au robot : masquée, puis recalée au cadrage d'entraînement de la forme choisie.
        La détection et les mesures gardent l'image non recalée."""
        image = self.traiter(nom, frame)
        M = self.corrections.get(self.forme, {}).get(nom)
        if M is None or self.brut:
            return image
        return recaler(image, M)

    # ---- boucle par caméra --------------------------------------------------
    def _boucle(self, nom, cap, sortie):
        echecs = 0
        derniere = None
        try:
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    echecs += 1
                    if echecs % 30 == 0:
                        print(f"[flux] {nom} : {echecs} lectures ratées (câble / USB ?)")
                    if derniere is not None:
                        sortie.envoyer(derniere)    # garde le flux vivant pour LeRobot
                    time.sleep(0.01)
                    continue
                echecs = 0
                if frame.shape[1] != LARGEUR or frame.shape[0] != HAUTEUR:
                    frame = cv2.resize(frame, (LARGEUR, HAUTEUR))
                self.etat[nom]["brute"] = (self.image_brute(nom)[0] + 1, frame)
                t0 = time.perf_counter()
                image = self.publier(nom, frame)
                e = self.etat[nom]
                e["ms"] = 0.9 * e["ms"] + 0.1 * (time.perf_counter() - t0) * 1000
                e["n"] += 1
                e["image"] = image
                derniere = image
                sortie.envoyer(image)
        except Exception as e:  # noqa: BLE001 - stderr peut être masqué : on affiche sur stdout
            print(f"[flux] {nom} : arrêt sur erreur {e!r}")
        finally:
            cap.release()
            sortie.fermer()

    def demarrer(self):
        """Ouvre toutes les caméras et sorties AVANT de lancer les fils : une erreur (caméra
        absente, v4l2loopback non chargé) arrête tout de suite avec un message clair."""
        ouverts, caps = [], []
        try:
            for nom, index in self.cams:
                cap = self.ouvrir(index)
                caps.append(cap)
                try:
                    # 2 tampons : avec 1 seul, V4L2 divise le débit par deux (15 img/s au lieu de 30,
                    # mesuré avec les C310) ; 2 garde 30 img/s avec très peu de latence.
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)
                except Exception:  # noqa: BLE001 - réglage facultatif
                    pass
                ouverts.append((nom, cap, self.creer_sortie(self.sorties[nom])))
        except BaseException:
            for cap in caps:
                cap.release()
            for _, _, sortie in ouverts:
                sortie.fermer()
            raise
        for nom, cap, sortie in ouverts:
            f = threading.Thread(target=self._boucle, args=(nom, cap, sortie), name=f"flux-{nom}",
                                 daemon=True)
            f.start()
            self._fils.append(f)

    def arreter(self):
        self._stop.set()
        for f in self._fils:
            f.join(timeout=2)

    def vivant(self):
        """Au moins une caméra tourne encore."""
        return any(f.is_alive() for f in self._fils)

    def complet(self):
        """Toutes les caméras tournent encore."""
        return all(f.is_alive() for f in self._fils)


# --------------------------------------------------------------------------- #
# Interface en ligne de commande
# --------------------------------------------------------------------------- #
def appliquer_commande(flux, cmd):
    """Applique une commande clavier ; renvoie False pour quitter."""
    cmd = cmd.strip().lower()
    if cmd.isdigit():
        flux.choisir_piece(int(cmd))
        return True
    cmd = cmd[:1]
    if cmd == "q":
        return False
    if cmd in FORMES and (cmd != "d" or flux.selection is not None):
        flux.choisir_forme(FORMES[cmd])
    elif cmd == "l":
        flux.lister_pieces()
    elif cmd == "n" and flux.forme == "manuel":
        print("[flux] mode manuel : replacez les pièces, puis tapez le numéro de la pièce (l = liste)")
        flux.selection.nouvelle_cible()
        flux.choisir_forme("manuel")
    elif cmd == "n":
        flux.nouvelle_cible()
    elif cmd == "a":
        flux.choisir_forme(None)
    elif cmd == "b":
        flux.mode_brut(True)
    elif cmd == "m":
        flux.mode_brut(False)
    elif cmd:
        print("[flux] commandes : t r h e (forme OK), d (défectueuse), n (nouvelle cible), "
              "l (liste des pièces), NUMÉRO (montrer cette pièce, sans jugement du logiciel), "
              "a (aucune), b (brut), m (masque), q (quitter)")
    return True


def _lire_terminal(flux, stop):
    for ligne in sys.stdin:
        if not appliquer_commande(flux, ligne):
            stop.set()
            return


ROLES = {"cible": aff.VERT, "effacee": aff.ORANGE, "visible": aff.GRIS}


def _vue(flux, nom, diagnostic):
    """Image publiée pour une caméra, avec (diagnostic) les pièces vues : vert = montrée,
    orange = effacée, gris = laissée visible (apparue après le choix de la cible)."""
    e = flux.etat[nom]
    if e["image"] is None:
        return aff.vue_vide(f"{nom} : pas d'image")
    img = e["image"].copy()
    if diagnostic and not flux.brut:
        if "consigne" in e:
            boites = [(a["boite"], a["texte"], ROLES[a["role"]]) for a in e["consigne"]["annotations"]]
        else:
            cible_id = e["cible"]["id"] if e["cible"] is not None else None
            boites = [(d["boite"], d["forme"] if d.get("teinte") is None
                       else f"{d['forme']} h={d['teinte']:.0f}",
                       aff.VERT if d["id"] == cible_id else aff.ORANGE) for d in e["detections"]]
        for (x1, y1, x2, y2), texte, couleur in boites:
            cv2.rectangle(img, (x1, y1), (x2, y2), couleur, 1)
            aff.etiquette(img, texte, (x1, max(y1 - 6, 14)), couleur, 0.4)
    if flux.brut:
        return aff.cadre(aff.nommer_vue(img, nom, "BRUT", aff.ORANGE), aff.ORANGE)
    if flux.forme and e["cible"] is None:
        return aff.cadre(aff.nommer_vue(img, nom, "cible introuvable", aff.ROUGE), aff.ROUGE)
    return aff.nommer_vue(img, nom, f"{e['ms']:.0f} ms", aff.VERT if flux.forme else aff.GRIS)


def composer_apercu(flux, echelle=1.0, diagnostic=False):
    """Fenêtre d'aperçu : état du flux et caméras telles que les voit le robot."""
    if flux.brut:
        titre, couleur = "flux BRUT : pieces non effacees", aff.ORANGE
    elif flux.forme:
        titre, couleur = f"flux masque : piece visible = {flux.forme}", aff.VERT
    else:
        titre, couleur = "flux masque : aucune piece visible", aff.GRIS
    return aff.fenetre(
        [_vue(flux, nom, diagnostic) for nom, _ in flux.cams], titre, couleur,
        ["ce que voit le robot (cameras virtuelles)"],
        "[t r h e] forme   [d] defaut   [n] nouvelle cible   [l] liste   [a] aucune   "
        "[b/m] brut/masque   [q] quitter", echelle=echelle)


def _apercu(flux, echelle, diagnostic=False):
    cv2.imshow("flux masque", composer_apercu(flux, echelle, diagnostic))
    touche = aff.lire_touche(30)
    return appliquer_commande(flux, touche) if touche else True


def lancer(args):
    cams = parse_cams(args.cams)
    sorties = dict(parse_cams(args.sorties))
    verifier_sorties(cams, sorties)
    appliquer_reglages_dossier(args.fonds, dict(cams))
    masqueur = Masqueur.charger(args.fonds)
    forme = None if args.forme == "aucune" else args.forme
    selection = None
    if args.camera_ref in dict(cams) and not args.ancien_detecteur:
        calib = Calibration.charger(args.fonds)
        refs = References.charger(args.fonds)
        selection = Selection(masqueur, calib, refs, camera_ref=args.camera_ref)
        print(f"[flux] cible choisie sur '{args.camera_ref}' (forme au contour, taille, couleur)")
        if not calib.a(args.camera_ref):
            print(f"[ATTENTION] '{args.camera_ref}' non calibrée : tailles en pixels, et les autres "
                  f"caméras retrouvent la cible par sa couleur seulement (pia-calibration cliquer)")
        for nom, _ in cams:
            if nom != args.camera_ref and calib.a(args.camera_ref) and not calib.a(nom):
                print(f"[ATTENTION] '{nom}' non calibrée : la cible y est retrouvée par sa couleur, "
                      f"ambigu si deux pièces ont la même couleur")
        manquantes = [f for f in NOMS_FORMES if refs.modele(f) is None]
        if manquantes:
            print(f"[ATTENTION] formes non apprises, taille non vérifiée : {', '.join(manquantes)} "
                  f"(pia-conformite apprendre ...)")
    elif forme == "defaut":
        raise SystemExit("--forme defaut demande la caméra du dessus (--camera-ref)")
    flux = FluxMasque(masqueur, cams, sorties, forme=forme, detection_hz=args.detection_hz,
                      selection=selection, asynchrone=True)
    flux.diagnostic = args.diagnostic
    flux.corrections = corrections_par_forme({nom: masqueur.fonds[nom] for nom, _ in cams},
                                             args.recaler_echange, args.recaler_poubelle)
    if args.sans_masquage:
        flux.mode_brut(True)
    flux.demarrer()
    print("[flux] caméras virtuelles : "
          + ", ".join(f"{nom} -> /dev/video{sorties[nom]}" for nom, _ in cams))
    print("[flux] dans LeRobot : index_or_path = l'index virtuel, SANS fourcc. "
          "Commandes : t r h e d n a b m q (+ Entrée).")
    stop = threading.Event()
    threading.Thread(target=_lire_terminal, args=(flux, stop), daemon=True).start()
    dernier_bilan = time.monotonic()
    try:
        while not stop.is_set() and flux.vivant():
            if args.apercu:
                if not _apercu(flux, args.echelle, args.diagnostic):
                    break
            else:
                time.sleep(0.1)
            if selection is not None:
                for msg in selection.lire_evenements():
                    print(f"[flux] {msg}")
            if time.monotonic() - dernier_bilan > 10:
                dernier_bilan = time.monotonic()
                print("[flux] " + " | ".join(
                    f"{nom}: {flux.etat[nom]['n'] / 10:.0f} img/s, {flux.etat[nom]['ms']:.0f} ms"
                    for nom, _ in cams))
                for nom, _ in cams:
                    flux.etat[nom]["n"] = 0
    except KeyboardInterrupt:
        pass
    finally:
        flux.arreter()
        if args.apercu:
            cv2.destroyAllWindows()
    if not flux.vivant() and not stop.is_set():
        print("[flux] un flux caméra s'est arrêté (voir l'erreur ci-dessus).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cams", nargs="+", required=True,
                    help="VRAIES caméras, nom=index (ex. side=2 top=4 angle45=6)")
    ap.add_argument("--sorties", nargs="+", default=SORTIES_DEFAUT,
                    help="caméras VIRTUELLES, nom=index (défaut : side=10 top=11 angle45=12)")
    ap.add_argument("--fonds", default="fonds/")
    ap.add_argument("--forme", default="triangle",
                    choices=list(FORMES.values()) + ["aucune"],
                    help="pièce visible au départ ; defaut = une pièce défectueuse")
    ap.add_argument("--camera-ref", default="top",
                    help="caméra qui choisit la cible et juge la conformité (défaut : top)")
    ap.add_argument("--ancien-detecteur", action="store_true",
                    help="ancien comportement : forme devinée par la couleur, caméra par caméra")
    ap.add_argument("--detection-hz", type=float, default=5.0,
                    help="détections par seconde (l'effacement, lui, est fait sur chaque image)")
    ap.add_argument("--sans-masquage", action="store_true",
                    help="démarrer en flux brut (touche m pour activer le masquage)")
    ap.add_argument("--apercu", action="store_true", help="fenêtre d'aperçu (Rerun suffit en général)")
    ap.add_argument("--diagnostic", action="store_true",
                    help="affiche les pièces détectées (forme, teinte h) dans le terminal et, avec --apercu, les encadre ; "
                         "orange = effacée, vert = montrée")
    ap.add_argument("--recaler-echange", action="store_true",
                    help="provisoire : décaler les images au cadrage d'entraînement de la forme")
    ap.add_argument("--recaler-poubelle", action="store_true",
                    help="provisoire : avec --forme defaut, décaler les images au cadrage « poubelle »")
    ap.add_argument("--echelle", type=float, default=0.6)
    ap.add_argument("--verbeux", action="store_true", help="afficher les messages du décodeur JPEG")
    executer(lancer, ap.parse_args())


if __name__ == "__main__":
    main()
