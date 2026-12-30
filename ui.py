"""
ui.py - Module 10 : affichage temps reel (HUD OpenCV).
NB : les polices OpenCV n'affichent pas les accents -> textes sans accents.
"""
import cv2
import numpy as np
import config as cfg
from classifier import State, LABELS
from score import FatigueScore

COLORS = {                      # BGR
    State.NORMAL: (60, 160, 60),
    State.ATTENTION: (0, 200, 255),
    State.FATIGUE: (0, 130, 255),
    State.SOMNOLENCE: (0, 0, 220),
}
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _text(img, s, org, scale=0.5, color=(255, 255, 255), thick=1):
    cv2.putText(img, s, org, FONT, scale, color, thick, cv2.LINE_AA)


def _score_color(v):
    if v >= cfg.SCORE_HIGH:
        return (40, 40, 230)
    if v >= cfg.SCORE_MEDIUM:
        return (0, 165, 255)
    return (80, 190, 80)


def draw_hud(frame, f, state, reasons, fps, ear_thresh, t, lm=None, score=0.0, night=None, head_ref=(0.0, 0.0)):
    h, w = frame.shape[:2]
    color = COLORS[state]

    # ---- contours yeux / bouche / iris (visage detecte) ----------------
    if lm is not None:
        for idx in (cfg.LEFT_EYE, cfg.RIGHT_EYE):
            pts = lm[idx].astype(np.int32)
            cv2.polylines(frame, [pts], True, (0, 255, 0), 1, cv2.LINE_AA)
        for i in (cfg.MOUTH_TOP, cfg.MOUTH_BOTTOM, cfg.MOUTH_LEFT, cfg.MOUTH_RIGHT):
            cv2.circle(frame, tuple(lm[i].astype(int)), 2, (255, 120, 0), -1)
        nose = lm[cfg.NOSE_TIP].astype(int)
        cv2.circle(frame, tuple(nose), 3, (0, 255, 255), -1)
        if len(lm) >= 478 and f.gaze_x is not None:
            for c in (468, 473):
                cv2.circle(frame, tuple(lm[c].astype(int)), 3, (255, 0, 255), -1, cv2.LINE_AA)
        # fleche de direction de la tete (depuis le nez)
        if f.face_found:
            dx = int(np.clip(-(f.yaw - head_ref[0]) * 1.5, -70, 70))   # yaw > 0 : nez vers la gauche
            dy = int(np.clip((f.pitch - head_ref[1]) * 1.5, -70, 70))
            if cfg.USE_SOLVEPNP:
                cv2.arrowedLine(frame, tuple(nose), (nose[0] + dx, nose[1] + dy), (0, 255, 255), 2, cv2.LINE_AA)

    # ---- bordure clignotante en cas d'alerte ---------------------------
    if state >= State.FATIGUE and int(t * 3) % 2 == 0:
        cv2.rectangle(frame, (0, 0), (w - 1, h - 1), color, 10)

    # ---- bandeau d'etat -------------------------------------------------
    cv2.rectangle(frame, (0, 0), (w, 38), color, -1)
    _text(frame, LABELS[state].upper(), (12, 27), 0.8, (255, 255, 255), 2)

    # ---- panneau d'indicateurs (semi-transparent) -----------------------
    ear_col = (0, 0, 255) if f.eye_closed else (255, 255, 255)
    mar_col = (0, 165, 255) if f.mouth_open_duration > 0 else (255, 255, 255)
    white, grey = (255, 255, 255), (180, 180, 180)
    unit = "deg" if cfg.USE_SOLVEPNP else ""
    rows = [
        (f"EAR : {f.ear:.2f} (seuil {ear_thresh:.2f})", ear_col),
        (f"MAR : {f.mar:.2f} (seuil {cfg.MAR_THRESH:.2f})", mar_col),
        (f"PERCLOS : {f.perclos*100:.0f} %" + ("" if f.perclos_ready else " (...)"), white),
        (f"Yeux fermes : {f.closed_duration:.1f} s", ear_col),
        (f"Clign. : {f.blink_count}  lents(30s) : {f.long_blink_recent}", white),
        (f"Baillements : {f.yawn_count}  Micro-somm. : {f.microsleep_count}", white),
        (f"Tete hors zone : {f.distraction_duration:.1f} s", white),
        (f"Pose Y/P/R : {f.yaw:+.0f}/{f.pitch:+.0f}/{f.roll:+.0f} {unit}", white),
    ]
    if f.gaze_x is not None:
        gcol = (0, 165, 255) if f.gaze_off_duration > 0 else white
        rows.append((f"Regard : x {f.gaze_x:.2f} y {f.gaze_y:.2f}" + ("  FIXE" if f.stare else ""), gcol))
    else:
        rows.append(("Regard : --", grey))
    if f.cnn_p_closed is not None:
        rows.append((f"CNN ferme : {f.cnn_p_closed*100:.0f} %", white))
    if night is not None:
        rows.append((f"Nuit : {night.mode}" + (" (actif)" if night.active else "") + f"  lum {night.luma:.0f}", grey))
    rows.append((f"FPS : {fps:.0f}", grey))

    panel_h = 46 + 20 * len(rows)
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 38), (262, 38 + panel_h - 8), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)
    for i, (s, c) in enumerate(rows):
        _text(frame, s, (10, 60 + i * 20), 0.46, c)

    # ---- jauge du score de fatigue (haut a droite) ----------------------
    gx0, gy0, gw = w - 178, 46, 168
    overlay = frame.copy()
    cv2.rectangle(overlay, (gx0 - 6, gy0 - 4), (w - 4, gy0 + 66), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)
    sc = _score_color(score)
    _text(frame, "SCORE FATIGUE", (gx0, gy0 + 12), 0.45, (220, 220, 220))
    _text(frame, f"{score:.0f}", (gx0, gy0 + 46), 1.1, sc, 2)
    _text(frame, FatigueScore.level(score), (gx0 + 70, gy0 + 44), 0.5, sc, 1)
    cv2.rectangle(frame, (gx0, gy0 + 52), (gx0 + gw, gy0 + 60), (70, 70, 70), -1)
    cv2.rectangle(frame, (gx0, gy0 + 52), (gx0 + int(gw * score / 100.0), gy0 + 60), sc, -1)

    # ---- raisons de l'etat actuel ---------------------------------------
    if reasons:
        _text(frame, " | ".join(reasons), (10, h - 38), 0.55, color, 2)

    # ---- aide + avertissement -------------------------------------------
    _text(frame, "q quitter  c calibrer  r reset  n nuit", (10, h - 18), 0.45, (220, 220, 220))
    _text(frame, "Aide complementaire - pas un dispositif medical",
          (w - 330, h - 18), 0.42, (200, 200, 200))
    return frame
