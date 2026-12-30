"""
metrics.py - Modules 4, 5, 7 (partie geometrique) : indicateurs calcules
a partir des landmarks. Fonctions pures, sans etat -> faciles a tester.
"""
from dataclasses import dataclass
from typing import Optional
from scipy.spatial.distance import euclidean
import config as cfg
from gaze import gaze_ratios


def eye_aspect_ratio(lm, idx):
    """
    EAR (Soukupova & Cech, 2016) :
        EAR = (|p2-p6| + |p3-p5|) / (2 * |p1-p4|)
    Oeil ouvert ~ 0.25-0.35 ; oeil ferme -> proche de 0.
    """
    p1, p2, p3, p4, p5, p6 = (lm[i] for i in idx)
    vertical = euclidean(p2, p6) + euclidean(p3, p5)
    horizontal = 2.0 * euclidean(p1, p4)
    return vertical / (horizontal + 1e-6)


def mean_ear(lm):
    """EAR moyen des deux yeux (plus stable qu'un seul oeil)."""
    return (eye_aspect_ratio(lm, cfg.LEFT_EYE) + eye_aspect_ratio(lm, cfg.RIGHT_EYE)) / 2.0


def mouth_aspect_ratio(lm):
    """
    MAR = ouverture verticale / largeur de la bouche.
    Bouche fermee ~ 0.0-0.1 ; parole ~ 0.2-0.5 ; baillement > 0.6.
    """
    vertical = euclidean(lm[cfg.MOUTH_TOP], lm[cfg.MOUTH_BOTTOM])
    horizontal = euclidean(lm[cfg.MOUTH_LEFT], lm[cfg.MOUTH_RIGHT])
    return vertical / (horizontal + 1e-6)


def head_orientation(lm):
    """
    Orientation de la tete par rapport a la position du nez (ratios 0..1) :
      yaw   : nez entre joue gauche et joue droite  (0.5 = face a la camera)
      pitch : nez entre front et menton             (tete baissee/levee)
    Methode simple et robuste, a calibrer sur la position normale du conducteur.
    """
    yaw = (lm[cfg.NOSE_TIP][0] - lm[cfg.FACE_LEFT][0]) / (
        lm[cfg.FACE_RIGHT][0] - lm[cfg.FACE_LEFT][0] + 1e-6)
    pitch = (lm[cfg.NOSE_TIP][1] - lm[cfg.FOREHEAD][1]) / (
        lm[cfg.CHIN][1] - lm[cfg.FOREHEAD][1] + 1e-6)
    return yaw, pitch


@dataclass
class Measures:
    """Mesures instantanees d'UNE image."""
    ear: float
    mar: float
    yaw: Optional[float] = None       # degres (solvePnP) ou ratio 0..1 (mode 2D)
    pitch: Optional[float] = None
    roll: float = 0.0
    gaze_x: Optional[float] = None
    gaze_y: Optional[float] = None


@dataclass
class Calibration:
    """Valeurs mesurees pendant la calibration (propres a la personne)."""
    ear_thr: float = cfg.EAR_DEFAULT
    yaw0: float = 0.0
    pitch0: float = 0.0
    gaze_x0: float = 0.5
    gaze_y0: float = 0.5
    yaw_tol: float = cfg.YAW_TOL_DEG
    pitch_tol: float = cfg.PITCH_TOL_DEG


def compute_measures(lm, frame_shape, pose):
    """Calcule toutes les mesures d'une image a partir des landmarks."""
    m = Measures(ear=mean_ear(lm), mar=mouth_aspect_ratio(lm))
    if cfg.USE_SOLVEPNP:
        ang = pose.estimate(lm, frame_shape)
        if ang is not None:
            m.yaw, m.pitch, m.roll = ang
    else:
        m.yaw, m.pitch = head_orientation(lm)
    if cfg.IRIS_ENABLED:
        g = gaze_ratios(lm)
        if g is not None:
            m.gaze_x, m.gaze_y = g
    return m
