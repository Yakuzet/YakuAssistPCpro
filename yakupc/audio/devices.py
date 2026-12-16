import logging
import threading
import time

import sounddevice as sd

log = logging.getLogger("yakupc.devices")

_lock = threading.RLock()
_state = {"id": None, "checked": 0.0}
_inputs = []


def register_input(stream_owner):
    if stream_owner not in _inputs:
        _inputs.append(stream_owner)


def unregister_input(stream_owner):
    if stream_owner in _inputs:
        _inputs.remove(stream_owner)


def default_output_id():
    try:
        from ..tools.audio_out import _co_init
        _co_init()
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetSpeakers().id
    except Exception:
        return None


def reinit():
    with _lock:
        owners = list(_inputs)
        for o in owners:
            try:
                if o.stream:
                    o.stream.close()
            except Exception:
                pass
        try:
            sd._terminate()
            sd._initialize()
        except Exception as e:
            log.error("portaudio reinit failed: %s", e)
        for o in owners:
            o._open_stream()
        _state["id"] = default_output_id()
        _state["checked"] = time.time()
        log.info("audio reinitialized for new default output")


def ensure_current(min_interval=1.0):
    with _lock:
        now = time.time()
        if now - _state["checked"] < min_interval:
            return False
        _state["checked"] = now
        cur = default_output_id()
        if cur is None:
            return False
        if _state["id"] is None:
            _state["id"] = cur
            return False
        if cur != _state["id"]:
            reinit()
            return True
        return False
