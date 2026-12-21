import os
import subprocess

from internals.core.Convertion.whisper_client import WhisperClient
from internals.core.recipe import RecipeError, TransientError

# Larges : sur un disque saturé, ffmpeg peut mettre longtemps à seulement démarrer.
PROBE_TIMEOUT = 300
CONVERT_TIMEOUT = 900


def speak_to_text(path: str, workdir: str) -> str:
    """Transcrit le son d'une vidéo ; renvoie "" si elle n'a pas de piste audio."""
    audio_path = os.path.join(workdir, "audio.wav")
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=index", "-of", "csv=p=0", path],
            check=True, capture_output=True, text=True, timeout=PROBE_TIMEOUT,
        )
        if not probe.stdout.strip():
            return ""
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", path,
             "-vn", "-ac", "1", "-ar", "16000", audio_path],
            check=True, capture_output=True, text=True, timeout=CONVERT_TIMEOUT,
        )
    except subprocess.TimeoutExpired as e:
        print(f"ffmpeg: {e}")
        raise TransientError("Le serveur est surchargé, nouvel essai plus tard.")
    except subprocess.SubprocessError as e:
        print(f"ffmpeg: {e}")
        raise RecipeError("Le son de la vidéo est illisible.")

    base_url = os.getenv("WHISPER_BASE_URL", "http://localhost:9000")
    return WhisperClient(base_url=base_url).transcribe(audio_path)
