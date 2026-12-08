#!/usr/bin/env python3
"""Task 6: speech input. A spoken request (audio file) becomes the text request of the pipeline.

Speech recognition runs locally with Whisper (Radford et al., 2023) through faster-whisper, so no audio leaves the
computer. Two small helpers make the text fit our pipeline:
- the vocabulary of the world (drone names, places, parcels, objects) is given to Whisper as a hint (initial prompt),
- drone names that Whisper writes in other ways ("C.F. 233", "CF-233", "see eff two three three") become "cf233".

    python3 speech.py recording.wav                      # print the text
    python3 speech.py recording.webm --world world_v2.json --model small --device cpu
    python3 speech.py --download                         # fetch the model once (about 0.5 GB for "small")

Also: wer(reference, hypothesis) = word error rate (substitutions + deletions + insertions) / words in the reference.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MODEL = os.environ.get("TOPIC11_WHISPER_MODEL", "small")
DEFAULT_DEVICE = os.environ.get("TOPIC11_WHISPER_DEVICE", "cpu")   # cpu keeps the GPU free for the language model
AUDIO_TYPES = (".wav", ".webm", ".ogg", ".mp3", ".m4a", ".flac")

NUM = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
       "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
       "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19",
       "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80",
       "ninety": "90", "hundred": "100"}
DIGIT_WORDS = {k: v for k, v in NUM.items() if len(v) == 1}


def vocabulary(world):
    """Hint for Whisper: the words of this world, written the way the pipeline expects them."""
    drones = ", ".join(u["id"] for u in world.get("uas", []))
    places = ", ".join(p["name"].replace("_", " ") for p in world.get("places", []))
    parcels = ", ".join(p.get("label") or p.get("description") or p["id"] for p in world.get("parcels", []))
    objects = ", ".join(o.get("label") or o["name"].replace("_", " ") for o in world.get("inspection_objects", []))
    hint = f"Drone delivery requests on a hospital campus. Drones: {drones}. Places: {places}."
    if parcels:
        hint += f" Parcels: {parcels}."
    if objects:
        hint += f" Inspection objects: {objects}."
    return hint


_W = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_CF = re.compile(r"\b(?:c|see|sea|si)\s*[\.\-]?\s*(?:f|eff|ef)\s*[\.\-]?\s*"
                 rf"(\d(?:\s*\d){{2}}|{_W}(?:[\s\-]+{_W}){{2}})\b", re.IGNORECASE)
_CF_HUNDREDS = re.compile(r"\b(?:c|see|si)\s*[\.\-]?\s*(?:f|eff|ef)\s*[\.\-]?\s*two\s+(?:hundred\s+(?:and\s+)?)?"
                          r"thirty[\s\-]*(one|two|three|four|five|six|seven|eight|nine)\b", re.IGNORECASE)


def normalize(text):
    """Write drone names as the pipeline knows them; leave everything else as Whisper heard it."""
    def digits(m):
        s = m.group(1)
        for w, d in DIGIT_WORDS.items():
            s = re.sub(rf"\b{w}\b", d, s, flags=re.IGNORECASE)
        return "cf" + re.sub(r"[^\d]", "", s)
    text = _CF_HUNDREDS.sub(lambda m: "cf23" + DIGIT_WORDS[m.group(1).lower()], text)
    text = _CF.sub(digits, text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(text):
    t = normalize(text).lower()
    t = re.sub(r"[^\w\s%]", " ", t)
    return [NUM.get(w, w) for w in t.split()]


def wer(reference, hypothesis):
    """Word error rate and its parts: {'wer', 'sub', 'del', 'ins', 'n'} (case, punctuation and 'three'/'3' ignored)."""
    r, h = _tokens(reference), _tokens(hypothesis)
    # edit distance on words, keeping the kind of each edit
    d = [[(j, 0, 0, j) for j in range(len(h) + 1)]]           # (cost, sub, del, ins)
    for i in range(1, len(r) + 1):
        row = [(i, 0, i, 0)]
        for j in range(1, len(h) + 1):
            if r[i - 1] == h[j - 1]:
                row.append(d[i - 1][j - 1])
            else:
                s, de, ins = d[i - 1][j - 1], d[i - 1][j], row[j - 1]
                row.append(min((s[0] + 1, s[1] + 1, s[2], s[3]), (de[0] + 1, de[1], de[2] + 1, de[3]),
                               (ins[0] + 1, ins[1], ins[2], ins[3] + 1)))
        d.append(row)
    cost, sub, dele, ins = d[-1][-1]
    n = len(r)
    return {"wer": round(cost / n, 3) if n else 0.0, "sub": sub, "del": dele, "ins": ins, "n": n}


def decode(path, rate=16000):
    """Audio file -> 16 kHz mono float32 samples, read with PyAV (installed with faster-whisper).

    We decode ourselves because the decoder of older faster-whisper versions calls av.open(..., metadata_errors=...),
    which PyAV 14 and newer no longer accept ("TypeError: open() got an unexpected keyword argument").
    """
    import av
    import numpy as np

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=rate)
    chunks = []

    def add(out):
        for f in out if isinstance(out, list) else ([out] if out is not None else []):
            chunks.append(f.to_ndarray())

    with av.open(str(path), mode="r") as container:
        frames = container.decode(audio=0)
        while True:
            try:
                frame = next(frames)
            except StopIteration:
                break
            except av.error.InvalidDataError:    # a broken frame (can happen at the end of a browser recording)
                continue
            frame.pts = None
            add(resampler.resample(frame))
        add(resampler.resample(None))            # rest in the resampler
    if not chunks:
        raise ValueError("no sound in the recording")
    return np.concatenate(chunks, axis=1).reshape(-1).astype(np.float32) / 32768.0


class Transcriber:
    """Loads the Whisper model once (first call) and turns audio files into requests."""

    def __init__(self, model=DEFAULT_MODEL, device=DEFAULT_DEVICE, compute_type=None):
        self.model_name, self.device = model, device
        self.compute_type = compute_type or ("float16" if device == "cuda" else "int8")
        self._model = None

    def load(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                raise RuntimeError("Speech input needs faster-whisper:  python3 -m pip install --user "
                                   "--break-system-packages faster-whisper   (SETUP.md, step 10)")
            self._model = WhisperModel(self.model_name, device=self.device, compute_type=self.compute_type)
        return self._model

    def transcribe(self, path, world=None):
        t0 = time.time()
        model = self.load()
        loaded = time.time()
        try:
            audio = decode(path)
        except ImportError:                      # no PyAV (only with the stand-in in tests/mocks): give the file
            audio = str(path)
        segments, info = model.transcribe(audio, language="en", beam_size=5, vad_filter=True,
                                          initial_prompt=vocabulary(world) if world else None)
        raw = " ".join(s.text.strip() for s in segments).strip()
        return {"text": normalize(raw), "raw": raw, "audio_s": round(info.duration, 2),
                "seconds": round(time.time() - loaded, 2), "load_s": round(loaded - t0, 2),
                "model": f"whisper-{self.model_name} ({self.device})"}


def main():
    ap = argparse.ArgumentParser(description="Spoken request -> text request (local Whisper).")
    ap.add_argument("audio", nargs="?")
    ap.add_argument("--world", default=str(HERE / "world.json"))
    ap.add_argument("--model", default=DEFAULT_MODEL, help="tiny, base, small (default), medium; larger = better and slower")
    ap.add_argument("--device", default=DEFAULT_DEVICE, help="cpu (default) or cuda")
    ap.add_argument("--download", action="store_true", help="only download the model")
    ap.add_argument("--json", action="store_true", help="print all fields as JSON")
    args = ap.parse_args()
    tr = Transcriber(args.model, args.device)
    if args.download:
        try:
            tr.load()
        except RuntimeError as e:
            sys.exit(str(e))
        print(f"Whisper model '{args.model}' is ready.")
        return
    if not args.audio:
        ap.error("give an audio file, or --download")
    world = json.loads(Path(args.world).read_text())
    try:
        r = tr.transcribe(args.audio, world)
    except RuntimeError as e:
        sys.exit(str(e))
    print(json.dumps(r, indent=1) if args.json else r["text"])


if __name__ == "__main__":
    main()
