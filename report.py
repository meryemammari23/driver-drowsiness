"""
report.py - Rapport de session : enregistre la session puis genere
  - logs/session_XXXX.csv  : toutes les mesures (~10 par seconde)
  - logs/report_XXXX.html  : page autonome (graphiques SVG + statistiques + evenements)
Aucune bibliotheque supplementaire : le HTML s'ouvre dans n'importe quel navigateur.
"""
import csv
import html
import os
from datetime import datetime, timedelta
import numpy as np
import config as cfg
from classifier import State, LABELS

STATE_COLORS = {0: "#1F7A4A", 1: "#E8A400", 2: "#E8731A", 3: "#C62828"}
# Couleurs de l'application web (voir web/style.css). Le serveur remet ce style sur les anciens rapports,
# et ajoute data-theme="dark" quand la page est en mode nuit.
REPORT_STYLE = """<style>
:root{color-scheme:light;--ink:#17202B;--soft:#526071;--line:#DDE3EA;--page:#fff;--brand:#0B6A72;--head:#084C53;--pale:#CDE6E8;--wash:#F3F6F9}
:root[data-theme=dark]{color-scheme:dark;--ink:#E4ECF0;--soft:#A3B4BE;--line:#2A3A43;--page:#0E181D;--brand:#4DBAC0;--wash:#17252C}
*{box-sizing:border-box}
body{font:16px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,Arial,sans-serif;background:var(--page);color:var(--ink);margin:0;padding:0 max(5vw,16px) 32px;overflow-x:clip}
main{max-width:1120px;margin:auto}
h1,.sub{background:var(--head);color:#fff;box-shadow:0 0 0 100vmax var(--head);clip-path:inset(0 -100vmax)}
h1{font-size:clamp(26px,3vw,38px);line-height:1.15;letter-spacing:-.01em;margin:0;padding:28px 0 7px;margin-bottom:-1px}
.sub{color:var(--pale);font-size:17px;padding-bottom:24px}.sub b{color:#fff}
h2{font-size:21px;margin:34px 0 10px}
.kpi{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px 24px;padding:22px 0;border-bottom:1px solid var(--line)}
.k b{display:block;font-size:34px;line-height:1.15;font-variant-numeric:tabular-nums}.k span{color:var(--soft)}
.chart{display:block;width:100%;margin:0 0 18px}
.ct{font-size:13px;font-weight:600;fill:var(--ink)}.ax{font-size:11px;fill:var(--soft)}
.chart polyline{stroke:var(--brand)}
.chart rect[fill="#fff"]{fill:var(--page);stroke:var(--line)}
.chart rect[fill="#E8A400"]{fill:#F2B705}
table{border-collapse:collapse;width:100%}
th{color:var(--soft);font-size:14px;text-align:left;padding:8px;border-bottom:2px solid var(--brand)}
td{padding:9px 8px;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
tr:nth-child(odd) td{background:var(--wash)}
.disc{margin-top:28px;font-size:14px;color:var(--soft)}
@media print{body{padding:0}h1,.sub,.chart,tr td{print-color-adjust:exact;-webkit-print-color-adjust:exact}.chart,tr{break-inside:avoid}}
</style>"""
SAMPLE_EVERY = 0.1          # secondes entre deux echantillons enregistres


