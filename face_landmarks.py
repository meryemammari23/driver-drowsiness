"""
face_landmarks.py - Modules 2 et 3 : detection du visage et des points
caracteristiques (yeux, bouche, nez) avec MediaPipe Face Mesh (468 points).
"""
import cv2
import numpy as np
import mediapipe as mp


class FaceLandmarkDetector:
    def __init__(self):
        self._mesh = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=False,      # mode video : suivi d'une frame a l'autre
            max_num_faces=1,              # un seul conducteur
            refine_landmarks=True,        # +10 points : les iris (468 a 477)
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5)

    def detect(self, frame_bgr):
        """Retourne un tableau (478, 2) de coordonnees en pixels, ou None si pas de visage."""
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)   # MediaPipe attend du RGB
        rgb.flags.writeable = False
        result = self._mesh.process(rgb)
        if not result.multi_face_landmarks:
            return None
        pts = result.multi_face_landmarks[0].landmark
        return np.array([(p.x * w, p.y * h) for p in pts], dtype=np.float32)

    def close(self):
        self._mesh.close()
