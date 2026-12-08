"""Speech input for the control panel (Task 6): the microphone button on the Mission tab and the Speech tab.

The browser records the microphone (MediaRecorder, WebM/Opus) and sends the audio here; Whisper turns it into text
on this computer (pipeline/speech.py). Recordings of test requests are kept in pipeline/speech/<set>/<speaker>/,
which is not committed, and evaluated with pipeline/speech_eval.py.
"""
import json
import re
import tempfile
import threading
from pathlib import Path

import run_eval as ev
import speech
import speech_eval

PIPE = Path(speech.__file__).resolve().parent
WORLD_FILES = {"v1": PIPE / "world.json", "v2": PIPE / "world_v2.json"}
EXT = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3",
       "audio/mp4": ".m4a"}
MAX_BYTES = 10 * 1024 * 1024
SPEAKER = re.compile(r"^[A-Za-z0-9_-]{1,30}$")


def ext_of(ctype):
    return EXT.get((ctype or "").split(";")[0].strip().lower(), ".webm")


class Voice:
    def __init__(self):
        self.tr = speech.Transcriber()
        self.lock = threading.Lock()            # one transcription at a time (the model is shared)
        try:
            import faster_whisper          # noqa: F401
            self.installed = True
        except ImportError:
            self.installed = False

    def status(self):
        return {"installed": self.installed, "model": self.tr.model_name, "device": self.tr.device,
                "loaded": self.tr._model is not None}

    @staticmethod
    def _tests(set_name):
        if set_name not in speech_eval.SETS:
            raise ValueError("unknown test set")
        tests_file, world_file = speech_eval.SETS[set_name]
        return ev.load_tests(PIPE / tests_file), json.loads((PIPE / world_file).read_text())

    @staticmethod
    def _folder(set_name, speaker):
        if not SPEAKER.match(speaker or ""):
            raise ValueError("speaker name: letters, digits, - and _ only (max. 30)")
        return speech_eval.ROOT / set_name / speaker

    def sets_info(self, set_name, speaker=""):
        tests, _ = self._tests(set_name)
        base = speech_eval.ROOT / set_name
        speakers = sorted(p.name for p in base.iterdir() if p.is_dir()) if base.exists() else []
        recorded = sorted(speech_eval.recordings(set_name, speaker).get(speaker, {})) if speaker else []
        return {"set": set_name, "tests": [{"n": i, "category": c, "request": q, "state": st}
                                           for i, (c, q, _, st) in enumerate(tests, 1)],
                "speakers": speakers, "recorded": recorded, "folder": str(base)}

    def save(self, set_name, speaker, n, data, ctype):
        tests, _ = self._tests(set_name)
        if not 1 <= n <= len(tests):
            raise ValueError(f"no request {n} in this test set")
        if not data or len(data) > MAX_BYTES:
            raise ValueError("empty or too long recording (max. 10 MB)")
        folder = self._folder(set_name, speaker)
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob(f"{n:02d}.*"):            # one take per request: the new one replaces the old
            if old.suffix.lower() in speech.AUDIO_TYPES:
                old.unlink()
        path = folder / f"{n:02d}{ext_of(ctype)}"
        path.write_bytes(data)
        return {"saved": path.name, "recorded": sorted(speech_eval.recordings(set_name, speaker).get(speaker, {}))}

    def audio(self, set_name, speaker, n):
        self._tests(set_name)                            # known test set only
        self._folder(set_name, speaker)                  # valid speaker name only (no path outside the recordings)
        f = speech_eval.recordings(set_name, speaker).get(speaker, {}).get(n)
        if not f:
            raise FileNotFoundError("no recording")
        ctype = next((k for k, v in EXT.items() if v == f.suffix.lower()), "application/octet-stream")
        return f.read_bytes(), ctype

    def transcribe(self, data, ctype, world_name="v1", set_name=None, n=None):
        if not data or len(data) > MAX_BYTES:
            raise ValueError("empty or too long recording (max. 10 MB)")
        world = json.loads(WORLD_FILES.get(world_name, WORLD_FILES["v1"]).read_text())
        typed = None
        if set_name and n:
            tests, world = self._tests(set_name)
            if not 1 <= n <= len(tests):
                raise ValueError(f"no request {n} in this test set")
            cat, typed, _, state = tests[n - 1]
            world = ev.apply_state(world, state)
        with tempfile.NamedTemporaryFile(suffix=ext_of(ctype)) as f:
            f.write(data)
            f.flush()
            with self.lock:
                r = self.tr.transcribe(f.name, world)
        if typed:
            r.update(typed=typed, **speech.wer(typed, r["text"]))
        return r