class SessionRecorder:
    def __init__(self):
        self.samples = []       # dict par echantillon
        self.events = []        # (t, etat, raisons)
        self._last_t = -1.0
        self._counters = {}     # compteurs cumules (survivent a la touche r)
        self._last_counts = {}
        self.max_closed = 0.0
        self.faces = 0
        self.frames = 0
        self.fps_sum = 0.0

    def _accumulate(self, name, value):
        last = self._last_counts.get(name, 0)
        inc = value - last if value >= last else value        # value < last : remise a zero (touche r)
        self._counters[name] = self._counters.get(name, 0) + inc
        self._last_counts[name] = value

    def add(self, t, f, state, score, fps):
        self.frames += 1
        self.fps_sum += fps
        self.faces += 1 if f.face_found else 0
        self.max_closed = max(self.max_closed, f.closed_duration)
        for name, v in (("blinks", f.blink_count), ("slow", f.long_blink_total),
                        ("yawns", f.yawn_count), ("micro", f.microsleep_count)):
            self._accumulate(name, v)
        if t - self._last_t < SAMPLE_EVERY:
            return
        self._last_t = t
        self.samples.append({
            "t": round(t, 2), "face": int(f.face_found), "etat": int(state),
            "ear": round(f.ear, 4), "mar": round(f.mar, 4), "perclos": round(f.perclos, 3),
            "score": round(score, 1), "yaw": round(f.yaw, 1), "pitch": round(f.pitch, 1),
            "roll": round(f.roll, 1),
            "gaze_x": "" if f.gaze_x is None else round(f.gaze_x, 3),
            "gaze_y": "" if f.gaze_y is None else round(f.gaze_y, 3),
            "eye_closed": int(f.eye_closed),
            "cnn_p_closed": "" if f.cnn_p_closed is None else round(f.cnn_p_closed, 3),
        })

    def event(self, t, state, reasons):
        self.events.append((t, LABELS[State(state)], " | ".join(reasons)))

    # ------------------------------------------------------------------
    def stats(self):
        S = self.samples
        n = len(S)
        dur = S[-1]["t"] if n else 0.0
        st = {"duree": dur, "fps": self.fps_sum / max(self.frames, 1),
              "visage": 100.0 * self.faces / max(self.frames, 1)}
        for k in range(4):
            st[f"pct_{k}"] = 100.0 * sum(1 for s in S if s["etat"] == k) / max(n, 1)
        st["score_max"] = max((s["score"] for s in S), default=0.0)
        st["score_moy"] = float(np.mean([s["score"] for s in S])) if n else 0.0
        st["ear_moy"] = float(np.mean([s["ear"] for s in S if s["face"]])) if self.faces else 0.0
        st["closed_max"] = self.max_closed
        for k in ("blinks", "slow", "yawns", "micro"):
            st[k] = int(self._counters.get(k, 0))
        cnn = [(s["cnn_p_closed"] > cfg.EYE_CNN_CLOSED_P) == bool(s["eye_closed"])
               for s in S if s["cnn_p_closed"] != "" and s["face"]]
        st["cnn_accord"] = 100.0 * sum(cnn) / len(cnn) if cnn else None
        return st

    # ------------------------------------------------------------------
    def save(self, meta=None):
        os.makedirs(cfg.LOG_DIR, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_path = os.path.join(cfg.LOG_DIR, f"session_{stamp}.csv")
        html_path = os.path.join(cfg.LOG_DIR, f"report_{stamp}.html")
        if self.samples:
            with open(csv_path, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(self.samples[0].keys()))
                w.writeheader()
                w.writerows(self.samples)
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(self._html(meta or {}))
        return html_path, csv_path

    # ------------------------------------------------------------------
    def _svg_line(self, key, title, ymin, ymax, color, hlines=(), w=1000, h=170, unit=""):
        S = self.samples
        pad_l, pad_r, pad_t, pad_b = 46, 10, 22, 22
        iw, ih = w - pad_l - pad_r, h - pad_t - pad_b
        parts = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="{html.escape(title)}">',
                 f'<rect x="{pad_l}" y="{pad_t}" width="{iw}" height="{ih}" fill="#fff" stroke="#ccc"/>',
                 f'<text x="{pad_l}" y="14" class="ct">{html.escape(title)}</text>']
        tmax = S[-1]["t"] if S else 1.0

        def X(t):
            return pad_l + t / max(tmax, 1e-6) * iw

        def Y(v):
            v = min(max(v, ymin), ymax)
            return pad_t + (1 - (v - ymin) / (ymax - ymin)) * ih

        for v in (ymin, (ymin + ymax) / 2, ymax):
            parts.append(f'<text x="{pad_l - 6}" y="{Y(v) + 4:.0f}" text-anchor="end" class="ax">{v:g}{unit}</text>')
        for v, c, lab in hlines:
            parts.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{c}" stroke-dasharray="6 4"/>')
            parts.append(f'<text x="{w - pad_r - 4}" y="{Y(v) - 3:.0f}" text-anchor="end" class="ax" fill="{c}">{html.escape(lab)}</text>')
        step = max(1, len(S) // 700)
        pts = " ".join(f"{X(s['t']):.1f},{Y(s[key]):.1f}" for s in S[::step] if s["face"] and s[key] != "")
        if pts:
            parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6"/>')
        parts.append(f'<text x="{pad_l}" y="{h - 6}" class="ax">0 s</text>'
                     f'<text x="{w - pad_r}" y="{h - 6}" text-anchor="end" class="ax">{tmax:.0f} s</text></svg>')
        return "".join(parts)

    def _svg_states(self, w=1000, h=60):
        S = self.samples
        tmax = S[-1]["t"] if S else 1.0
        pad_l, pad_r = 46, 10
        iw = w - pad_l - pad_r
        parts = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="Chronologie des états">',
                 f'<text x="{pad_l}" y="14" class="ct">États du conducteur dans le temps</text>']
        i = 0
        while i < len(S):
            j = i
            while j + 1 < len(S) and S[j + 1]["etat"] == S[i]["etat"]:
                j += 1
            x0 = pad_l + S[i]["t"] / max(tmax, 1e-6) * iw
            x1 = pad_l + S[min(j + 1, len(S) - 1)]["t"] / max(tmax, 1e-6) * iw
            parts.append(f'<rect x="{x0:.1f}" y="22" width="{max(x1 - x0, 1):.1f}" height="26" fill="{STATE_COLORS[S[i]["etat"]]}"/>')
            i = j + 1
        parts.append("</svg>")
        return "".join(parts)

    def _html(self, meta):
        st = self.stats()
        e = html.escape
        debut = datetime.now() - timedelta(seconds=st["duree"])
        m, sec = divmod(round(st["duree"]), 60)
        duree = f"{m} min {sec:02d} s" if m else f"{sec} s"
        ev_rows = "".join(f"<tr><td>{t:.1f} s</td><td>{e(lbl)}</td><td>{e(r)}</td></tr>"
                          for t, lbl, r in self.events) or '<tr><td colspan="3">Aucun changement d\'état.</td></tr>'
        cnn_row = ("<tr><td>Accord CNN / EAR (œil fermé)</td><td>%.1f %%</td></tr>" % st["cnn_accord"]
                   if st["cnn_accord"] is not None else
                   "<tr><td>CNN œil ouvert/fermé</td><td>non utilisé</td></tr>")
        meta_rows = "".join(f"<tr><td>{e(str(k))}</td><td>{e(str(v))}</td></tr>" for k, v in meta.items() if not str(k).startswith("_"))
        charts = ""
        if self.samples:
            charts = (
                self._svg_states() +
                self._svg_line("score", "Score de fatigue (0 à 100)", 0, 100, "#C62828",
                               [(cfg.SCORE_MEDIUM, "#E8A400", "modéré"), (cfg.SCORE_HIGH, "#C62828", "élevé")]) +
                self._svg_line("ear", "EAR (ouverture des yeux)", 0, 0.45, "#1F7A4A",
                               [(meta.get("_ear_thr", cfg.EAR_DEFAULT), "#C62828", "seuil")]) +
                self._svg_line("mar", "MAR (ouverture de la bouche)", 0, 1.0, "#E8731A",
                               [(cfg.MAR_THRESH, "#C62828", "seuil bâillement")]) +
                self._svg_line("yaw", "Tête : yaw (rotation horizontale)", -60, 60, "#14213D", unit="°") +
                self._svg_line("pitch", "Tête : pitch (inclinaison verticale)", -60, 60, "#4A5568", unit="°"))
        return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Rapport de session</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
{REPORT_STYLE}</head><body><main>
<h1>Rapport de session : détection de fatigue et de somnolence</h1>
<div class="sub">{('Conducteur : <b>' + e(str(meta['Conducteur'])) + '</b> · ') if meta.get('Conducteur') else ''}{debut:%d/%m/%Y à %H:%M} · durée {duree} · {st['fps']:.0f} images/s en moyenne</div>
<div class="kpi">
<div class="k"><b>{st['score_max']:.0f}</b><span>score de fatigue maximum</span></div>
<div class="k"><b>{st['score_moy']:.0f}</b><span>score moyen</span></div>
<div class="k"><b>{st['pct_0']:.0f} %</b><span>du temps en état Normal</span></div>
<div class="k"><b>{st['micro']}</b><span>micro-sommeil(s)</span></div>
<div class="k"><b>{st['yawns']}</b><span>bâillement(s)</span></div>
</div>
<h2>Courbes de la session</h2>
{charts}
<h2>Statistiques</h2>
<table>
<tr><th>Indicateur</th><th>Valeur</th></tr>
<tr><td>Temps en état Normal / Attention / Fatigue / Somnolence</td><td>{st['pct_0']:.1f} % / {st['pct_1']:.1f} % / {st['pct_2']:.1f} % / {st['pct_3']:.1f} %</td></tr>
<tr><td>Visage détecté</td><td>{st['visage']:.1f} % du temps</td></tr>
<tr><td>Clignements normaux / lents</td><td>{st['blinks']} / {st['slow']}</td></tr>
<tr><td>Plus longue fermeture des yeux</td><td>{st['closed_max']:.1f} s</td></tr>
<tr><td>EAR moyen</td><td>{st['ear_moy']:.3f}</td></tr>
{cnn_row}
{meta_rows}
</table>
<h2>Événements (changements d'état)</h2>
<table><tr><th>Temps</th><th>État</th><th>Raisons</th></tr>{ev_rows}</table>
<p class="disc">Aide complémentaire à la vigilance : ce système n'est pas un dispositif médical et ne garantit pas la sécurité routière.
Les résultats dépendent de la lumière, de la caméra et de la personne.</p>
</main></body></html>"""
