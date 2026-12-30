"""
alerts.py - Module 9 : alertes sonores (Pygame). Les alertes visuelles sont dans ui.py.
Les sons sont generes par code (sinusoides) : aucun fichier audio necessaire.
Le son est NON bloquant : la boucle video n'est jamais ralentie.
"""
import numpy as np
import config as cfg
from classifier import State

try:
    import pygame
except ImportError:          # le programme reste utilisable sans son
    pygame = None


class AlertManager:
    def __init__(self):
        self.enabled = False
        self._last = 0.0
        if not (cfg.SOUND_ENABLED and pygame):
            return
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=1)
            self._channels = pygame.mixer.get_init()[2]
            self._fatigue = self._tone(600, 0.25, 0.5)
            self._alarm = self._tone(1000, 0.35, 0.9)
            self.enabled = True
        except Exception as exc:  # pas de carte son, etc.
            print(f"[alerts] Son desactive : {exc}")

    def _tone(self, freq, duration, volume, sr=44100):
        t = np.linspace(0, duration, int(sr * duration), endpoint=False)
        wave = (np.sin(2 * np.pi * freq * t) * volume * 32767).astype(np.int16)
        if self._channels == 2:
            wave = np.column_stack((wave, wave))
        return pygame.sndarray.make_sound(wave)

    def update(self, state, t):
        """A appeler a chaque frame. Joue un son selon l'etat (avec cadence)."""
        if not self.enabled:
            return
        if state == State.SOMNOLENCE and t - self._last >= cfg.SOMNOLENCE_BEEP_EVERY:
            self._alarm.play()
            self._last = t
        elif state == State.FATIGUE and t - self._last >= cfg.FATIGUE_BEEP_EVERY:
            self._fatigue.play()
            self._last = t
        # ATTENTION : alerte visuelle uniquement (evite de stresser le conducteur)

    def close(self):
        if self.enabled:
            pygame.mixer.quit()
