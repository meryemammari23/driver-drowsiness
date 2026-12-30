"""
app.py - Application "Conducteurs" (interface Tkinter).

  1. On tape (ou on choisit) le nom du conducteur.
  2. "Demarrer le trajet" lance automatiquement la webcam et la detection (main.py).
  3. On termine le trajet avec la touche q dans la fenetre video.
  4. Un resume du trajet s'affiche, et il est ajoute a la fiche du conducteur
     (historique, moyennes, graphique, rapport detaille).

Lancement :  python app.py     (ou double-clic sur lancer_app.bat)
Aucune bibliotheque en plus : Tkinter et SQLite sont fournis avec Python.
"""
import csv
import os
import subprocess
import sys
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)                       # logs/ et data/ sont toujours dans le dossier du projet

import config as cfg                 # noqa: E402
from drivers_db import DriversDB, clean_name, verdict   # noqa: E402

NAVY, ORANGE, BG, WHITE, GREY = "#14213D", "#F28C38", "#F5F3EE", "#FFFFFF", "#4A5568"
GREEN, YELLOW, AMBER, RED = "#1F7A4A", "#E8A400", "#E8731A", "#C62828"
VERDICT_COLOR = {"Vigilance bonne": GREEN, "Vigilance moyenne": YELLOW,
                 "Fatigue détectée": AMBER, "Somnolence détectée": RED}


