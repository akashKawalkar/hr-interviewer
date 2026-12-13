"""Smart Turn: does this recording sound like the speaker has finished?"""

from functools import lru_cache

import numpy as np

from app.voice import MODELS_DIR
from app.voice.audio import RATE

MODEL = MODELS_DIR / "smart-turn-v3.2-cpu.onnx"
SECONDS = 8  # the model only looks at the end of the answer


def _mel_filters(n_fft: int = 400, n_mels: int = 80) -> np.ndarray:
    """Slaney mel filters, the ones Whisper uses."""

    def to_mel(hz):
        log = 15 + 27 * np.log(np.maximum(hz, 1e-9) / 1000) / np.log(6.4)
        return np.where(hz < 1000, 3 * hz / 200, log)

    def to_hz(mel):
        return np.where(mel < 15, 200 * mel / 3, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))

    edges = to_hz(np.linspace(0, to_mel(np.float64(RATE / 2)), n_mels + 2))
    freqs = np.linspace(0, RATE / 2, n_fft // 2 + 1)
    lower = (freqs - edges[:-2, None]) / np.diff(edges)[:-1, None]
    upper = (edges[2:, None] - freqs) / np.diff(edges)[1:, None]
    return np.maximum(0, np.minimum(lower, upper)) * (2 / (edges[2:] - edges[:-2]))[:, None]


def features(samples: np.ndarray) -> np.ndarray:
    """The Whisper log-mel spectrogram of the last few seconds, shape (1, 80, 800)."""
    length = SECONDS * RATE
    samples = samples[-length:]
    samples = np.pad(samples, (length - len(samples), 0))
    samples = (samples - samples.mean()) / np.sqrt(samples.var() + 1e-7)
    padded = np.pad(samples, 200, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, 400)[::160]
    power = np.abs(np.fft.rfft(frames * np.hanning(401)[:-1], axis=1)) ** 2
    mel = np.log10(np.maximum(_mel_filters() @ power[:-1].T, 1e-10))
    return ((np.maximum(mel, mel.max() - 8) + 4) / 4).astype(np.float32)[None]


@lru_cache
def _session():
    import onnxruntime  # loaded only when voice is used

    return onnxruntime.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])


def finished_probability(samples: np.ndarray) -> float:
    session = _session()
    name = session.get_inputs()[0].name
    return float(session.run(None, {name: features(samples)})[0].item())
