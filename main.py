"""
main.py - Point d'entree : relie tous les modules.

Utilisation :
    python main.py                    # webcam
    python main.py --video test.mp4   # fichier video
    python main.py --no-calib         # sans calibration
    python main.py --test-ntfy        # notification de test sur le telephone
    python main.py --driver "Ahmed"   # trajet enregistre dans la base du conducteur (voir app.py)

Interface web (recommandee) :  python web_app.py  ->  http://localhost:8000

Touches : q = quitter | c = recalibrer | r = remettre les compteurs a zero | n = mode nuit
A la fermeture, un rapport de session (HTML + CSV) est genere dans le dossier logs/.
"""
import argparse
import csv
import os
import sys
import time
import webbrowser

os.environ.setdefault("GLOG_minloglevel", "2")   # masque les messages techniques de MediaPipe
from datetime import datetime

import cv2
import numpy as np

import config as cfg
from video import VideoSource
from face_landmarks import FaceLandmarkDetector
from head_pose import HeadPoseEstimator
from metrics import Calibration, compute_measures
from night import NightMode
from eye_cnn import EyeCNN
from analyzer import TemporalAnalyzer
from classifier import DriverStateClassifier, LABELS
from score import FatigueScore
from plots import LivePlots
from report import SessionRecorder
from alerts import AlertManager
from notifier import NtfyNotifier
from arduino_link import ArduinoLink
from ui import draw_hud
from drivers_db import DriversDB, clean_name

WINDOW = "Detection de fatigue - Vision Artificielle"


class SessionAbort(Exception):
    """Arret demande pendant la calibration (touche q ou bouton Terminer)."""


class CvDisplay:
    """Affichage console : fenetre OpenCV + clavier. (L'interface web a son propre affichage.)"""

    def show(self, img):
        cv2.imshow(WINDOW, img)
        return cv2.waitKey(1) & 0xFF          # 255 = aucune touche

    def phase(self, name):
        pass

    def update(self, info):
        pass

    def close(self):
        cv2.destroyAllWindows()


def default_calibration():
    if cfg.USE_SOLVEPNP:
        return Calibration()
    return Calibration(yaw0=0.5, pitch0=0.5, yaw_tol=cfg.YAW_TOL, pitch_tol=cfg.PITCH_TOL)