# --------------------------------------------------------------- utilitaires
def fmt_date(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return str(iso or "")


def fmt_duration(sec):
    sec = int(round(sec or 0))
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min {s:02d} s"
    return f"{s} s"


def trip_verdict(row):
    return verdict(row["score_max"] or 0, row["score_mean"] or 0,
                   row["pct_somnolence"] or 0, row["microsleeps"] or 0)


def open_file(path):
    """Ouvre un fichier avec le programme par defaut (navigateur pour le rapport HTML)."""
    full = path if os.path.isabs(path) else os.path.join(BASE, path)
    if not os.path.exists(full):
        messagebox.showwarning("Fichier introuvable", f"Le fichier n'existe plus :\n{full}")
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(full)                                   # noqa: S606
        else:
            webbrowser.open("file:///" + full.replace("\\", "/").lstrip("/"))
    except Exception as exc:                                     # pragma: no cover
        messagebox.showerror("Erreur", f"Impossible d'ouvrir le fichier :\n{exc}")


# ------------------------------------------------------------------- appli
class App(tk.Tk):
    def __init__(self, db=None):
        super().__init__()
        self.title("Vigilance conducteur - Détection de fatigue")
        self.geometry("1200x720")
        self.minsize(980, 620)
        self.configure(bg=BG)
        self.db = db or DriversDB()
        self.proc = None
        self.running_driver = None
        self.before_trip_id = 0
        self.selected_driver = None            # id du conducteur affiche a droite
        self._build_style()
        self._build_ui()
        self.refresh_drivers()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ interface
    def _build_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("Treeview", rowheight=28, font=("Segoe UI", 10), background=WHITE,
                     fieldbackground=WHITE, borderwidth=0)
        st.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background=NAVY,
                     foreground=WHITE, relief="flat")
        st.map("Treeview.Heading", background=[("active", NAVY)])
        st.map("Treeview", background=[("selected", "#FBD9B8")], foreground=[("selected", NAVY)])

    def _build_ui(self):
        top = tk.Frame(self, bg=NAVY, height=64)
        top.pack(fill="x")
        tk.Label(top, text="Vigilance conducteur", bg=NAVY, fg=WHITE,
                 font=("Segoe UI", 20, "bold")).pack(side="left", padx=22, pady=12)
        tk.Label(top, text="Détection de fatigue et de somnolence par vision artificielle",
                 bg=NAVY, fg="#C9D1E0", font=("Segoe UI", 11)).pack(side="left", pady=12)
        tk.Frame(self, bg=ORANGE, height=4).pack(fill="x")

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=14)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ---- colonne gauche : conducteurs + demarrage
        left = tk.Frame(body, bg=BG, width=330)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 16))
        left.grid_propagate(False)
        tk.Label(left, text="Conducteur", bg=BG, fg=NAVY, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.name_var = tk.StringVar()
        self.entry = tk.Entry(left, textvariable=self.name_var, font=("Segoe UI", 14), relief="solid", bd=1)
        self.entry.pack(fill="x", pady=(6, 10), ipady=6)
        self.entry.bind("<Return>", lambda e: self.start_trip())
        self.start_btn = tk.Button(left, text="▶  Démarrer le trajet", bg=ORANGE, fg=NAVY,
                                   activebackground="#E07A25", font=("Segoe UI", 13, "bold"),
                                   relief="flat", cursor="hand2", command=self.start_trip)
        self.start_btn.pack(fill="x", ipady=10)
        self.status = tk.Label(left, text="Saisissez un nom puis démarrez le trajet.", bg=BG, fg=GREY,
                               font=("Segoe UI", 10), wraplength=320, justify="left")
        self.status.pack(anchor="w", pady=(8, 14))

        tk.Label(left, text="Conducteurs enregistrés", bg=BG, fg=NAVY,
                 font=("Segoe UI", 12, "bold")).pack(anchor="w")
        box = tk.Frame(left, bg=BG)
        box.pack(fill="both", expand=True, pady=(6, 6))
        self.drivers_tv = ttk.Treeview(box, columns=("name", "n"), show="headings", selectmode="browse")
        self.drivers_tv.heading("name", text="Nom")
        self.drivers_tv.heading("n", text="Trajets")
        self.drivers_tv.column("name", width=220)
        self.drivers_tv.column("n", width=70, anchor="center")
        self.drivers_tv.pack(fill="both", expand=True)
        self.drivers_tv.bind("<<TreeviewSelect>>", self.on_select_driver)
        tk.Button(left, text="Supprimer ce conducteur", relief="flat", bg="#E6E2DA", fg=RED,
                  font=("Segoe UI", 10), cursor="hand2",
                  command=self.delete_driver).pack(fill="x", ipady=4)

        # ---- colonne droite : fiche du conducteur
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=1)
        self.title_lbl = tk.Label(right, text="Aucun conducteur sélectionné", bg=BG, fg=NAVY,
                                  font=("Segoe UI", 18, "bold"), anchor="w")
        self.title_lbl.grid(row=0, column=0, sticky="ew")
        self.kpi_frame = tk.Frame(right, bg=BG)
        self.kpi_frame.grid(row=1, column=0, sticky="ew", pady=(8, 8))
        self.kpi_labels = {}
        for i, (key, label) in enumerate([("n", "Trajets"), ("total", "Durée totale"),
                                          ("mean", "Score moyen"), ("max", "Score maximum"),
                                          ("micro", "Micro-sommeils")]):
            card = tk.Frame(self.kpi_frame, bg=WHITE, highlightthickness=0)
            card.grid(row=0, column=i, padx=(0, 10), sticky="nsew")
            self.kpi_frame.columnconfigure(i, weight=1, uniform="kpi")
            tk.Frame(card, bg=ORANGE, height=4).pack(fill="x")
            v = tk.Label(card, text="-", bg=WHITE, fg=NAVY, font=("Segoe UI", 18, "bold"))
            v.pack(pady=(6, 0))
            tk.Label(card, text=label, bg=WHITE, fg=GREY, font=("Segoe UI", 9)).pack(pady=(0, 8))
            self.kpi_labels[key] = v
        self.chart = tk.Canvas(right, bg=WHITE, height=190, highlightthickness=0)
        self.chart.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.chart.bind("<Configure>", lambda e: self.draw_chart())

        tbox = tk.Frame(right, bg=BG)
        tbox.grid(row=3, column=0, sticky="nsew")
        cols = [("date", "Date", 135), ("dur", "Durée", 95), ("mean", "Score moy.", 90),
                ("max", "Score max", 90), ("normal", "% Normal", 85), ("micro", "Micro-somm.", 100),
                ("yawn", "Bâill.", 60), ("verdict", "Résultat", 170)]
        self.trips_tv = ttk.Treeview(tbox, columns=[c[0] for c in cols], show="headings", selectmode="browse")
        for key, title, w in cols:
            self.trips_tv.heading(key, text=title)
            self.trips_tv.column(key, width=w, anchor="w" if key in ("date", "verdict") else "center")
        for name, color in VERDICT_COLOR.items():
            self.trips_tv.tag_configure(name, foreground=color)
        sb = ttk.Scrollbar(tbox, orient="vertical", command=self.trips_tv.yview)
        self.trips_tv.configure(yscrollcommand=sb.set)
        self.trips_tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.trips_tv.bind("<Double-1>", lambda e: self.open_selected_report())

        bar = tk.Frame(right, bg=BG)
        bar.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        for text, cmd in [("Voir le résumé", self.show_selected_summary),
                          ("Ouvrir le rapport détaillé", self.open_selected_report),
                          ("Exporter en CSV", self.export_csv),
                          ("Supprimer le trajet", self.delete_selected_trip)]:
            tk.Button(bar, text=text, command=cmd, relief="flat", bg=NAVY, fg=WHITE, cursor="hand2",
                      font=("Segoe UI", 10)).pack(side="left", padx=(0, 8), ipady=4, ipadx=8)
        tk.Label(right, text="Aide complémentaire à la vigilance : ce système n'est pas un dispositif médical "
                             "et ne garantit pas la sécurité routière.",
                 bg=BG, fg=GREY, font=("Segoe UI", 8)).grid(row=5, column=0, sticky="w", pady=(8, 0))

    # ------------------------------------------------------------- donnees
    def refresh_drivers(self, select_id=None):
        self.drivers_tv.delete(*self.drivers_tv.get_children())
        for d in self.db.list_drivers():
            self.drivers_tv.insert("", "end", iid=str(d["id"]), values=(d["name"], d["n_trips"]))
        select_id = select_id or self.selected_driver
        if select_id and self.drivers_tv.exists(str(select_id)):
            self.drivers_tv.selection_set(str(select_id))
            self.drivers_tv.see(str(select_id))
            self.selected_driver = int(select_id)
            self.show_driver(int(select_id))          # direct : l'evenement de selection arrive plus tard
        else:
            self.selected_driver = None
            self.show_driver(None)

    def on_select_driver(self, _event=None):
        sel = self.drivers_tv.selection()
        if not sel:
            return
        self.selected_driver = int(sel[0])
        self.name_var.set(self.db.driver_name(self.selected_driver) or "")
        self.show_driver(self.selected_driver)

    def show_driver(self, driver_id):
        self.trips_tv.delete(*self.trips_tv.get_children())
        if driver_id is None:
            self.title_lbl.config(text="Aucun conducteur sélectionné")
            for lbl in self.kpi_labels.values():
                lbl.config(text="-")
            self._trips = []
            self.draw_chart()
            return
        self.title_lbl.config(text=self.db.driver_name(driver_id) or "")
        sm = self.db.summary(driver_id)
        self.kpi_labels["n"].config(text=str(sm["n"]))
        self.kpi_labels["total"].config(text=fmt_duration(sm["total_s"]) if sm["n"] else "-")
        self.kpi_labels["mean"].config(text=f"{sm['score_mean']:.0f}" if sm["n"] else "-")
        self.kpi_labels["max"].config(text=f"{sm['score_max']:.0f}" if sm["n"] else "-")
        self.kpi_labels["micro"].config(text=str(sm["microsleeps"]) if sm["n"] else "-")
        self._trips = self.db.trips_of(driver_id)
        for row in reversed(self._trips):                      # le plus recent en haut
            v = trip_verdict(row)
            self.trips_tv.insert("", "end", iid=str(row["id"]), tags=(v,), values=(
                fmt_date(row["started"]), fmt_duration(row["duration_s"]), f"{row['score_mean']:.0f}",
                f"{row['score_max']:.0f}", f"{row['pct_normal']:.0f} %", row["microsleeps"],
                row["yawns"], v))
        self.draw_chart()

    def draw_chart(self):
        c = self.chart
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50:
            return
        l, r, t, b = 46, 14, 26, 30
        c.create_text(l, 12, text="Score de fatigue par trajet (barre = moyen, point = maximum)",
                      anchor="w", fill=NAVY, font=("Segoe UI", 10, "bold"))
        trips = getattr(self, "_trips", [])[-20:]
        pw, ph = w - l - r, h - t - b

        def Y(v):
            return t + ph * (1 - v / 100.0)
        for val, col, lab in [(cfg.SCORE_MEDIUM, YELLOW, "modéré"), (cfg.SCORE_HIGH, RED, "élevé")]:
            c.create_line(l, Y(val), w - r, Y(val), fill=col, dash=(4, 3))
            c.create_text(w - r - 2, Y(val) - 7, text=lab, anchor="e", fill=col, font=("Segoe UI", 8))
        for val in (0, 50, 100):
            c.create_text(l - 6, Y(val), text=str(val), anchor="e", fill=GREY, font=("Segoe UI", 8))
        c.create_line(l, t, l, t + ph, fill="#BBBBBB")
        c.create_line(l, t + ph, w - r, t + ph, fill="#BBBBBB")
        if not trips:
            c.create_text(l + pw / 2, t + ph / 2, text="Aucun trajet pour l'instant", fill=GREY,
                          font=("Segoe UI", 11))
            return
        slot = pw / max(len(trips), 1)
        bw = min(46, slot * 0.6)
        for i, tr in enumerate(trips):
            x = l + slot * (i + 0.5)
            col = VERDICT_COLOR[trip_verdict(tr)]
            c.create_rectangle(x - bw / 2, Y(tr["score_mean"]), x + bw / 2, Y(0), fill=col, outline="")
            c.create_oval(x - 4, Y(tr["score_max"]) - 4, x + 4, Y(tr["score_max"]) + 4, fill=NAVY, outline="")
            c.create_text(x, t + ph + 12, text=f"{i + 1 + max(len(self._trips) - 20, 0)}", fill=GREY,
                          font=("Segoe UI", 8))

    # ------------------------------------------------------------- trajet
    def build_command(self, name):
        return [sys.executable, os.path.join(BASE, "main.py"), "--driver", name, "--no-open"]

    def start_trip(self):
        if self.proc is not None:
            messagebox.showinfo("Trajet en cours", "Un trajet est déjà en cours.\n"
                                "Terminez-le avec la touche q dans la fenêtre vidéo.")
            return
        name = clean_name(self.name_var.get())
        if not name:
            messagebox.showwarning("Nom manquant", "Tapez le nom du conducteur avant de démarrer.")
            self.entry.focus_set()
            return
        driver_id = self.db.get_or_create_driver(name)
        self.name_var.set(name)
        self.running_driver = driver_id
        self.before_trip_id = self.db.last_trip_id(driver_id)
        self.selected_driver = driver_id
        self.refresh_drivers(select_id=driver_id)
        try:
            self.proc = subprocess.Popen(self.build_command(name), cwd=BASE)
        except OSError as exc:
            self.proc = None
            messagebox.showerror("Erreur", f"Impossible de lancer la détection :\n{exc}")
            return
        self.start_btn.config(state="disabled", text="Trajet en cours...", bg="#E6C9A8")
        self.entry.config(state="disabled")
        self.status.config(text=f"Trajet de {name} en cours.\n1) Calibration de 4 s : regardez devant.\n"
                                "2) Pour terminer : touche q dans la fenêtre vidéo.", fg=GREEN)
        self.after(500, self.poll_trip)

    def poll_trip(self):
        if self.proc is None:
            return
        code = self.proc.poll()
        if code is None:
            self.after(500, self.poll_trip)
            return
        self.proc = None
        self.start_btn.config(state="normal", text="▶  Démarrer le trajet", bg=ORANGE)
        self.entry.config(state="normal")
        self.on_trip_finished(code)

    def on_trip_finished(self, code):
        driver_id = self.running_driver
        new_id = self.db.last_trip_id(driver_id)
        self.refresh_drivers(select_id=driver_id)
        if new_id > self.before_trip_id:
            self.status.config(text="Trajet terminé et enregistré.", fg=GREEN)
            if self.trips_tv.exists(str(new_id)):
                self.trips_tv.selection_set(str(new_id))
            self.show_summary(new_id)
        elif code not in (0, None):
            self.status.config(text="La détection n'a pas pu démarrer.", fg=RED)
            messagebox.showerror("Détection arrêtée",
                                 "La détection s'est arrêtée sans enregistrer de trajet.\n\n"
                                 "Vérifiez que la webcam n'est pas utilisée par Teams, Zoom ou Chrome "
                                 "(sinon essayez CAMERA_INDEX = 1 dans config.py), puis réessayez.")
        else:
            self.status.config(text="Trajet trop court : non enregistré.", fg=GREY)
            messagebox.showinfo("Trajet non enregistré",
                                f"Le trajet a duré moins de {cfg.MIN_TRIP_SECONDS} s : il n'est pas enregistré.")

    # ------------------------------------------------------------- resume
    def show_summary(self, trip_id):
        tr = self.db.get_trip(trip_id)
        if tr is None:
            return
        name = self.db.driver_name(tr["driver_id"])
        sm = self.db.summary(tr["driver_id"])
        v = trip_verdict(tr)
        win = tk.Toplevel(self)
        win.title(f"Résumé du trajet - {name}")
        win.configure(bg=BG)
        win.geometry("640x560")
        win.transient(self)
        head = tk.Frame(win, bg=VERDICT_COLOR[v])
        head.pack(fill="x")
        tk.Label(head, text=v.upper(), bg=VERDICT_COLOR[v], fg=WHITE,
                 font=("Segoe UI", 20, "bold")).pack(pady=(14, 2))
        tk.Label(head, text=f"{name} · {fmt_date(tr['started'])} · {fmt_duration(tr['duration_s'])}",
                 bg=VERDICT_COLOR[v], fg=WHITE, font=("Segoe UI", 11)).pack(pady=(0, 14))

        grid = tk.Frame(win, bg=BG)
        grid.pack(fill="x", padx=20, pady=14)
        kpis = [(f"{tr['score_max']:.0f}", "Score max"), (f"{tr['score_mean']:.0f}", "Score moyen"),
                (f"{tr['pct_normal']:.0f} %", "Temps Normal"), (str(tr["microsleeps"]), "Micro-sommeils"),
                (str(tr["yawns"]), "Bâillements"), (f"{tr['closed_max_s']:.1f} s", "Plus longue fermeture")]
        for i, (val, lab) in enumerate(kpis):
            card = tk.Frame(grid, bg=WHITE)
            card.grid(row=i // 3, column=i % 3, padx=6, pady=6, sticky="nsew")
            grid.columnconfigure(i % 3, weight=1)
            tk.Frame(card, bg=ORANGE, height=4).pack(fill="x")
            tk.Label(card, text=val, bg=WHITE, fg=NAVY, font=("Segoe UI", 20, "bold")).pack(pady=(8, 0))
            tk.Label(card, text=lab, bg=WHITE, fg=GREY, font=("Segoe UI", 9)).pack(pady=(0, 8))

        lines = [
            f"Répartition : Normal {tr['pct_normal']:.0f} % · Attention {tr['pct_attention']:.0f} % · "
            f"Fatigue {tr['pct_fatigue']:.0f} % · Somnolence {tr['pct_somnolence']:.0f} %",
            f"Clignements : {tr['blinks']} normaux, {tr['slow_blinks']} lents",
            f"Visage détecté : {tr['face_pct']:.0f} % du temps",
        ]
        if sm["n"] > 1:
            lines.append(f"Moyenne de {name} sur {sm['n']} trajets : score moyen {sm['score_mean']:.0f}, "
                         f"maximum {sm['score_max']:.0f}")
        else:
            lines.append(f"Premier trajet de {name} : l'historique se construira avec les prochains.")
        tk.Label(win, text="\n".join(lines), bg=BG, fg=NAVY, justify="left", wraplength=590,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=22)

        btns = tk.Frame(win, bg=BG)
        btns.pack(side="bottom", fill="x", padx=20, pady=16)
        if tr["report_path"]:
            tk.Button(btns, text="Ouvrir le rapport détaillé", bg=NAVY, fg=WHITE, relief="flat",
                      font=("Segoe UI", 11), cursor="hand2",
                      command=lambda: open_file(tr["report_path"])).pack(side="left", ipady=6, ipadx=10)
        tk.Button(btns, text="Fermer", bg="#E6E2DA", fg=NAVY, relief="flat", font=("Segoe UI", 11),
                  cursor="hand2", command=win.destroy).pack(side="right", ipady=6, ipadx=14)
        tk.Label(win, text="Aide complémentaire à la vigilance, pas un dispositif médical.", bg=BG, fg=GREY,
                 font=("Segoe UI", 8)).pack(side="bottom", pady=(0, 2))

    # ------------------------------------------------- actions sur la selection
    def _selected_trip_id(self):
        sel = self.trips_tv.selection()
        if not sel:
            messagebox.showinfo("Aucun trajet", "Sélectionnez d'abord un trajet dans la liste.")
            return None
        return int(sel[0])

    def show_selected_summary(self):
        tid = self._selected_trip_id()
        if tid:
            self.show_summary(tid)

    def open_selected_report(self):
        tid = self._selected_trip_id()
        if not tid:
            return
        tr = self.db.get_trip(tid)
        if tr and tr["report_path"]:
            open_file(tr["report_path"])

    def delete_selected_trip(self):
        tid = self._selected_trip_id()
        if tid and messagebox.askyesno("Supprimer le trajet", "Supprimer ce trajet de l'historique ?\n"
                                       "(le fichier du rapport reste dans le dossier logs)"):
            self.db.delete_trip(tid)
            self.refresh_drivers()
            self.show_driver(self.selected_driver)

    def delete_driver(self):
        if self.selected_driver is None:
            messagebox.showinfo("Aucun conducteur", "Sélectionnez un conducteur dans la liste.")
            return
        if self.proc is not None and self.running_driver == self.selected_driver:
            messagebox.showwarning("Trajet en cours", "Terminez d'abord le trajet de ce conducteur.")
            return
        name = self.db.driver_name(self.selected_driver)
        if messagebox.askyesno("Supprimer le conducteur",
                               f"Supprimer {name} et tous ses trajets de la base ?\nCette action est définitive."):
            self.db.delete_driver(self.selected_driver)
            self.selected_driver = None
            self.name_var.set("")
            self.refresh_drivers()

    def export_csv(self):
        if self.selected_driver is None or not getattr(self, "_trips", None):
            messagebox.showinfo("Rien à exporter", "Sélectionnez un conducteur qui a des trajets.")
            return
        name = self.db.driver_name(self.selected_driver)
        safe = "".join(ch if ch.isalnum() else "_" for ch in name)
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=f"trajets_{safe}.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["conducteur", "date", "duree_s", "score_moyen", "score_max", "pct_normal",
                        "pct_attention", "pct_fatigue", "pct_somnolence", "clignements", "clignements_lents",
                        "baillements", "micro_sommeils", "fermeture_max_s", "resultat"])
            for t in self._trips:
                w.writerow([name, t["started"], round(t["duration_s"]), round(t["score_mean"], 1),
                            round(t["score_max"], 1), round(t["pct_normal"], 1), round(t["pct_attention"], 1),
                            round(t["pct_fatigue"], 1), round(t["pct_somnolence"], 1), t["blinks"],
                            t["slow_blinks"], t["yawns"], t["microsleeps"], round(t["closed_max_s"], 1),
                            trip_verdict(t)])
        messagebox.showinfo("Export terminé", f"Fichier enregistré :\n{path}")

    def on_close(self):
        if self.proc is not None:
            messagebox.showinfo("Trajet en cours", "Terminez d'abord le trajet (touche q dans la fenêtre vidéo).")
            return
        self.db.close()
        self.destroy()


def main():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # texte net sur les ecrans haute densite
        except Exception:
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
