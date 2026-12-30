"""
gaze.py - Suivi de l'iris (MediaPipe refine_landmarks=True : 478 points).

Landmarks utilises :
  iris droit (sujet) : centre 468 ; coins de l'oeil 33 (ext.) / 133 (int.) ; paupieres 159 / 145
  iris gauche (sujet): centre 473 ; coins de l'oeil 263 (ext.) / 362 (int.) ; paupieres 386 / 374

gaze_x : position horizontale de l'iris dans l'oeil, combinee pour les deux yeux
         (0.5 = regard devant ; augmente quand le regard va vers la droite de l'image).
gaze_y : position verticale de l'iris entre paupiere haute (0) et basse (1).
Ces rapports ne dependent presque pas de la rotation de la tete : ils mesurent
l'oeil DANS son orbite.
"""
import numpy as np

R_IRIS, R_OUT, R_IN, R_TOP, R_BOT = 468, 33, 133, 159, 145
L_IRIS, L_OUT, L_IN, L_TOP, L_BOT = 473, 263, 362, 386, 374


def _ratio_along(c, a, b):
    ab = b - a
    return float(np.dot(c - a, ab) / (np.dot(ab, ab) + 1e-6))


def _vertical(c, top, bot):
    return float((c[1] - top[1]) / (bot[1] - top[1] + 1e-6))


def gaze_ratios(lm):
    """Retourne (gaze_x, gaze_y) ou None si les points de l'iris sont absents / incoherents."""
    if lm is None or len(lm) < 478:
        return None
    rx = _ratio_along(lm[R_IRIS], lm[R_OUT], lm[R_IN])      # image-gauche : ext -> int = vers la droite
    lx = _ratio_along(lm[L_IRIS], lm[L_OUT], lm[L_IN])      # image-droite : ext -> int = vers la gauche
    if not (-0.2 <= rx <= 1.2 and -0.2 <= lx <= 1.2):       # iris hors de l'oeil : mesure invalide
        return None
    gx = (rx + (1.0 - lx)) / 2.0
    gy = (_vertical(lm[R_IRIS], lm[R_TOP], lm[R_BOT]) +
          _vertical(lm[L_IRIS], lm[L_TOP], lm[L_BOT])) / 2.0
    return float(gx), float(np.clip(gy, -0.5, 1.5))
