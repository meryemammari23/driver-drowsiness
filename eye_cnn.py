"""
eye_cnn.py - CNN "oeil ouvert / ferme" (option).
Le modele (models/eye_cnn.onnx) est entraine sur Colab avec train_eye_cnn.ipynb
(jeu de donnees MRL Eye). Ici on ne fait que l'INFERENCE avec onnxruntime.
S'il manque (fichier ou onnxruntime), le programme fonctionne normalement sans lui.
Le CNN est INFORMATIF : il est compare a l'EAR (taux d'accord dans le rapport de session).
"""
import os
import cv2
import numpy as np
import config as cfg

try:
    import onnxruntime as ort
except ImportError:
    ort = None


def crop_eye(gray, pts, size):
    """Recadre un oeil (carre centre sur l'oeil), redimensionne, egalise l'histogramme."""
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    side = max(x1 - x0, 1.0) * 1.7
    h, w = gray.shape[:2]
    xa, xb = int(max(cx - side / 2, 0)), int(min(cx + side / 2, w))
    ya, yb = int(max(cy - side / 2, 0)), int(min(cy + side / 2, h))
    if xb - xa < 8 or yb - ya < 8:
        return None
    crop = cv2.resize(gray[ya:yb, xa:xb], (size, size), interpolation=cv2.INTER_AREA)
    return cv2.equalizeHist(crop)        # reduit l'ecart webcam couleur / images infrarouges MRL


class EyeCNN:
    def __init__(self, path=None):
        self.available = False
        self.path = path or cfg.EYE_CNN_PATH
        if ort is None or not os.path.exists(self.path):
            why = "onnxruntime absent" if ort is None else f"fichier {self.path} absent"
            print(f"[cnn] Desactive ({why}).")
            return
        try:
            self._sess = ort.InferenceSession(self.path, providers=["CPUExecutionProvider"])
            self._in = self._sess.get_inputs()[0].name
            self.available = True
            print(f"[cnn] Modele charge : {self.path}")
        except Exception as exc:
            print(f"[cnn] Desactive ({exc})")

    def predict(self, frame_bgr, lm):
        """Probabilite que les yeux soient FERMES (moyenne des deux yeux), ou None."""
        if not self.available:
            return None
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        crops = [crop_eye(gray, lm[idx], cfg.EYE_CNN_SIZE) for idx in (cfg.LEFT_EYE, cfg.RIGHT_EYE)]
        crops = [c for c in crops if c is not None]
        if not crops:
            return None
        x = np.stack(crops).astype(np.float32)[:, None, :, :] / 255.0     # (N, 1, 64, 64)
        try:
            p = self._sess.run(None, {self._in: x})[0].reshape(-1)
        except Exception:
            return None
        return float(np.mean(p))
