"""
notifier.py - Alertes sur telephone via ntfy (https://ntfy.sh).
Le PC envoie une requete HTTP POST : aucune carte n'est necessaire pour cela.
L'envoi se fait dans un thread pour ne JAMAIS ralentir la boucle video.
Aucune image n'est envoyee : uniquement un court message texte.
"""
import threading
import config as cfg
from classifier import State, LABELS

try:
    import requests
except ImportError:
    requests = None


class NtfyNotifier:
    def __init__(self):
        self._last_sent = {}
        topic_ok = bool(cfg.NTFY_TOPIC) and cfg.NTFY_TOPIC != "CHANGE_ME"
        self.enabled = bool(cfg.NTFY_ENABLED and requests and topic_ok)
        if cfg.NTFY_ENABLED and not self.enabled:
            print("[ntfy] Desactive : verifiez 'requests' et NTFY_TOPIC dans config.py")

    @property
    def _url(self):
        return f"{cfg.NTFY_SERVER.rstrip('/')}/{cfg.NTFY_TOPIC}"

    def notify(self, state, reasons, t):
        """A appeler a chaque frame : n'envoie que FATIGUE / SOMNOLENCE, avec un delai minimum."""
        if not self.enabled or state < State.FATIGUE:
            return
        last = self._last_sent.get(state)
        if last is not None and t - last < cfg.NTFY_MIN_INTERVAL:
            return
        self._last_sent[state] = t
        threading.Thread(target=self._post, args=(state, reasons), daemon=True).start()

    def _post(self, state, reasons):
        detail = f" ({' | '.join(reasons)})" if reasons else ""
        body = f"{LABELS[state]}{detail}. Faites une pause des que possible."
        # En-tetes en ASCII uniquement (limite HTTP) ; le corps peut contenir des accents.
        headers = {
            "Title": "Alerte conducteur",
            "Priority": "urgent" if state == State.SOMNOLENCE else "high",
            "Tags": "rotating_light" if state == State.SOMNOLENCE else "warning",
        }
        try:
            requests.post(self._url, data=body.encode("utf-8"), headers=headers, timeout=5)
        except Exception as exc:
            print(f"[ntfy] Echec d'envoi : {exc}")

    def send_test(self):
        """Envoie un message de test (python main.py --test-ntfy)."""
        if not requests:
            print("[ntfy] Installez 'requests' : pip install requests")
            return
        if not cfg.NTFY_TOPIC or cfg.NTFY_TOPIC == "CHANGE_ME":
            print("[ntfy] Definissez NTFY_TOPIC dans config.py")
            return
        try:
            r = requests.post(self._url, data="Test : le systeme de detection de fatigue est connecte.".encode("utf-8"),
                              headers={"Title": "Test ntfy", "Tags": "white_check_mark"}, timeout=5)
            print(f"[ntfy] Test envoye (code HTTP {r.status_code}) vers {self._url}")
        except Exception as exc:
            print(f"[ntfy] Echec : {exc}")
