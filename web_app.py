"""
web_app.py - Application web locale : http://localhost:8000

  python web_app.py                 # ouvre le navigateur sur http://localhost:8000
  python web_app.py --port 8080     # autre port
  python web_app.py --no-browser    # ne pas ouvrir le navigateur

Dans la page : on tape le nom du conducteur, "Demarrer le trajet" lance la webcam et la
detection (la video s'affiche dans la page), "Terminer le trajet" arrete et affiche le resume.
Chaque conducteur a sa fiche (historique, moyennes, graphique, rapports, export CSV).

Securite : le serveur n'ecoute QUE sur cet ordinateur (127.0.0.1), refuse les requetes dont
l'en-tete Host n'est pas localhost, et exige un en-tete special pour les actions (POST).
Aucune bibliotheque a installer : tout repose sur la bibliotheque standard de Python.
"""
import argparse
import csv
import io
import json
import os
import queue
import re
import sys
import threading
import time
import unicodedata
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)                       # logs/, data/ et web/ sont dans le dossier du projet

import cv2                           # noqa: E402

import config as cfg                 # noqa: E402
import main as detection             # noqa: E402
from drivers_db import DriversDB, clean_name, verdict   # noqa: E402
from report import REPORT_STYLE      # noqa: E402

WEB_DIR = os.path.join(BASE, "web")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}
MAX_BODY = 4096
CMD_KEYS = {"stop": ord("q"), "calibrate": ord("c"), "reset": ord("r"), "night": ord("n")}


# ------------------------------------------------------------------ affichage web
class WebDisplay:
    """Meme interface que CvDisplay, mais les images vont au navigateur (flux MJPEG)."""

    def __init__(self):
        self.cond = threading.Condition()
        self.jpeg = None
        self.seq = 0
        self.closed = False
        self.cmds = queue.Queue()
        self.stop = threading.Event()
        self.info = {}
        self.phase_name = "starting"

    # --- appele par la detection (thread de session)
    def show(self, img):
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 72])
        if ok:
            with self.cond:
                self.jpeg = buf.tobytes()
                self.seq += 1
                self.cond.notify_all()
        if self.stop.is_set():
            return ord("q")
        try:
            return self.cmds.get_nowait()
        except queue.Empty:
            return 255

    def phase(self, name):
        self.phase_name = name

    def update(self, info):
        self.info = info

    def close(self):
        with self.cond:
            self.closed = True
            self.cond.notify_all()

    # --- appele par le serveur
    def wait_frame(self, last_seq, timeout=1.0):
        with self.cond:
            if self.seq == last_seq and not self.closed:
                self.cond.wait(timeout)
            return self.jpeg, self.seq


class TripManager:
    """Un seul trajet a la fois ; la detection tourne dans un thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.display = None
        self.driver = None
        self.started = 0.0
        self.error = None
        self.session_no = 0          # +1 a chaque trajet termine
        self.last_trip_id = None
        self.last_result = None      # "saved" | "short" | "aborted" | "error"

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, name):
        with self.lock:
            if self.running():
                raise RuntimeError("busy")
            self.display = WebDisplay()
            self.driver = name
            self.error = None
            self.started = time.time()
            self.thread = threading.Thread(target=self._run, args=(name, self.display), daemon=True)
            self.thread.start()

    def _run(self, name, display):
        result_kind, trip_id = "aborted", None
        try:
            res = detection.run_session(display, driver_name=name, open_report=False)
            if res is not None:
                trip_id = res["trip_id"]
                result_kind = "saved" if trip_id else "short"
        except RuntimeError as exc:
            self.error = str(exc)
            result_kind = "error"
        except Exception as exc:                                   # noqa: BLE001
            self.error = f"Erreur inattendue : {exc}"
            result_kind = "error"
        finally:
            display.close()
            with self.lock:
                self.last_trip_id = trip_id
                self.last_result = result_kind
                self.session_no += 1

    def command(self, cmd):
        d = self.display
        if not self.running() or d is None:
            return False
        if cmd == "stop":
            d.stop.set()
        else:
            d.cmds.put(CMD_KEYS[cmd])
        return True

    def status(self):
        d = self.display
        running = self.running()
        return {"running": running, "driver": self.driver if running else None,
                "phase": d.phase_name if (running and d) else None,
                "elapsed": round(time.time() - self.started, 1) if running else 0,
                "info": d.info if (running and d) else {}, "error": self.error,
                "session_no": self.session_no, "last_trip_id": self.last_trip_id,
                "last_result": self.last_result}

    def shutdown(self):
        if self.running() and self.display:
            self.display.stop.set()
            self.thread.join(timeout=15)


TRIPS = TripManager()


# ------------------------------------------------------------------------- outils
def _plain(o):
    """Convertit les nombres numpy (float32...) pour json.dumps."""
    return o.item() if hasattr(o, "item") else str(o)


def csv_safe(value):
    """Evite l'injection de formules quand le CSV est ouvert dans Excel (=, +, -, @)."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def trip_dict(row):
    d = dict(row)
    d["verdict"] = verdict(d["score_max"] or 0, d["score_mean"] or 0,
                           d["pct_somnolence"] or 0, d["microsleeps"] or 0)
    d["has_report"] = bool(d.get("report_path"))
    d.pop("report_path", None)
    d.pop("csv_path", None)
    return d


