"""
config.py - Tous les parametres du projet au meme endroit.
Pour regler le systeme, on modifie UNIQUEMENT ce fichier.
"""

# ---------------------------------------------------------------- Camera
CAMERA_INDEX = 0          # 0 = webcam par defaut (essayer 1 si ecran noir)
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
MIRROR = True             # effet miroir (plus naturel pour la demo)

# ------------------------------------------- Indices MediaPipe Face Mesh
# Ordre des 6 points d'un oeil : p1 (coin ext.), p2, p3 (haut), p4 (coin int.), p5, p6 (bas)
LEFT_EYE = [362, 385, 387, 263, 373, 380]
RIGHT_EYE = [33, 160, 158, 133, 153, 144]
MOUTH_TOP, MOUTH_BOTTOM = 13, 14        # levres interieures (haut / bas)
MOUTH_LEFT, MOUTH_RIGHT = 78, 308       # coins de la bouche
NOSE_TIP = 1
FACE_LEFT, FACE_RIGHT = 234, 454        # bords du visage (joues)
FOREHEAD, CHIN = 10, 152

# ------------------------------------------------------------ Calibration
WARMUP_FACE_FRAMES = 15   # visage detecte sur 15 images d'affilee avant de calibrer
WARMUP_MAX_SECONDS = 15.0
CALIBRATION_SECONDS = 4.0
CALIBRATION_MIN_SAMPLES = 20
EAR_RATIO = 0.75          # seuil EAR = 75 % de l'EAR "yeux ouverts" de la personne
EAR_DEFAULT = 0.21        # si la calibration echoue
EAR_MIN, EAR_MAX = 0.12, 0.26   # bornes de securite du seuil calibre

# --------------------------------------------------------------- Yeux (s)
BLINK_MAX = 0.40            # fermeture < 0.4 s  -> clignement normal
LONG_BLINK_MAX = 1.00       # 0.4 s a 1.0 s      -> clignement lent (signe de fatigue)
SOMNOLENCE_CLOSURE = 1.00   # >= 1.0 s           -> micro-sommeil
PERCLOS_WINDOW = 30.0       # fenetre glissante du PERCLOS
PERCLOS_MIN_COVERAGE = 10.0 # il faut au moins 10 s de donnees pour juger
PERCLOS_FATIGUE = 0.15      # 15 % du temps yeux fermes -> fatigue
PERCLOS_SOMNOLENCE = 0.30   # 30 % -> somnolence
LONG_BLINK_WINDOW = 30.0
LONG_BLINK_FATIGUE = 3      # 3 clignements lents en 30 s -> fatigue

# ------------------------------------------------------------ Bouche (s)
MAR_THRESH = 0.60           # MAR au-dessus = bouche grande ouverte
YAWN_MIN_DURATION = 1.5     # ouverte >= 1.5 s -> baillement (parler = trop court)
YAWN_WINDOW = 120.0
YAWN_FATIGUE_COUNT = 2      # 2 baillements en 2 minutes -> fatigue

# ------------------------------------------------------ Attention / tete
USE_SOLVEPNP = True         # True : pose 3D (solvePnP, en degres) ; False : ratios 2D simples
YAW_TOL_DEG = 22.0          # tete tournee a gauche/droite de plus de 22 deg (par rapport a la calibration)
PITCH_TOL_DEG = 18.0        # tete baissee / levee de plus de 18 deg
YAW_TOL = 0.15              # (mode 2D) ecart tolere des ratios
PITCH_TOL = 0.12
POSE_SMOOTH = 0.35          # lissage des angles (0 = tres lisse, 1 = brut)
DISTRACTION_MIN = 2.0       # tete hors zone >= 2 s -> perte d'attention
FACE_LOST_MIN = 2.0         # visage non detecte >= 2 s -> perte d'attention

