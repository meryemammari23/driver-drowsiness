"""
night.py - Mode nuit : amelioration du contraste quand la cabine est sombre.
On applique CLAHE (egalisation adaptative d'histogramme) sur la luminance, plus une
correction gamma si l'image est tres sombre. MediaPipe detecte alors mieux le visage.
Mode "auto" : active sous NIGHT_ON_LUMA, desactive au-dessus de NIGHT_OFF_LUMA
(deux seuils differents = pas de clignotement du mode).
"""
import cv2
import numpy as np
import config as cfg


class NightMode:
    def __init__(self):
        self.mode = cfg.NIGHT_MODE            # "auto" | "on" | "off"
        self.active = False
        self.luma = 128.0
        self._clahe = cv2.createCLAHE(clipLimit=cfg.CLAHE_CLIP, tileGridSize=(8, 8))
        self._gamma_cache = {}

    def cycle(self):
        """Touche n : auto -> on -> off -> auto."""
        self.mode = {"auto": "on", "on": "off", "off": "auto"}[self.mode]
        return self.mode

    def _gamma_lut(self, gamma):
        key = round(gamma, 1)
        if key not in self._gamma_cache:
            x = np.arange(256) / 255.0
            self._gamma_cache[key] = (255 * x ** (1.0 / key)).astype(np.uint8)
        return self._gamma_cache[key]

    def process(self, frame):
        small = cv2.resize(frame, (80, 60), interpolation=cv2.INTER_AREA)
        luma = float(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).mean())
        self.luma = 0.8 * self.luma + 0.2 * luma
        if self.mode == "on":
            self.active = True
        elif self.mode == "off":
            self.active = False
        else:
            if self.active and self.luma > cfg.NIGHT_OFF_LUMA:
                self.active = False
            elif not self.active and self.luma < cfg.NIGHT_ON_LUMA:
                self.active = True
        if not self.active:
            return frame
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self._clahe.apply(l)
        out = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
        if self.luma < 45:                      # tres sombre : eclaircir aussi
            out = cv2.LUT(out, self._gamma_lut(1.0 + (45 - self.luma) / 30.0))
        return out
