"""
video.py - Module 1 : acquisition video (webcam ou fichier).
"""
import cv2
import config as cfg


class VideoSource:
    def __init__(self, source=None):
        """source = None -> webcam ; sinon chemin d'un fichier video."""
        self.is_file = source is not None
        self.cap = cv2.VideoCapture(source if self.is_file else cfg.CAMERA_INDEX,
                                    *([] if self.is_file else [cv2.CAP_DSHOW]))
        if not self.cap.isOpened():
            raise RuntimeError(
                "Impossible d'ouvrir la camera/la video. "
                "Fermez Teams/Zoom/Chrome ou essayez CAMERA_INDEX = 1 dans config.py")
        if not self.is_file:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.FRAME_WIDTH)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.FRAME_HEIGHT)

    def read(self):
        """Retourne (ok, frame_bgr)."""
        ok, frame = self.cap.read()
        if ok and cfg.MIRROR and not self.is_file:
            frame = cv2.flip(frame, 1)
        return ok, frame

    def release(self):
        self.cap.release()
