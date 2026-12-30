"""
arduino_link.py - Alertes MATERIELLES : le PC envoie l'etat a l'Arduino par USB (port serie).
Protocole tres simple : un caractere par changement d'etat -> '0' '1' '2' '3' (+ retour a la ligne).
L'Arduino pilote ensuite les LED et le buzzer (voir arduino/drowsiness_alert/drowsiness_alert.ino).
"""
import time
import config as cfg

try:
    import serial
except ImportError:
    serial = None


class ArduinoLink:
    def __init__(self):
        self.enabled = False
        self._ser = None
        if not cfg.ARDUINO_ENABLED:
            return
        if serial is None:
            print("[arduino] Installez pyserial : pip install pyserial")
            return
        try:
            self._ser = serial.Serial(cfg.ARDUINO_PORT, cfg.ARDUINO_BAUD, timeout=0)
            time.sleep(2.0)          # l'Arduino Uno redemarre a l'ouverture du port
            self.enabled = True
            self.send_state(0)
            print(f"[arduino] Connecte sur {cfg.ARDUINO_PORT}")
        except Exception as exc:
            print(f"[arduino] Desactive ({cfg.ARDUINO_PORT}) : {exc}")

    def send_state(self, state):
        """state : entier 0..3 (State.NORMAL .. State.SOMNOLENCE)."""
        if not self.enabled:
            return
        try:
            self._ser.write(f"{int(state)}\n".encode("ascii"))
        except Exception as exc:
            print(f"[arduino] Liaison perdue : {exc}")
            self.enabled = False

    def close(self):
        if self.enabled:
            self.send_state(0)       # eteint les alertes
            self._ser.close()
