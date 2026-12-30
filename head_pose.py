"""
head_pose.py - Pose 3D de la tete avec cv2.solvePnP (remplace l'approximation 2D).

Principe : on connait la position 3D approximative de 6 points d'un visage
"moyen" (bout du nez, menton, coins des yeux, coins de la bouche). MediaPipe
nous donne leurs positions 2D dans l'image. solvePnP trouve la rotation et la
translation du visage qui expliquent ces positions -> angles yaw / pitch / roll.

Convention (repere camera OpenCV) : x vers la droite, y vers le bas, z vers
l'avant (loin de la camera). yaw > 0 : le nez se deplace vers la GAUCHE de l'image.
pitch > 0 : tete baissee (nez plus bas). roll : inclinaison de la tete (oreille vers l'epaule).
Le signe n'a pas d'importance pour la detection : on mesure l'ecart par rapport a la calibration.
"""
import cv2
import numpy as np

# Points 3D d'un visage generique (mm, repere camera, nez a l'origine).
MODEL_3D = np.array([
    (0.0, 0.0, 0.0),            # bout du nez            (landmark 1)
    (0.0, 330.0, 65.0),         # menton                 (152)
    (-225.0, -170.0, 135.0),    # coin ext. oeil gauche IMAGE  (33)
    (225.0, -170.0, 135.0),     # coin ext. oeil droit IMAGE   (263)
    (-150.0, 150.0, 125.0),     # coin bouche gauche IMAGE     (61)
    (150.0, 150.0, 125.0),      # coin bouche droit IMAGE      (291)
], dtype=np.float64)
IDX_2D = [1, 152, 33, 263, 61, 291]


class HeadPoseEstimator:
    def __init__(self, smooth=0.35):
        self.smooth = smooth
        self._prev = None
        self._rvec = None
        self._tvec = None

    def reset(self):
        self._prev = None
        self._rvec = self._tvec = None

    def estimate(self, lm, frame_shape):
        """Retourne (yaw, pitch, roll) en degres, ou None si le calcul echoue."""
        h, w = frame_shape[:2]
        img_pts = np.ascontiguousarray(lm[IDX_2D], dtype=np.float64).reshape(-1, 1, 2)
        f = float(w)                                  # focale approximative
        cam = np.array([[f, 0, w / 2.0], [0, f, h / 2.0], [0, 0, 1]], dtype=np.float64)
        dist = np.zeros((4, 1))
        try:
            if self._rvec is None:
                ok, rvec, tvec = cv2.solvePnP(MODEL_3D, img_pts, cam, dist,
                                              flags=cv2.SOLVEPNP_ITERATIVE)
            else:   # on repart de la pose precedente : plus stable et plus rapide
                rvec, tvec = self._rvec.copy(), self._tvec.copy()
                ok, rvec, tvec = cv2.solvePnP(MODEL_3D, img_pts, cam, dist, rvec, tvec,
                                              useExtrinsicGuess=True,
                                              flags=cv2.SOLVEPNP_ITERATIVE)
        except cv2.error:
            return None
        if not ok or tvec[2, 0] <= 0:      # le visage doit etre devant la camera
            self._rvec = self._tvec = None
            return None
        self._rvec, self._tvec = rvec, tvec
        R, _ = cv2.Rodrigues(rvec)
        angles = _euler_from_matrix(R)
        if self._prev is None:
            self._prev = angles
        else:
            a = self.smooth
            self._prev = tuple(a * n + (1 - a) * p for n, p in zip(angles, self._prev))
        return self._prev


def _euler_from_matrix(R):
    """R = Rz(roll) @ Ry(yaw) @ Rx(pitch)  ->  (yaw, pitch, roll) en degres."""
    sy = np.sqrt(R[0, 0] ** 2 + R[1, 0] ** 2)
    if sy > 1e-6:
        pitch = np.arctan2(R[2, 1], R[2, 2])
        yaw = np.arctan2(-R[2, 0], sy)
        roll = np.arctan2(R[1, 0], R[0, 0])
    else:                                   # cas degenere (gimbal lock)
        pitch = np.arctan2(-R[1, 2], R[1, 1])
        yaw = np.arctan2(-R[2, 0], sy)
        roll = 0.0
    yaw, pitch, roll = np.degrees([yaw, pitch, roll])
    # le modele est "face a la camera" pour R = identite : on ramene dans [-90, 90]
    pitch = (pitch + 90.0) % 180.0 - 90.0
    roll = (roll + 90.0) % 180.0 - 90.0
    return float(yaw), float(pitch), float(roll)
