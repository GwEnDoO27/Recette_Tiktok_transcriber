import os

import requests  # type: ignore

from internals.core.recipe import TransientError

# Large : au premier lancement, le service télécharge son modèle.
TIMEOUT = (5, 1800)


class WhisperClient:
    def __init__(self, base_url: str = "http://localhost:9000"):
        self.api_transcribe = f"{base_url}/transcribe"

    def transcribe(self, audio_path: str) -> str:
        """Envoie un fichier audio au service Whisper et renvoie le texte."""
        try:
            with open(audio_path, "rb") as f:
                files = {"file": (os.path.basename(audio_path), f, "audio/wav")}
                response = requests.post(self.api_transcribe, files=files, timeout=TIMEOUT)
            if response.status_code != 200:
                print(f"Whisper: status {response.status_code}")
                raise TransientError("La transcription a échoué.")
            return response.json().get("text", "").strip()
        except requests.RequestException as e:
            print(f"Whisper: {e}")
            raise TransientError("Le service de transcription ne répond pas.")
