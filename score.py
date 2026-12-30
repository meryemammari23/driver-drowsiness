"""
score.py - Score de fatigue 0 a 100.
Combine plusieurs indicateurs (ponderes) en UN seul nombre facile a lire :
    fermeture des yeux en cours (40) + PERCLOS (30) + clignements lents (12)
  + baillements (8) + distraction (6) + regard fixe (4) = 100 maximum.
Plancher : en etat FATIGUE le score est >= 60, en etat SOMNOLENCE >= 85 (coherence avec les regles).
Le score MONTE vite et REDESCEND lentement (comme la fatigue reelle).
Il complete la classification a regles ; par defaut il ne decide pas de l'etat.
"""
import config as cfg

WEIGHTS = {"perclos": 30, "closure": 40, "long_blinks": 12, "yawns": 8,
           "distraction": 6, "stare": 4}


def target_score(f):
    """Score instantane (sans lissage) et detail par composante."""
    parts = {
        "perclos": WEIGHTS["perclos"] * (min(f.perclos / cfg.PERCLOS_SOMNOLENCE, 1.0) if f.perclos_ready else 0.0),
        "closure": WEIGHTS["closure"] * min(f.closed_duration / cfg.SOMNOLENCE_CLOSURE, 1.0),
        "long_blinks": WEIGHTS["long_blinks"] * min(f.long_blink_recent / cfg.LONG_BLINK_FATIGUE, 1.0),
        "yawns": WEIGHTS["yawns"] * min(f.yawn_recent / cfg.YAWN_FATIGUE_COUNT, 1.0),
        "distraction": WEIGHTS["distraction"] * min(
            max(f.distraction_duration, f.gaze_off_duration, f.face_lost_duration) / cfg.DISTRACTION_MIN, 1.0),
        "stare": WEIGHTS["stare"] * (1.0 if f.stare else 0.0),
    }
    return sum(parts.values()), parts


class FatigueScore:
    def __init__(self):
        self.value = 0.0
        self.parts = {k: 0.0 for k in WEIGHTS}
        self._t = None

    def reset(self):
        self.value = 0.0
        self._t = None

    def update(self, f, t, state=0):
        target, self.parts = target_score(f)
        target = max(target, cfg.SCORE_FLOOR.get(int(state), 0))
        dt = 0.0 if self._t is None else max(0.0, min(t - self._t, 0.5))
        self._t = t
        if target > self.value:
            self.value += (target - self.value) * min(1.0, dt * cfg.SCORE_RISE_RATE)
        else:
            self.value = max(target, self.value - cfg.SCORE_FALL_PER_S * dt)
        self.value = max(0.0, min(100.0, self.value))
        return self.value

    @staticmethod
    def level(value):
        if value >= cfg.SCORE_HIGH:
            return "ELEVE"
        if value >= cfg.SCORE_MEDIUM:
            return "MODERE"
        return "FAIBLE"
