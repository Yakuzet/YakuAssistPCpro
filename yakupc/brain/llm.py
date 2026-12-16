import json
import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import httpx

log = logging.getLogger("yakupc.llm")
NO_WINDOW = 0x08000000


def ollama_exe():
    p = shutil.which("ollama")
    if p:
        return p
    cand = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(cand) if cand.exists() else None


NUM_CTX = 8192

class SayStream:
    def __init__(self, on_delta):
        self.on_delta = on_delta
        self.buf = ""
        self.pos = None
        self.done = False
        self.out = ""

    def feed(self, piece: str):
        self.buf += piece
        if self.done:
            return
        if self.pos is None:
            i = self.buf.find('"say"')
            if i < 0:
                return
            j = self.buf.find('"', i + 5)
            if j < 0:
                return
            k = self.buf.find(":", i + 5)
            if k < 0 or k > j:
                return
            self.pos = j + 1
        text = []
        i = self.pos
        while i < len(self.buf):
            ch = self.buf[i]
            if ch == "\\":
                if i + 1 >= len(self.buf):
                    break
                nxt = self.buf[i + 1]
                if nxt == "u":
                    if i + 6 > len(self.buf):
                        break
                    try:
                        text.append(chr(int(self.buf[i + 2:i + 6], 16)))
                    except ValueError:
                        pass
                    i += 6
                    continue
                text.append({"n": "\n", "t": " ", '"': '"', "\\": "\\", "/": "/"}.get(nxt, nxt))
                i += 2
                continue
            if ch == '"':
                self.done = True
                i += 1
                break
            text.append(ch)
            i += 1
        self.pos = i
        if text:
            s = "".join(text)
            self.out += s
            self.on_delta(s)


class Llm:
    def __init__(self, settings):
        self.s = settings
        self.client = httpx.Client(timeout=httpx.Timeout(300, connect=3))
        self.lock = threading.Lock()
        self.last_used = 0.0
        self.loaded = False
        self.loading = False
        self._warming = threading.Event()

    @property
    def host(self):
        return self.s.llm_host.rstrip("/")

    def alive(self) -> bool:
        try:
            return self.client.get(self.host + "/api/version", timeout=2).status_code == 200
        except Exception:
            return False

    def ensure_server(self, wait=20) -> bool:
        if self.alive():
            return True
        exe = ollama_exe()
        if not exe:
            return False
        try:
            self._served = subprocess.Popen([exe, "serve"], creationflags=NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            log.error("ollama serve failed: %s", e)
            return False
        t0 = time.time()
        while time.time() - t0 < wait:
            if self.alive():
                return True
            time.sleep(0.5)
        return False

    def stop_server(self):
        proc = getattr(self, "_served", None)
        if not proc or proc.poll() is not None:
            return
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], creationflags=NO_WINDOW,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        except Exception as e:
            log.warning("ollama stop failed: %s", e)
        self._served = None

    def models(self) -> list:
        try:
            r = self.client.get(self.host + "/api/tags", timeout=5).json()
            return [m["name"] for m in r.get("models", [])]
        except Exception:
            return []

    def has_model(self, name) -> bool:
        ms = self.models()
        return name in ms or (":" not in name and any(m.startswith(name + ":") for m in ms))

    def pull(self, name, progress=None):
        with self.client.stream("POST", self.host + "/api/pull", json={"model": name, "stream": True}, timeout=None) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                j = json.loads(line)
                if "error" in j:
                    raise RuntimeError(j["error"])
                if progress and j.get("total"):
                    progress(j.get("completed", 0) / j["total"], j.get("status", ""))
                elif progress:
                    progress(None, j.get("status", ""))

    def keep_alive(self):
        return f"{max(1, int(self.s.llm_keep_alive_min))}m"

    def warm(self):
        if not self.s.llm_model or self._warming.is_set():
            return
        self._warming.set()

        def run():
            try:
                self.ensure_server()
                if not self.is_loaded():
                    self.loading = True
                self.client.post(self.host + "/api/generate",
                                 json={"model": self.s.llm_model, "keep_alive": self.keep_alive(),
                                       "options": {"num_ctx": NUM_CTX}}, timeout=300)
                self.loaded = True
            except Exception as e:
                log.warning("warm failed: %s", e)
            finally:
                self.loading = False
                self._warming.clear()
        threading.Thread(target=run, daemon=True, name="llm-warm").start()

    def ensure_loaded(self, on_loading=None, timeout=300):
        if not self._warming.is_set() and self.is_loaded():
            return
        if on_loading:
            on_loading()
        self.warm()
        t0 = time.time()
        while self._warming.is_set() and time.time() - t0 < timeout:
            time.sleep(0.1)

    def unload(self):
        if not self.s.llm_model:
            return
        try:
            self.client.post(self.host + "/api/generate", json={"model": self.s.llm_model, "keep_alive": 0}, timeout=10)
        except Exception:
            pass
        self.loaded = False

    def is_loaded(self) -> bool:
        try:
            r = self.client.get(self.host + "/api/ps", timeout=2).json()
            return any(m.get("name") == self.s.llm_model or m.get("model") == self.s.llm_model for m in r.get("models", []))
        except Exception:
            return False

    def chat(self, messages, schema=None, on_say=None, temperature=0.3, num_ctx=None, cancel=None) -> dict:
        self.ensure_server()
        body = {
            "model": self.s.llm_model, "messages": messages, "stream": True, "think": False,
            "keep_alive": self.keep_alive(),
            "options": {"temperature": temperature, "num_ctx": num_ctx or NUM_CTX, "top_p": 0.9},
        }
        if schema:
            body["format"] = schema
        content = []
        stream = SayStream(on_say) if (on_say and schema) else None
        with self.lock:
            self.last_used = time.time()
            with self.client.stream("POST", self.host + "/api/chat", json=body) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"ollama {r.status_code}: {r.read().decode('utf-8', 'ignore')[:300]}")
                for line in r.iter_lines():
                    if cancel is not None and cancel.is_set():
                        break
                    if not line:
                        continue
                    j = json.loads(line)
                    if "error" in j:
                        raise RuntimeError(j["error"])
                    piece = j.get("message", {}).get("content", "")
                    if piece:
                        content.append(piece)
                        if stream:
                            stream.feed(piece)
                        elif on_say and not schema:
                            on_say(piece)
                    if j.get("done"):
                        break
            self.loaded = True
            self.last_used = time.time()
        text = "".join(content)
        if not schema:
            return {"text": text}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start, end = text.find("{"), text.rfind("}")
            if start >= 0 and end > start:
                try:
                    return json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    pass
            return {"say": stream.out if stream else "", "actions": [], "ask": False}