def file_name(name):
    """Nom utilisable dans un fichier : sans accents, espaces ni caracteres speciaux."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9-]+", "_", ascii_name).strip("_")[:40] or "conducteur"


def file_day(iso):
    """2026-12-28T00:07:12 -> 28-12-2026"""
    return "-".join(reversed(iso[:10].split("-")))


def safe_log_path(path):
    """Chemin d'un rapport, accepte seulement s'il est dans le dossier logs/."""
    if not path:
        return None
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(BASE, path))
    root = os.path.realpath(os.path.join(BASE, cfg.LOG_DIR))
    return full if full.startswith(root + os.sep) and os.path.isfile(full) else None


class Handler(BaseHTTPRequestHandler):
    server_version = "VigilanceConducteur"
    allowed_hosts = ("localhost", "127.0.0.1", "[::1]")

    def log_message(self, fmt, *args):                # console silencieuse
        pass

    # ---- reponses
    def _send(self, code, body, ctype, extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=_plain), "application/json; charset=utf-8")

    def _error(self, code, msg):
        self._json({"error": msg}, code)

    # ---- controles de securite
    def _host_ok(self):
        host = self.headers.get("Host") or ""
        if host.startswith("["):
            host = host.split("]")[0] + "]"
        elif ":" in host:
            host = host.rsplit(":", 1)[0]
        return host in self.allowed_hosts

    def _post_ok(self):
        if self.headers.get("X-Requested-With") != "fetch":
            return False
        origin = self.headers.get("Origin")
        if origin:
            o = urlparse(origin)
            return o.hostname in ("localhost", "127.0.0.1", "::1") and o.port == self.server.server_address[1]
        return True

    # ---- GET
    def do_GET(self):
        if not self._host_ok():
            return self._error(403, "Hote refuse")
        path = urlparse(self.path).path
        try:
            if path in STATIC:
                name, ctype = STATIC[path]
                with open(os.path.join(WEB_DIR, name), "rb") as fh:
                    data = fh.read()
                csp = {"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                                                  "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
                return self._send(200, data, ctype, csp)
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            if path == "/api/status":
                return self._json(TRIPS.status())
            if path == "/video.mjpg":
                return self._stream()
            if path == "/api/drivers":
                db = DriversDB()
                try:
                    return self._json([dict(r) for r in db.list_drivers()])
                finally:
                    db.close()
            m = re.fullmatch(r"/api/drivers/(\d+)", path)
            if m:
                return self._driver_detail(int(m.group(1)))
            m = re.fullmatch(r"/api/drivers/(\d+)/export\.csv", path)
            if m:
                return self._export_driver(int(m.group(1)))
            m = re.fullmatch(r"/api/trips/(\d+)/export\.csv", path)
            if m:
                return self._export_trip(int(m.group(1)))
            m = re.fullmatch(r"/api/trips/(\d+)", path)
            if m:
                return self._trip_detail(int(m.group(1)))
            m = re.fullmatch(r"/report/(\d+)", path)
            if m:
                return self._report(int(m.group(1)), dark=urlparse(self.path).query == "nuit=1")
            return self._error(404, "Introuvable")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _driver_detail(self, driver_id):
        db = DriversDB()
        try:
            name = db.driver_name(driver_id)
            if name is None:
                return self._error(404, "Conducteur introuvable")
            self._json({"id": driver_id, "name": name, "summary": db.summary(driver_id),
                        "trips": [trip_dict(t) for t in db.trips_of(driver_id)]})
        finally:
            db.close()

    def _trip_detail(self, trip_id):
        db = DriversDB()
        try:
            row = db.get_trip(trip_id)
            if row is None:
                return self._error(404, "Trajet introuvable")
            self._json({"trip": trip_dict(row), "driver": {"id": row["driver_id"],
                        "name": db.driver_name(row["driver_id"])}, "summary": db.summary(row["driver_id"])})
        finally:
            db.close()

    def _report(self, trip_id, dark=False):
        db = DriversDB()
        try:
            row = db.get_trip(trip_id)
        finally:
            db.close()
        full = safe_log_path(row["report_path"]) if row else None
        if not full:
            return self._error(404, "Rapport introuvable")
        with open(full, encoding="utf-8") as fh:
            page = fh.read()
        # Meme style pour tous les rapports, y compris ceux crees avant la v6.
        page = re.sub(r"<style>.*?</style>", lambda _: REPORT_STYLE, page, count=1, flags=re.S)
        if dark:
            page = page.replace('<html lang="fr">', '<html lang="fr" data-theme="dark">', 1)
        self._send(200, page, "text/html; charset=utf-8",
                   {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"})

    # ---- exports CSV (format Excel francais : point-virgule, virgule decimale)
    def _export_driver(self, driver_id):
        """Tous les trajets : trajets_<nom>_<jour>.csv, ou _du_<jour>_au_<jour> s'il y en a plusieurs."""
        db = DriversDB()
        try:
            name = db.driver_name(driver_id)
            trips = db.trips_of(driver_id)
        finally:
            db.close()
        if name is None:
            return self._error(404, "Conducteur introuvable")
        days = [file_day(t["started"]) for t in trips]
        if not days:
            period = ""
        elif days[0] == days[-1]:
            period = f"_{days[0]}"
        else:
            period = f"_du_{days[0]}_au_{days[-1]}"
        self._send_csv(name, trips, f"trajets_{file_name(name)}{period}.csv")

    def _export_trip(self, trip_id):
        """Un trajet : trajet_<nom>_<jour>.csv (avec l'heure s'il y a plusieurs trajets ce jour-la)."""
        db = DriversDB()
        try:
            row = db.get_trip(trip_id)
            if row is None:
                return self._error(404, "Trajet introuvable")
            name = db.driver_name(row["driver_id"])
            same_day = [t for t in db.trips_of(row["driver_id"]) if t["started"][:10] == row["started"][:10]]
        finally:
            db.close()
        hour = f"_{row['started'][11:13]}h{row['started'][14:16]}" if len(same_day) > 1 else ""
        self._send_csv(name, [row], f"trajet_{file_name(name)}_{file_day(row['started'])}{hour}.csv")

    def _send_csv(self, name, rows, filename):
        def num(v):
            return f"{v or 0:.1f}".replace(".", ",")
        out = io.StringIO()
        w = csv.writer(out, delimiter=";")
        w.writerow(["conducteur", "date", "heure", "duree_s", "score_moyen", "score_max", "pct_normal", "pct_attention",
                    "pct_fatigue", "pct_somnolence", "clignements", "clignements_lents", "baillements",
                    "micro_sommeils", "fermeture_max_s", "resultat"])
        # un nom qui commence par = + - @ serait lu comme une formule par Excel
        safe = "'" + name if name[:1] in "=+-@" else name
        for t in map(trip_dict, rows):
            w.writerow([safe, file_day(t["started"]).replace("-", "/"), t["started"][11:16], round(t["duration_s"]),
                        num(t["score_mean"]), num(t["score_max"]), num(t["pct_normal"]), num(t["pct_attention"]),
                        num(t["pct_fatigue"]), num(t["pct_somnolence"]), t["blinks"], t["slow_blinks"],
                        t["yawns"], t["microsleeps"], num(t["closed_max_s"]), t["verdict"]])
        self._send(200, "\ufeff" + out.getvalue(), "text/csv; charset=utf-8",
                   {"Content-Disposition": f'attachment; filename="{filename}"'})

    def _stream(self):
        disp = TRIPS.display
        if disp is None or not TRIPS.running():
            return self._error(404, "Aucun trajet en cours")
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        last = 0
        try:
            while True:
                jpeg, seq = disp.wait_frame(last, timeout=1.0)
                if disp.closed:
                    break
                if jpeg is None or seq == last:
                    continue
                last = seq
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    # ---- POST (actions)
    def do_POST(self):
        if not self._host_ok():
            return self._error(403, "Hote refuse")
        if not self._post_ok():
            return self._error(403, "Requete refusee")
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._error(413, "Requete trop grande")
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "Requete invalide")

        if path == "/api/trip/start":
            name = clean_name(str(data.get("name", "")))
            if not name:
                return self._error(400, "Le nom du conducteur est vide.")
            try:
                db = DriversDB()
                db.get_or_create_driver(name)
                db.close()
                TRIPS.start(name)
            except RuntimeError:
                return self._error(409, "Un trajet est déjà en cours.")
            return self._json({"ok": True, "name": name})
        if path == "/api/trip/command":
            cmd = data.get("cmd")
            if cmd not in CMD_KEYS:
                return self._error(400, "Commande inconnue")
            return self._json({"ok": TRIPS.command(cmd)})
        m = re.fullmatch(r"/api/trips/(\d+)/delete", path)
        if m:
            db = DriversDB()
            try:
                db.delete_trip(int(m.group(1)))
            finally:
                db.close()
            return self._json({"ok": True})
        m = re.fullmatch(r"/api/drivers/(\d+)/delete", path)
        if m:
            if TRIPS.running():
                return self._error(409, "Terminez d'abord le trajet en cours.")
            db = DriversDB()
            try:
                db.delete_driver(int(m.group(1)))
            finally:
                db.close()
            return self._json({"ok": True})
        return self._error(404, "Introuvable")


def make_server(port):
    last_err = None
    for p in range(port, port + 10):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            srv.daemon_threads = True
            return srv
        except OSError as exc:
            last_err = exc
    raise last_err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    srv = make_server(args.port)
    url = f"http://localhost:{srv.server_address[1]}"
    print(f"Application disponible sur {url}   (Ctrl+C pour arreter le serveur)")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nArret du serveur...")
    finally:
        TRIPS.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
