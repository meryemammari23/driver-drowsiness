"""
plots.py - Courbes EAR, MAR et score de fatigue EN DIRECT (dessinees avec OpenCV,
sans matplotlib : rapide et aucune dependance en plus).
"""
from collections import deque
import cv2
import numpy as np
import config as cfg

BG = (28, 28, 28)
GRID = (60, 60, 60)
FONT = cv2.FONT_HERSHEY_SIMPLEX


class LivePlots:
    def __init__(self):
        self.data = deque()          # (t, ear, mar, score, ear_thr)

    def clear(self):
        self.data.clear()

    def add(self, t, ear, mar, score, ear_thr):
        self.data.append((t, ear, mar, score, ear_thr))
        while self.data and t - self.data[0][0] > cfg.PLOT_SECONDS:
            self.data.popleft()

    # ------------------------------------------------------------------
    def _graph(self, img, x0, w, title, idx, ymin, ymax, color, thr=None, thr_idx=None, bands=None):
        H = img.shape[0]
        top, bot = 22, H - 8
        cv2.rectangle(img, (x0 + 2, top), (x0 + w - 2, bot), (20, 20, 20), -1)
        cv2.rectangle(img, (x0 + 2, top), (x0 + w - 2, bot), GRID, 1)

        def ypix(v):
            v = min(max(v, ymin), ymax)
            return int(bot - (v - ymin) / (ymax - ymin) * (bot - top))

        if bands:                                    # (valeur, couleur) : lignes de repere
            for v, c in bands:
                cv2.line(img, (x0 + 2, ypix(v)), (x0 + w - 2, ypix(v)), c, 1)
        cv2.putText(img, title, (x0 + 6, 15), FONT, 0.45, (230, 230, 230), 1, cv2.LINE_AA)
        if len(self.data) < 2:
            return
        t_end = self.data[-1][0]
        pts = []
        for row in self.data:
            px = x0 + 2 + int((row[0] - (t_end - cfg.PLOT_SECONDS)) / cfg.PLOT_SECONDS * (w - 4))
            pts.append((px, ypix(row[idx])))
        cv2.polylines(img, [np.array(pts, np.int32)], False, color, 2, cv2.LINE_AA)
        if thr_idx is not None:                      # seuil variable (EAR calibre)
            y = ypix(self.data[-1][thr_idx])
            cv2.line(img, (x0 + 2, y), (x0 + w - 2, y), (60, 60, 230), 1, cv2.LINE_AA)
        if thr is not None:
            y = ypix(thr)
            cv2.line(img, (x0 + 2, y), (x0 + w - 2, y), (60, 60, 230), 1, cv2.LINE_AA)
        cv2.putText(img, f"{self.data[-1][idx]:.2f}" if idx != 3 else f"{self.data[-1][idx]:.0f}",
                    (x0 + w - 52, 15), FONT, 0.5, color, 1, cv2.LINE_AA)

    def draw(self, width):
        """Retourne un panneau (PLOT_HEIGHT x width) a coller sous la video."""
        panel = np.full((cfg.PLOT_HEIGHT, width, 3), BG, np.uint8)
        w3 = width // 3
        self._graph(panel, 0, w3, "EAR (ligne rouge = seuil)", 1, 0.0, 0.45, (80, 220, 80), thr_idx=4)
        self._graph(panel, w3, w3, "MAR (ligne rouge = seuil)", 2, 0.0, 1.0, (0, 165, 255), thr=cfg.MAR_THRESH)
        self._graph(panel, 2 * w3, width - 2 * w3, "Score fatigue 0-100", 3, 0.0, 100.0, (60, 60, 255),
                    bands=[(cfg.SCORE_MEDIUM, (0, 140, 200)), (cfg.SCORE_HIGH, (0, 0, 180))])
        return panel
