# Détection de fatigue et de somnolence du conducteur (v6)

Projet individuel – module Vision Artificielle (EHEI Oujda).
Prototype temps réel : webcam → MediaPipe Face Mesh → mesures (EAR, MAR, pose 3D, iris) → analyse temporelle → 4 états → alertes (son, écran, téléphone ntfy, Arduino en option).

> Aide complémentaire à la vigilance. **Ce n'est pas un dispositif médical** et il ne garantit pas la sécurité routière.

## Application web : http://localhost:8000
```powershell
.\venv\Scripts\Activate.ps1
python web_app.py
```
Ou double-clic sur **`lancer_web.bat`**. Le navigateur s'ouvre sur `http://localhost:8000`.

1. Tapez (ou choisissez) le nom du conducteur, puis **Démarrer le trajet** : la webcam démarre et la vidéo s'affiche dans la page (calibration de 4 s : regardez devant).
2. Pendant le trajet : état, score, compteurs en direct ; boutons **Terminer le trajet**, Recalibrer, Remise à zéro, Mode nuit.
3. À la fin : **résumé du trajet** (verdict, score, micro-sommeils, répartition des états) ; le trajet est ajouté à la fiche du conducteur : historique, moyennes, graphique par trajet, rapport détaillé, export CSV.

Les données sont dans `data/conducteurs.db` (SQLite). Un trajet de moins de 5 s n'est pas enregistré (`MIN_TRIP_SECONDS`).
`Ctrl+C` dans le terminal arrête le serveur (un trajet en cours est d'abord enregistré). Si le port 8000 est pris, le suivant est utilisé (adresse affichée dans le terminal).

**Sécurité** : le serveur n'écoute que sur cet ordinateur (127.0.0.1), vérifie l'en-tête Host, exige un en-tête spécial pour les actions et n'affiche les noms qu'en texte (pas de HTML). Aucune bibliothèque en plus : tout repose sur Python.

| Fichier | Rôle |
|---|---|
| `web_app.py` | serveur local, API JSON, flux vidéo MJPEG |
| `web/` | page (HTML, CSS, JavaScript) |
| `drivers_db.py` | base SQLite : conducteurs, trajets, statistiques, verdict |
| `main.py` | détection (`run_session`) ; en console : `python main.py --driver "Nom"` |
| `app.py` | ancienne interface Tkinter (facultative) |

## Nouveautés de la v6
Nouvelle interface web, claire, pensée pour des chauffeurs professionnels. La détection et la base sont celles de la v5 ; changent `web/`, `web_app.py` (exports, affichage du rapport) et `report.py` (style du rapport).
- **Conduire** : nom du conducteur (ou un clic sur un conducteur récent), puis **Démarrer le trajet**.
- **Trajet en direct** : grand bandeau dont la couleur donne l'état, conseil associé, jauge du score, courbe des 2 dernières minutes. Les valeurs EAR, MAR, PERCLOS et tête sont sous « Mesures techniques ».
- **Conducteurs** : recherche, fiche, graphique et liste des trajets.

- **Mode nuit** : pendant un trajet, le bouton « Mode nuit » (auto → activé → désactivé) améliore l'image de la caméra et passe aussi la page en sombre quand il est activé. Hors trajet, le bouton en haut à droite change la page. Le choix est gardé.
- **Export CSV** : un fichier par trajet, `trajet_<nom>_<jour>.csv` (l'heure s'ajoute s'il y a plusieurs trajets le même jour), ou tous les trajets d'un conducteur. Virgule décimale, pour Excel en français.
- **Rapport détaillé** : couleurs de l'application, y compris pour les anciens rapports ; sombre si la page est en mode nuit.

## Nouveautés de la v3
| Fonction | Fichier | Idée |
|---|---|---|
| Score de fatigue 0–100 | `score.py` | somme pondérée (yeux fermés 40, PERCLOS 30, clignements lents 12, bâillements 8, distraction 6, regard fixe 4) ; monte vite, redescend lentement ; plancher 60 en état Fatigue et 85 en Somnolence |
| Courbes en direct | `plots.py` | EAR (+ seuil), MAR (+ seuil), score, sur 15 s, dessinées avec OpenCV |
| Rapport de session | `report.py` | à la fermeture : `logs/report_*.html` (courbes, statistiques, événements) + `logs/session_*.csv` |
| Pose de tête 3D | `head_pose.py` | `cv2.solvePnP` avec 6 points du visage → yaw / pitch / roll en degrés (tolérances 22° / 18° autour de la calibration) |
| Mode nuit | `night.py` | CLAHE (+ gamma si très sombre), automatique avec hystérésis, touche `n` |
| Suivi de l'iris | `gaze.py` | position de l'iris dans l'œil (landmarks 468–477) → regard hors route ≥ 2 s, regard fixe |
| CNN œil ouvert/fermé | `eye_cnn.py`, `train_eye_cnn.ipynb` | entraîné sur Colab (MRL Eye), exporté en ONNX ; **informatif** : accord avec l'EAR dans le rapport |

## Installation (Windows, PowerShell)
```powershell
cd C:\Users\EMI\driver-drowsiness
python -m venv venv                  # seulement si le dossier venv n'existe pas
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Si PowerShell bloque l'activation : `Set-ExecutionPolicy -Scope Process Bypass`.

## Lancer
```powershell
.\venv\Scripts\Activate.ps1
python main.py                     # webcam
python main.py --test-ntfy         # notification de test sur le téléphone
python main.py --video test.mp4    # analyser une vidéo
python main.py --no-calib          # sans calibration
```
Ou double-cliquer sur **`lancer.bat`**.

Touches : `q` quitter (génère le rapport) · `c` recalibrer · `r` remettre les compteurs à zéro · `n` mode nuit (auto → on → off).

## Réglages
Vos réglages personnels sont dans **`config_local.py`** (topic ntfy, caméra…). Les seuils généraux sont dans `config.py`.

## Entraîner le CNN (facultatif)
1. Ouvrir `train_eye_cnn.ipynb` dans Google Colab, choisir un GPU (T4), *Tout exécuter* (≈ 10–15 min).
2. Télécharger `eye_cnn.onnx` et le placer dans `models/`.
3. `pip install onnxruntime` puis relancer `python main.py` : la ligne « CNN ferme : xx % » apparaît.

## Architecture
`video.py` → `face_landmarks.py` → `metrics.py` (EAR, MAR, `head_pose.py`, `gaze.py`) → `analyzer.py` (durées, PERCLOS) → `classifier.py` (4 états + hystérésis) → `score.py` → `alerts.py` / `notifier.py` / `arduino_link.py` / `ui.py` / `plots.py` / `report.py`. `main.py` assemble le tout.

## Limites connues
Lunettes et reflets, faible lumière, angle de caméra, yeux étroits, regard vide yeux ouverts. Le CNN est entraîné sur des images infrarouges : l'écart avec une webcam couleur est possible. L'Arduino n'a pas été testé sur matériel.
