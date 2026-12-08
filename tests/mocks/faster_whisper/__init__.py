# Stand-in for faster-whisper (speech input, Task 6): every recording is "heard" as the same sentence.
# Use: PYTHONPATH=tests/mocks python3 ui/panel.py   (or before pipeline/speech_eval.py, run_pipeline.py --audio)
import os


class _Segment:
    def __init__(self, text):
        self.text = text


class _Info:
    duration = 2.0


class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8"):
        self.name = name

    def transcribe(self, path, **kw):
        if (os.path.getsize(path) if isinstance(path, str) else len(path)) == 0:   # a file or decoded samples
            raise ValueError("empty audio")
        return iter([_Segment(" Use C.F. 233 to bring the blood sample"), _Segment(" to the hospital.")]), _Info()
