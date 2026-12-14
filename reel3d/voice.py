"""Neural voiceover (Kokoro, runs offline on CPU). Model files are downloaded once and cached."""
import json
import os
import urllib.request
from pathlib import Path

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
CACHE = Path(os.environ.get("KOKORO_CACHE", Path.home() / ".cache" / "kokoro"))


def _models():
    CACHE.mkdir(parents=True, exist_ok=True)
    for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        p = CACHE / f
        if not p.exists() or p.stat().st_size < 1_000_000:
            urllib.request.urlretrieve(BASE + f, p)
    return CACHE / "kokoro-v1.0.onnx", CACHE / "voices-v1.0.bin"


def synth(lines, out_wav, voice="bm_george", speed=1.2, gap=0.28):
    """Speaks each line; returns [(start, end)] seconds per line."""
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro
    k = Kokoro(*map(str, _models()))
    lang = "en-gb" if voice.startswith("b") else "en-us"
    parts, timing, t, sr = [], [], 0.0, 24000
    for line in lines:
        a, sr = k.create(line, voice=voice, speed=speed, lang=lang)
        timing.append((round(t, 3), round(t + len(a) / sr, 3)))
        parts += [a, np.zeros(int(sr * gap), dtype=a.dtype)]
        t += len(a) / sr + gap
    sf.write(str(out_wav), np.concatenate(parts), sr)
    Path(str(out_wav) + ".json").write_text(json.dumps(timing))
    return timing