# --------------------------------------------------- Regard (iris, MediaPipe)
IRIS_ENABLED = True
GAZE_TOL_X = 0.14           # ecart horizontal tolere du regard (ratio 0..1 dans l'oeil)
GAZE_TOL_Y = 0.30           # ecart vertical tolere (moins fiable : paupieres)
GAZE_OFF_MIN = 2.0          # regard hors route >= 2 s -> perte d'attention
STARE_SECONDS = 6.0         # regard fixe : iris quasi immobile pendant 6 s, sans clignement
STARE_STD = 0.015           # ecart-type max des positions de l'iris (regard "vide")
GAZE_AFFECTS_STATE = True   # regard hors route >= 2 s -> "Attention requise"
STARE_AFFECTS_STATE = False # regard fixe : indicateur + score seulement (regarder la route fixement est normal)

# --------------------------------------------------------------- Mode nuit
NIGHT_MODE = "auto"         # "auto" | "on" | "off"  (touche n en direct)
NIGHT_ON_LUMA = 70          # luminosite moyenne (0-255) sous laquelle le mode nuit s'active
NIGHT_OFF_LUMA = 95         # ... et au-dessus de laquelle il se desactive
CLAHE_CLIP = 3.0

# ----------------------------------------------- CNN oeil ouvert / ferme (option)
EYE_CNN_PATH = "models/eye_cnn.onnx"  # produit par train_eye_cnn.ipynb (Colab)
EYE_CNN_SIZE = 64
EYE_CNN_CLOSED_P = 0.5      # probabilite "ferme" au-dessus de laquelle le CNN dit "ferme"

# ------------------------------------------------------- Score de fatigue
SCORE_FALL_PER_S = 6.0      # le score redescend lentement (points / seconde)
SCORE_RISE_RATE = 3.0       # et monte vite
SCORE_MEDIUM, SCORE_HIGH = 30, 60
SCORE_FLOOR = {2: 60, 3: 85}   # le score ne descend pas sous ces valeurs en etat FATIGUE (2) / SOMNOLENCE (3)

# ----------------------------------------------------------- Courbes direct
PLOT_SECONDS = 15.0         # fenetre de temps affichee
PLOT_HEIGHT = 170           # hauteur du panneau de courbes (px)

# --------------------------------------------------------- Classification
DOWNGRADE_DELAY = 1.5       # delai avant de redescendre d'un etat (evite le clignotement)

# ----------------------------------------------------------------- Alertes
SOUND_ENABLED = True
FATIGUE_BEEP_EVERY = 4.0    # secondes entre deux bips en etat FATIGUE
SOMNOLENCE_BEEP_EVERY = 0.9 # alarme rapide en etat SOMNOLENCE

# ----------------------------------------------- Notifications telephone (ntfy)
NTFY_ENABLED = False                  # passer a True apres avoir regle le topic
NTFY_SERVER = "https://ntfy.sh"
NTFY_TOPIC = "CHANGE_ME"              # nom SECRET et difficile a deviner (voir explications)
NTFY_MIN_INTERVAL = 60.0              # secondes minimum entre deux notifications du meme niveau

# ------------------------------------------------------- Arduino (USB / serie)
ARDUINO_ENABLED = False               # passer a True apres branchement
ARDUINO_PORT = "COM3"                 # voir Gestionnaire de peripheriques > Ports (COM)
ARDUINO_BAUD = 9600

# ------------------------------------------------------------------- Logs
LOG_DIR = "logs"
DATA_DIR = "data"                     # base des conducteurs et trajets (data/conducteurs.db)
MIN_TRIP_SECONDS = 5                  # un trajet plus court n'est pas enregistre
OPEN_REPORT = True                    # ouvre le rapport de session dans le navigateur a la fin

# ----------------------------------------------------- Reglages personnels
# Vos reglages (topic ntfy, camera...) vont dans config_local.py : ce fichier
# n'est jamais ecrase quand on met a jour le projet.
try:
    from config_local import *      # noqa: F401,F403
except ImportError:
    pass