def calibrate(video, detector, pose, night, display):
    """
    Pendant ~4 s (yeux ouverts, regard devant, bouche fermee) on mesure :
      - l'EAR moyen de la personne          -> seuil personnalise
      - la position normale de la tete      -> centre (yaw / pitch en degres)
      - la position normale de l'iris       -> centre du regard
    """
    def banner(frame, line1, line2):
        cv2.rectangle(frame, (0, 0), (frame.shape[1], 70), (40, 40, 40), -1)
        cv2.putText(frame, line1, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
        cv2.putText(frame, line2, (10, 56), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
        if display.show(frame) == ord("q"):
            raise SessionAbort()

    display.phase("calibration")

    # ---- Phase 0 : echauffement --------------------------------------
    # Le 1er appel a MediaPipe charge le modele (plusieurs secondes) et la
    # camera ajuste son exposition : on attend un visage stable AVANT de mesurer.
    t0, face_frames = time.time(), 0
    while face_frames < cfg.WARMUP_FACE_FRAMES and time.time() - t0 < cfg.WARMUP_MAX_SECONDS:
        ok, frame = video.read()
        if not ok:
            break
        frame = night.process(frame)
        face_frames = face_frames + 1 if detector.detect(frame) is not None else 0
        banner(frame, "PREPARATION : placez-vous face a la camera",
               "(chargement du modele...)")

    # ---- Phase 1 : mesure ---------------------------------------------
    pose.reset()
    ears, yaws, pitches, gxs, gys = [], [], [], [], []
    t0 = time.time()
    while time.time() - t0 < cfg.CALIBRATION_SECONDS:
        ok, frame = video.read()
        if not ok:
            break
        frame = night.process(frame)
        lm = detector.detect(frame)
        if lm is not None:
            m = compute_measures(lm, frame.shape, pose)
            ears.append(m.ear)
            if m.yaw is not None:
                yaws.append(m.yaw)
                pitches.append(m.pitch)
            if m.gaze_x is not None:
                gxs.append(m.gaze_x)
                gys.append(m.gaze_y)
        left = cfg.CALIBRATION_SECONDS - (time.time() - t0)
        banner(frame, f"CALIBRATION {left:.0f}s : regardez devant, yeux ouverts,",
               "bouche fermee, sans bouger la tete")

    cal = default_calibration()
    if len(ears) < cfg.CALIBRATION_MIN_SAMPLES:
        print("[calibration] Visage non detecte -> valeurs par defaut.")
        return cal
    cal.ear_thr = float(np.clip(np.median(ears) * cfg.EAR_RATIO, cfg.EAR_MIN, cfg.EAR_MAX))
    if len(yaws) >= cfg.CALIBRATION_MIN_SAMPLES:
        cal.yaw0, cal.pitch0 = float(np.median(yaws)), float(np.median(pitches))
    if len(gxs) >= cfg.CALIBRATION_MIN_SAMPLES:
        cal.gaze_x0, cal.gaze_y0 = float(np.median(gxs)), float(np.median(gys))
    unit = "deg" if cfg.USE_SOLVEPNP else ""
    print(f"[calibration] EAR ouvert = {np.median(ears):.3f} -> seuil = {cal.ear_thr:.3f} | "
          f"tete : yaw = {cal.yaw0:.1f}{unit}, pitch = {cal.pitch0:.1f}{unit} | "
          f"regard : x = {cal.gaze_x0:.2f}, y = {cal.gaze_y0:.2f}")
    return cal


def show_report(path, open_it=True):
    print(f"Rapport de session : {os.path.abspath(path)}")
    if cfg.OPEN_REPORT and open_it:
        try:
            webbrowser.open("file:///" + os.path.abspath(path).replace("\\", "/"))
        except Exception:
            pass


def run_session(display, driver_name=None, video_file=None, no_calib=False, open_report=True):
    """
    Un trajet complet : camera -> calibration -> detection -> rapport (+ base de donnees).
    `display` fournit show(img) -> touche, phase(nom), update(infos), close().
    Retourne un dict {trip_id, html, csv, stats} (trip_id = None si non enregistre),
    ou None si le trajet a ete arrete pendant la calibration.
    Leve RuntimeError si la camera ne s'ouvre pas.
    """
    video = VideoSource(video_file)
    detector = FaceLandmarkDetector()
    pose = HeadPoseEstimator(cfg.POSE_SMOOTH)
    night = NightMode()
    eye_cnn = EyeCNN()
    alerts = AlertManager()
    notifier = NtfyNotifier()
    arduino = ArduinoLink()
    classifier = DriverStateClassifier()
    score = FatigueScore()
    plots = LivePlots()
    recorder = SessionRecorder()
    log_file = None
    log_path = None
    cal = default_calibration()
    result = None
    try:
        if not (video_file or no_calib):
            cal = calibrate(video, detector, pose, night, display)
        analyzer = TemporalAnalyzer(cal)
        display.phase("running")

        # ---- journal CSV des changements d'etat (utile pour l'evaluation) ----
        os.makedirs(cfg.LOG_DIR, exist_ok=True)
        log_path = os.path.join(cfg.LOG_DIR, f"events_{datetime.now():%Y%m%d_%H%M%S}.csv")
        log_file = open(log_path, "w", newline="", encoding="utf-8")
        log = csv.writer(log_file)
        log.writerow(["temps_s", "etat", "EAR", "MAR", "PERCLOS", "score", "raisons"])

        start = time.time()
        started_at = datetime.now().isoformat(timespec="seconds")
        last_t, fps = start, 0.0
        last_state = None
        t = 0.0

        while True:
            ok, frame = video.read()
            if not ok:
                break
            t = time.time() - start
            frame = night.process(frame)                     # mode nuit (CLAHE) si cabine sombre

            # 1) landmarks  ->  2) mesures instantanees  ->  3) CNN (option)
            lm = detector.detect(frame)
            cnn_p = None
            if lm is not None:
                m = compute_measures(lm, frame.shape, pose)
                cnn_p = eye_cnn.predict(frame, lm)
                feats = analyzer.update(t, m, cnn_p)         # 4) analyse temporelle
            else:
                feats = analyzer.update(t, None)

            # 5) classification  ->  score  ->  alertes
            state = classifier.classify(feats, t)
            sc = score.update(feats, t, state)
            alerts.update(state, t)
            notifier.notify(state, classifier.reasons, t)    # telephone (avec delai minimum)

            if state != last_state:
                arduino.send_state(state)                    # LED + buzzer Arduino
                log.writerow([f"{t:.1f}", LABELS[state], f"{feats.ear:.3f}", f"{feats.mar:.3f}",
                              f"{feats.perclos:.2f}", f"{sc:.0f}", " | ".join(classifier.reasons)])
                log_file.flush()
                recorder.event(t, state, classifier.reasons)
                last_state = state

            # 6) affichage : video + courbes en direct
            now = time.time()
            fps = 0.9 * fps + 0.1 * (1.0 / max(now - last_t, 1e-6))
            last_t = now
            recorder.add(t, feats, state, sc, fps)
            if feats.face_found:
                plots.add(t, feats.ear, feats.mar, sc, analyzer.ear_thresh)
            draw_hud(frame, feats, state, classifier.reasons, fps, analyzer.ear_thresh, t, lm, sc, night,
                     (cal.yaw0, cal.pitch0))
            panel = plots.draw(frame.shape[1])
            display.update({
                "t": round(float(t), 1), "state": int(state), "label": LABELS[state], "score": int(round(float(sc))),
                "ear": round(float(feats.ear), 3), "mar": round(float(feats.mar), 3),
                "perclos": int(round(float(feats.perclos) * 100)),
                "closed": round(float(feats.closed_duration), 1), "face": bool(feats.face_found),
                "blinks": int(feats.blink_count), "slow": int(feats.long_blink_total),
                "yawns": int(feats.yawn_count), "micro": int(feats.microsleep_count),
                "yaw": int(round(float(feats.yaw))), "pitch": int(round(float(feats.pitch))), "night": str(night.mode),
                "fps": int(round(float(fps))), "reasons": [str(x) for x in classifier.reasons]})
            key = display.show(np.vstack([frame, panel]))

            if key == ord("q"):
                break
            elif key == ord("r"):
                analyzer.reset_counters()
                classifier.reset()
                score.reset()
            elif key == ord("n"):
                print(f"[nuit] mode = {night.cycle()}")
            elif key == ord("c") and not video_file:
                try:
                    cal = calibrate(video, detector, pose, night, display)
                except SessionAbort:
                    break
                display.phase("running")
                analyzer = TemporalAnalyzer(cal)
                classifier.reset()
                score.reset()
                plots.clear()
    except SessionAbort:
        pass
    finally:
        if log_file:
            log_file.close()
        video.release()
        detector.close()
        alerts.close()
        arduino.close()
        display.close()
        if log_path:
            print(f"Journal enregistre : {log_path}")
        if recorder.samples:
            display.phase("saving")
            meta = {"_ear_thr": cal.ear_thr,
                    "Seuil EAR calibré": f"{cal.ear_thr:.3f}",
                    "Pose de la tête": "3D (solvePnP)" if cfg.USE_SOLVEPNP else "2D (ratios)",
                    "Mode nuit": night.mode, "CNN œil": "actif" if eye_cnn.available else "inactif",
                    "Source": video_file or "webcam"}
            if driver_name:
                meta = {"Conducteur": driver_name, **meta}
            stats = recorder.stats()
            keep = stats["duree"] >= cfg.MIN_TRIP_SECONDS
            html_path, csv_path = recorder.save(meta)
            print(f"Mesures enregistrees : {csv_path}")
            trip_id = None
            if driver_name and keep:
                db = DriversDB()
                trip_id = db.add_trip(db.get_or_create_driver(driver_name), stats, html_path, csv_path,
                                      started=started_at)
                db.close()
                print(f"[trajet] enregistre pour {driver_name} (n°{trip_id})")
            elif driver_name:
                print(f"[trajet] trop court (< {cfg.MIN_TRIP_SECONDS} s) : non enregistre.")
            show_report(html_path, open_it=open_report)
            result = {"trip_id": trip_id, "html": html_path, "csv": csv_path, "stats": stats}
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default=None, help="fichier video (sinon webcam)")
    ap.add_argument("--no-calib", action="store_true", help="ignorer la calibration")
    ap.add_argument("--test-ntfy", action="store_true", help="envoyer une notification de test et quitter")
    ap.add_argument("--driver", default=None, help="nom du conducteur : le trajet est enregistre dans sa fiche")
    ap.add_argument("--no-open", action="store_true", help="ne pas ouvrir le rapport dans le navigateur")
    args = ap.parse_args()
    driver_name = clean_name(args.driver) if args.driver else None

    if args.test_ntfy:
        NtfyNotifier().send_test()
        return
    try:
        run_session(CvDisplay(), driver_name=driver_name, video_file=args.video,
                    no_calib=args.no_calib, open_report=not args.no_open)
    except RuntimeError as exc:
        print(f"[erreur] {exc}")
        sys.exit(2)


if __name__ == "__main__":
    main()
