import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve()
APP = "YakuAssistPCpro"


def pkg_dir(name):
    spec = importlib.util.find_spec(name)
    if spec is None:
        return None
    if spec.submodule_search_locations:
        return Path(list(spec.submodule_search_locations)[0])
    return Path(spec.origin).parent if spec.origin else None


datas = []
binaries = []
hiddenimports = collect_submodules("yakupc")

datas += collect_data_files("faster_whisper")
datas += collect_data_files("piper_tts", excludes=["**/train/**", "**/img/**"])
binaries += collect_dynamic_libs("piper_tts")
binaries += collect_dynamic_libs("onnxruntime")
binaries += collect_dynamic_libs("ctranslate2")
binaries += collect_dynamic_libs("uiautomation")
datas += collect_data_files("uiautomation")
hiddenimports += ["piper_tts", "piper_tts.voice", "piper_tts.config", "piper_tts.phonemize_espeak",
                  "onnxruntime", "ctranslate2", "faster_whisper", "huggingface_hub",
                  "comtypes.stream", "pycaw.pycaw", "win32timezone"]

nvidia = pkg_dir("nvidia")
if nvidia and nvidia.exists():
    for bin_dir in nvidia.glob("*/bin"):
        for dll in bin_dir.glob("*.dll"):
            if dll.name.lower().startswith("nvblas"):
                continue
            binaries.append((str(dll), f"nvidia/{bin_dir.parent.name}/bin"))

excludes = ["tkinter", "torch", "torchaudio", "tensorflow", "matplotlib", "IPython", "jupyter",
            "pytest", "piper_tts.train", "onnx", "pandas", "scipy"]

a = Analysis(
    [str(ROOT / "yakupc" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "assets" / "app.ico") if (ROOT / "assets" / "app.ico").exists() else None,
    version=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP,
)
