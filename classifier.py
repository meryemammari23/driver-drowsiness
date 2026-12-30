"""
classifier.py - Module 8 : classification de l'etat du conducteur.
Systeme a regles (explicable devant un jury) avec hysteresis :
on MONTE d'etat immediatement, on REDESCEND seulement apres un delai.
"""
from enum import IntEnum
import config as cfg


class State(IntEnum):
    NORMAL = 0
    ATTENTION = 1
    FATIGUE = 2
    SOMNOLENCE = 3


LABELS = {
    State.NORMAL: "Normal",
    State.ATTENTION: "Attention requise",
    State.FATIGUE: "Fatigue potentielle",
    State.SOMNOLENCE: "Somnolence potentielle",
}


class DriverStateClassifier:
    def __init__(self):
        self.state = State.NORMAL
        self.reasons = []
        self._lower_since = None

    def reset(self):
        self.state = State.NORMAL
        self.reasons = []
        self._lower_since = None

    # ------------------------------------------------------------------
    @staticmethod
    def _raw_state(f):
        """Etat instantane + raisons, selon des criteres sur les durees."""
        r = {State.SOMNOLENCE: [], State.FATIGUE: [], State.ATTENTION: []}

        # ---- SOMNOLENCE : yeux fermes longtemps ----------------------
        if f.closed_duration >= cfg.SOMNOLENCE_CLOSURE:
            r[State.SOMNOLENCE].append(f"Yeux fermes {f.closed_duration:.1f} s")
        if f.perclos_ready and f.perclos >= cfg.PERCLOS_SOMNOLENCE:
            r[State.SOMNOLENCE].append(f"PERCLOS {f.perclos*100:.0f} %")

        # ---- FATIGUE : signes cumules ---------------------------------
        if f.perclos_ready and f.perclos >= cfg.PERCLOS_FATIGUE:
            r[State.FATIGUE].append(f"PERCLOS {f.perclos*100:.0f} %")
        if f.long_blink_recent >= cfg.LONG_BLINK_FATIGUE:
            r[State.FATIGUE].append(f"{f.long_blink_recent} clignements lents")
        if f.yawn_recent >= cfg.YAWN_FATIGUE_COUNT:
            r[State.FATIGUE].append(f"{f.yawn_recent} baillements / 2 min")

        # ---- ATTENTION : distraction, baillement isole -----------------
        if f.distraction_duration >= cfg.DISTRACTION_MIN:
            r[State.ATTENTION].append(f"Tete hors zone {f.distraction_duration:.1f} s")
        if f.face_lost_duration >= cfg.FACE_LOST_MIN:
            r[State.ATTENTION].append("Visage non detecte")
        if f.yawn_active:
            r[State.ATTENTION].append("Baillement")
        if cfg.GAZE_AFFECTS_STATE and f.gaze_off_duration >= cfg.GAZE_OFF_MIN:
            r[State.ATTENTION].append(f"Regard hors route {f.gaze_off_duration:.1f} s")
        if cfg.STARE_AFFECTS_STATE and f.stare:
            r[State.ATTENTION].append("Regard fixe")

        for level in (State.SOMNOLENCE, State.FATIGUE, State.ATTENTION):
            if r[level]:
                return level, r[level]
        return State.NORMAL, []

    # ------------------------------------------------------------------
    def classify(self, f, t):
        raw, reasons = self._raw_state(f)
        if raw >= self.state:                 # montee (ou maintien) : immediate
            self.state = raw
            self.reasons = reasons
            self._lower_since = None
        else:                                 # descente : apres un delai stable
            if self._lower_since is None:
                self._lower_since = t
            if t - self._lower_since >= cfg.DOWNGRADE_DELAY:
                self.state = raw
                self.reasons = reasons
                self._lower_since = None
        return self.state
