# Speech input (Task 6)

The dispatcher can speak the request instead of typing it. The speech is turned into text on this computer, the
text is planned right away and shown to the dispatcher, and from there the pipeline is the same as for a typed
request.

```
 microphone ─► Whisper (local) ─► text (shown in the request box) ─► LLM ─► validators ─► …
```

## Design

| Part | Choice | Why |
|---|---|---|
| Recogniser | Whisper (Radford et al., 2023) through `faster-whisper`, model `small` | Runs locally (no audio leaves the computer), robust to accents, no training needed |
| Where it runs | CPU by default (int8); GPU with `TOPIC11_WHISPER_DEVICE=cuda` | On a 4–6 GB graphics card the language model needs the memory; `small` on the CPU takes a few seconds for a short request |
| Language | English (`language="en"`) | The test sets are in English; it avoids a wrong language guess on short clips |
| Vocabulary hint | The world's drone names, places, parcels and objects as Whisper's *initial prompt* | Names like *cf233*, *depot B* or *landing pad* are rare words; the hint makes them likely |
| Drone names | "C.F. 233", "CF-233", "see eff two three three", "CF two thirty-three" → `cf233` (`speech.normalize`) | The validators know only `cf233`; anything else would be an unknown drone |
| After the recording | The text is planned at once and shown in the request box | Speaking is the whole request, as a dispatcher would expect; a misheard request can still only lead to a refusal or a validated mission, and the plan is only previewed until **Fly** is clicked |
| Recording in the browser | `MediaRecorder` (WebM/Opus), at most 30 s; decoded with PyAV (`speech.decode`) | No extra audio software; the panel window already has the microphone |

Everything else is unchanged: a misheard request can only lead to a refusal or to a mission that passes the same
validators and the same 4D compiler as a typed one.

## Using it

- **Panel, Mission tab:** **Speak** → say the request → **Stop**. The mission is planned right away; the text goes
  into the box and, with the time Whisper needed, next to the button.
- **Command line:** `python3 pipeline/run_pipeline.py --audio request.webm` (all other options as for text);
  `python3 pipeline/speech.py request.webm` only prints the text. The end-to-end latency then starts with the
  recording.

## Evaluation (RQ1: is the mission what was meant, also when spoken?)

1. **Record** in the panel, Speech tab: each speaker reads the requests of a test set (World 1: 25 requests), one
   take per request. Files: `pipeline/speech/<set>/<speaker>/<NN>.webm`, not committed.
2. **Evaluate:** `cd pipeline && python3 speech_eval.py --set v1` (Ollama running). Per speaker it
   - transcribes every recording and measures the **word error rate** against the typed request,
   - writes the same test lines twice, once typed and once as heard (`commands_typed.txt`, `commands_spoken.txt`),
   - runs `run_eval.py` on both in the same session (tags `typed-v1-<speaker>`, `spoken-v1-<speaker>`), so the
     comparison is paired,
   - writes `pipeline/results/speech_v1.md`: word error rate per speaker, correct missions typed vs. spoken
     (validators, ≤ 3 rounds), and every request with what Whisper heard.

**Word error rate** = (substituted + left-out + added words) / words of the typed request. Case, punctuation and
"three" vs. "3" are not counted as errors, and drone names are normalised first, so the rate counts real
recognition errors. A word error rate above 0 does not always change the mission ("take" vs. "bring"); the
paired comparison shows when it does.

## Tests without a microphone or Whisper

`tests/mocks/faster_whisper/` is a stand-in that always "hears" the same sentence. With
`PYTHONPATH=tests/mocks python3 ui/panel.py` the Speak button, the Speech tab and `speech_eval.py` can be tried
on any computer. The normalisation and the word error rate are plain Python and need no model:
`python3 -c "import sys; sys.path.insert(0, 'pipeline'); import speech; print(speech.normalize('use C.F. 233'))"`.
