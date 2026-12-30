"""
analyzer.py - Modules 6 et 7 : analyse TEMPORELLE.
Transforme des mesures instantanees (EAR, MAR, pose de la tete, regard) en
indicateurs bases sur la duree : fermeture des yeux, clignements, PERCLOS,
baillements, distraction, regard hors route, regard fixe.
Tout est en SECONDES (independant de la vitesse de la camera).
"""
from collections import deque
from dataclasses import dataclass
from typing import Optional
import numpy as np
import config as cfg
from metrics import Calibration


@dataclass
class Features:
    face_found: bool = False
    ear: float = 0.0
    mar: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    gaze_x: Optional[float] = None
    gaze_y: Optional[float] = None
    eye_closed: bool = False
    closed_duration: float = 0.0       # duree de la fermeture en cours (s)
    mouth_open_duration: float = 0.0
    yawn_active: bool = False
    distraction_duration: float = 0.0  # duree tete hors zone (s)
    gaze_off_duration: float = 0.0     # duree regard hors route (s)
    stare: bool = False                # regard fixe / "vide"
    face_lost_duration: float = 0.0
    perclos: float = 0.0
    perclos_ready: bool = False
    blink_count: int = 0               # clignements normaux (total)
    long_blink_recent: int = 0         # clignements lents (30 s)
    yawn_count: int = 0                # baillements (total)
    yawn_recent: int = 0               # baillements (2 min)
    microsleep_count: int = 0          # micro-sommeils (total)
    long_blink_total: int = 0          # clignements lents (total)
    cnn_p_closed: Optional[float] = None   # probabilite "oeil ferme" du CNN (si dispo)


