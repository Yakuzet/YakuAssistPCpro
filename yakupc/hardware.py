import shutil
import subprocess
import winreg
from dataclasses import dataclass

import psutil

NO_WINDOW = 0x08000000


@dataclass
class Gpu:
    name: str
    vram_gb: float
    nvidia: bool


@dataclass
class Plan:
    llm: str
    llm_fallbacks: list
    stt_model: str
    stt_device: str
    stt_compute: str
    wake_model: str
    wake_device: str
    summary: str


def gpus() -> list:
    out = []
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            r = subprocess.run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
            for line in r.stdout.strip().splitlines():
                name, mem = [x.strip() for x in line.split(",")]
                out.append(Gpu(name, float(mem) / 1024, True))
        except Exception:
            pass
    if out:
        return out
    key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, sub) as k:
                        name = winreg.QueryValueEx(k, "DriverDesc")[0]
                        try:
                            mem = winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0]
                        except OSError:
                            mem = winreg.QueryValueEx(k, "HardwareInformation.MemorySize")[0]
                        if isinstance(mem, bytes):
                            mem = int.from_bytes(mem, "little")
                        out.append(Gpu(name, int(mem) / 1024 ** 3, "nvidia" in name.lower()))
                except OSError:
                    continue
    except OSError:
        pass
    return out


def cuda_ok() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def ram_gb() -> float:
    return psutil.virtual_memory().total / 1024 ** 3


def plan() -> Plan:
    gs = gpus()
    best = max(gs, key=lambda g: g.vram_gb, default=None)
    vram = best.vram_gb if best else 0.0
    ram = ram_gb()
    cuda = cuda_ok()
    if vram >= 10.5:
        llm, fb = "gemma4:12b", ["qwen3.5:9b", "gemma3:12b", "qwen3:8b"]
    elif vram >= 7.5:
        llm, fb = "qwen3.5:9b", ["gemma4:e4b", "qwen3:8b"]
    elif vram >= 5 or ram >= 24:
        llm, fb = "gemma4:e4b", ["qwen3.5:4b", "qwen3:4b"]
    else:
        llm, fb = "qwen3.5:4b", ["qwen3:4b", "gemma3:4b"]
    if cuda and vram >= 5.5:
        stt = ("large-v3-turbo", "cuda", "float16")
        wake = ("large-v3-turbo", "cuda")
    elif cuda and vram >= 3:
        stt = ("large-v3-turbo", "cuda", "int8_float16")
        wake = ("base", "cpu")
    elif ram >= 16:
        stt = ("small", "cpu", "int8")
        wake = ("base", "cpu")
    else:
        stt = ("base", "cpu", "int8")
        wake = ("tiny", "cpu")
    gpu_txt = f"{best.name} ({vram:.0f} GB)" if best else "ekran kartı yok"
    summary = f"{gpu_txt}, {ram:.0f} GB RAM → dil modeli {llm}, konuşma tanıma {stt[0]} ({'ekran kartı' if stt[1] == 'cuda' else 'işlemci'})"
    return Plan(llm, fb, stt[0], stt[1], stt[2], wake[0], wake[1], summary)
