"""Tests du service avec de faux modules torch et whisper : ni GPU ni modèle."""

import importlib.util
import sys
import threading
import time
import types
import weakref
from pathlib import Path

import pytest
import requests
import uvicorn


@pytest.fixture
def service(monkeypatch):
    state = types.SimpleNamespace(model=lambda: None, alive=[], delay=0, error=None)

    class Model:
        def transcribe(self, *args, **kwargs):
            time.sleep(state.delay)
            if state.error:
                raise RuntimeError(state.error)  # neuve : elle retient la pile d'appels
            return {"text": " Bonjour ", "language": "fr"}

    def load_model(*args, **kwargs):
        model = Model()
        state.model = weakref.ref(model)
        return model

    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(
        is_available=lambda: True,
        get_device_name=lambda i: "GPU",
        get_device_properties=lambda i: types.SimpleNamespace(total_memory=6 * 2**30),
        mem_get_info=lambda i: (5 * 2**30, 6 * 2**30),
        empty_cache=lambda: state.alive.append(state.model() is not None),
    )
    whisper = types.ModuleType("whisper")
    whisper.load_model = load_model
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "whisper", whisper)

    path = Path(__file__).resolve().parent.parent / "main.py"
    spec = importlib.util.spec_from_file_location("whisper_service", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_evict_ollama", lambda: None)

    server = uvicorn.Server(uvicorn.Config(module.app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    state.url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    yield state
    server.should_exit = True
    thread.join(timeout=10)


def transcribe(service):
    return requests.post(f"{service.url}/transcribe", files={"file": ("a.wav", b"x")}, timeout=10)


def test_health_during_transcription(service):
    service.delay = 3
    running = threading.Thread(target=transcribe, args=(service,))
    running.start()
    time.sleep(0.5)
    started = time.time()
    assert requests.get(f"{service.url}/health", timeout=1).status_code == 200
    assert time.time() - started < 1
    assert running.is_alive()
    running.join()


def test_model_released_before_empty_cache(service):
    response = transcribe(service)
    assert response.json() == {"text": "Bonjour", "language": "fr"}
    assert service.alive == [False]


def test_model_released_after_error(service):
    service.error = "CUDA out of memory"
    response = transcribe(service)
    assert response.status_code == 500 and "out of memory" in response.json()["detail"]
    assert service.alive == [False]