class TemporalAnalyzer:
    def __init__(self, calib=None):
        self.calib = calib or Calibration()
        self.ear_thresh = self.calib.ear_thr
        self.reset_counters()

    def reset_counters(self):
        self.blink_count = 0
        self.yawn_count = 0
        self.microsleep_count = 0
        self.long_blink_total = 0
        self._long_blinks = deque()   # horodatages
        self._yawns = deque()
        self._samples = deque()       # (t, oeil_ferme) pour le PERCLOS
        self._gaze_hist = deque()     # (t, gx, gy) yeux ouverts, pour le regard fixe
        self._closed_since = None
        self._micro_counted = False
        self._mouth_since = None
        self._yawn_counted = False
        self._distract_since = None
        self._gaze_off_since = None
        self._lost_since = None

    # ------------------------------------------------------------------
    def update(self, t, m=None, cnn_p=None):
        """
        t : temps courant (s). m : Measures, ou None si visage non detecte.
        cnn_p : probabilite "ferme" du CNN (facultatif, informatif).
        """
        self._prune(t)
        c = self.calib

        # ---- visage non detecte -------------------------------------
        if m is None:
            if self._lost_since is None:
                self._lost_since = t
            self._closed_since = None          # etat inconnu : on repart de zero
            self._micro_counted = False
            self._mouth_since = None
            self._yawn_counted = False
            self._distract_since = None
            self._gaze_off_since = None
            self._gaze_hist.clear()
            return self._features(face_found=False,
                                  face_lost_duration=t - self._lost_since)

        self._lost_since = None
        ear, mar = m.ear, m.mar

        # ---- 1) Yeux : clignement / fermeture prolongee --------------
        closed = ear < self.ear_thresh
        closed_duration = 0.0
        if closed:
            if self._closed_since is None:
                self._closed_since = t
            closed_duration = t - self._closed_since
            if closed_duration >= cfg.SOMNOLENCE_CLOSURE and not self._micro_counted:
                self.microsleep_count += 1
                self._micro_counted = True
        else:
            if self._closed_since is not None:
                d = t - self._closed_since
                if 0.05 <= d < cfg.BLINK_MAX:
                    self.blink_count += 1                    # clignement normal
                elif cfg.BLINK_MAX <= d < cfg.LONG_BLINK_MAX:
                    self._long_blinks.append(t)              # clignement lent
                    self.long_blink_total += 1
            self._closed_since = None
            self._micro_counted = False
        self._samples.append((t, closed))

        # ---- 2) Bouche : baillement = ouverture PROLONGEE -------------
        mouth_open_duration = 0.0
        yawn_active = False
        if mar > cfg.MAR_THRESH:
            if self._mouth_since is None:
                self._mouth_since = t
            mouth_open_duration = t - self._mouth_since
            if mouth_open_duration >= cfg.YAWN_MIN_DURATION:
                yawn_active = True
                if not self._yawn_counted:
                    self.yawn_count += 1
                    self._yawns.append(t)
                    self._yawn_counted = True
        else:
            self._mouth_since = None
            self._yawn_counted = False

        # ---- 3) Attention : tete hors de la zone calibree ------------
        distraction_duration = 0.0
        if m.yaw is not None and m.pitch is not None:
            off = (abs(m.yaw - c.yaw0) > c.yaw_tol or abs(m.pitch - c.pitch0) > c.pitch_tol)
        else:
            off = False
        if off:
            if self._distract_since is None:
                self._distract_since = t
            distraction_duration = t - self._distract_since
        else:
            self._distract_since = None

        # ---- 4) Regard (iris) : hors route / fixe -----------------------
        gaze_off_duration, stare = 0.0, False
        if m.gaze_x is not None and not closed:
            goff = (abs(m.gaze_x - c.gaze_x0) > cfg.GAZE_TOL_X or
                    abs((m.gaze_y if m.gaze_y is not None else c.gaze_y0) - c.gaze_y0) > cfg.GAZE_TOL_Y)
            if goff:
                if self._gaze_off_since is None:
                    self._gaze_off_since = t
                gaze_off_duration = t - self._gaze_off_since
            else:
                self._gaze_off_since = None
            self._gaze_hist.append((t, m.gaze_x, m.gaze_y if m.gaze_y is not None else c.gaze_y0))
            stare = self._is_staring(t)
        else:
            self._gaze_off_since = None
            if closed:
                self._gaze_hist.clear()      # un clignement "remet a zero" le regard fixe

        return self._features(
            face_found=True, ear=ear, mar=mar,
            yaw=m.yaw or 0.0, pitch=m.pitch or 0.0, roll=m.roll,
            gaze_x=m.gaze_x, gaze_y=m.gaze_y,
            eye_closed=closed, closed_duration=closed_duration,
            mouth_open_duration=mouth_open_duration, yawn_active=yawn_active,
            distraction_duration=distraction_duration,
            gaze_off_duration=gaze_off_duration, stare=stare, cnn_p_closed=cnn_p)

    # ------------------------------------------------------------------
    def _is_staring(self, t):
        """Regard fixe : iris quasi immobile pendant STARE_SECONDS, sans clignement."""
        h = self._gaze_hist
        if len(h) < 20 or t - h[0][0] < cfg.STARE_SECONDS - 0.2:
            return False
        arr = np.array([(x, y) for _, x, y in h])
        return bool(arr[:, 0].std() < cfg.STARE_STD and arr[:, 1].std() < cfg.STARE_STD * 2)

    def _prune(self, t):
        while self._samples and t - self._samples[0][0] > cfg.PERCLOS_WINDOW:
            self._samples.popleft()
        while self._long_blinks and t - self._long_blinks[0] > cfg.LONG_BLINK_WINDOW:
            self._long_blinks.popleft()
        while self._yawns and t - self._yawns[0] > cfg.YAWN_WINDOW:
            self._yawns.popleft()
        while self._gaze_hist and t - self._gaze_hist[0][0] > cfg.STARE_SECONDS:
            self._gaze_hist.popleft()

    def _features(self, **kw):
        n = len(self._samples)
        perclos = sum(1 for _, c in self._samples if c) / n if n else 0.0
        coverage = (self._samples[-1][0] - self._samples[0][0]) if n > 1 else 0.0
        return Features(
            perclos=perclos,
            perclos_ready=coverage >= cfg.PERCLOS_MIN_COVERAGE,
            blink_count=self.blink_count,
            long_blink_recent=len(self._long_blinks),
            yawn_count=self.yawn_count,
            yawn_recent=len(self._yawns),
            microsleep_count=self.microsleep_count,
            long_blink_total=self.long_blink_total,
            **kw)
