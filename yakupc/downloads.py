import logging
from pathlib import Path

import httpx

from .config import MODELS

log = logging.getLogger("yakupc.downloads")

PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/tr/tr_TR/{name}/{quality}/tr_TR-{name}-{quality}{ext}?download=true"
VOICES = {
    "tr_TR-dfki-medium": "DFKI (erkek, çevrimdışı)",
}


def fetch(url: str, dest: Path, progress=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
    if total and tmp.stat().st_size != total:
        tmp.unlink(missing_ok=True)
        raise IOError("indirme yarım kaldı")
    tmp.replace(dest)


def voice_path(voice: str) -> Path:
    return MODELS / "piper" / f"{voice}.onnx"


def ensure_voice(voice: str, progress=None) -> Path:
    onnx = voice_path(voice)
    cfg = Path(str(onnx) + ".json")
    if onnx.exists() and cfg.exists():
        return onnx
    _, name, quality = voice.split("-")
    fetch(PIPER_URL.format(name=name, quality=quality, ext=".onnx.json"), cfg)
    fetch(PIPER_URL.format(name=name, quality=quality, ext=".onnx"), onnx, progress)
    return onnx


def whisper_path(model: str):
    root = MODELS / "whisper"
    tag = model.replace("/", "--")
    hits = sorted(root.glob(f"models--*{tag}*/snapshots/*/model.bin"), key=lambda p: p.stat().st_mtime, reverse=True)
    return hits[0].parent if hits else None


def whisper_cached(model: str) -> bool:
    return whisper_path(model) is not None


def ensure_whisper(model: str, progress=None):
    if whisper_cached(model):
        return
    from faster_whisper.utils import _MODELS
    repo = _MODELS.get(model, model)
    from huggingface_hub import HfApi, hf_hub_download
    root = MODELS / "whisper"
    files = [f.rfilename for f in HfApi().model_info(repo, files_metadata=True).siblings]
    want = [f for f in files if f in ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json") or f.startswith("vocabulary")]
    for i, f in enumerate(want):
        hf_hub_download(repo, f, cache_dir=str(root))
        if progress:
            progress((i + 1) / len(want))
