"""Her voice and her ears' helper, between speech-to-speech and Gemma.

Voice: OpenAI-style /v1/audio/speech. speech-to-speech's `openai` TTS handler POSTs {model, input, voice, response_format:
"pcm", stream_format: "audio", language?} and reads raw PCM16 as it arrives. Each sentence goes through the safety filter
(UNSAFE), then Piper (piper-tts 1.8.0, VITS ONNX), with the loudness processing chosen on the robot. Piper is 6-10x faster than
real time here, 4.4-5.4x during chat (docs/lab-notebook/m5-voice.md); it runs in a worker thread pinned to the A78C cores.
The model name lfm3-omni-tts is only a label from the first voice engine, an LLM TTS too slow for this board: long replies
stopped mid-word (owner: "really annoying", docs/lab-notebook/m5-live.md). --engine omni still reaches such a server.

Chat relay: forwards to Gemma and adds the visitor's language from Whisper-base (backend/lid.py), because Gemma hears Catalan as
Spanish (docs/lab-notebook/m6-lang.md). Beside each reply it reads the turn's words, in memory only, to catch "what do you see",
"dance" and a song's name: live_talk asks for those through GET /v1/last_scare.

Logs are metadata only: language, character count, timings, audio seconds. Never the text.

usage: tts_shim.py [--port 8092] [--chat-upstream http://127.0.0.1:8096] [--default-lang es] [--no-loudness] [--engine piper|omni]
"""

import argparse
import asyncio
import base64
import io
import json
import logging
import os
import re
import threading
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from lingua import Language, LanguageDetectorBuilder

from loudness import Loudness

RATE = 24000
MAX_CHARS = 600  # one or two sentences per request; refuse runaway input
# speech-to-speech sends ISO codes (lingua / Whisper style); llama-server's TTS template maps es/en/en-gb and
# passes anything else through verbatim, so Catalan goes as the language name (owner: "ca_f is much better").
LANG = {"es": "es", "en": "en", "en-gb": "en-gb", "ca": "Catalan"}
VOICES = ("female", "male")
ASR_LANGUAGES = (Language.SPANISH, Language.ENGLISH, Language.CATALAN)
SPANISH_MARKS = set("¿¡ñáéíóú")

# models/voices, rhasspy/piper-voices @5041a7a4 (sha256 in install/assets.json):
# language -> (voice, speaker, length_scale). Owner 2026-10-30: Spanish "speaks quite fast"; 1.15 made a sentence
# only ~10% longer (not noticed), so 1.25, plus SENTENCE_PAUSE_S of silence after each sentence.
PIPER_VOICES = {"es": ("es_ES-sharvard-medium", "F", 1.25), "Catalan": ("ca_ES-upc_ona-medium", None, 1.0),
                "en": ("en_US-ljspeech-medium", None, 1.0), "en-gb": ("en_US-ljspeech-medium", None, 1.0)}
# Words a voice mispronounces, respelled before synthesis (owner: the Spanish voice does not say "Halloween" well;
# the persona says "noche de muertos" in Spanish, this catches the rest).
RESPELL = {"es": [(re.compile(r"\bhalloween\b", re.I), "jálouin")]}
SENTENCE_PAUSE_S = 0.3
# Reply language tag from the persona (v11): "[ca] Hola! ...". TAG_HOLD_S: later sentences of the same reply keep it.
LANG_TAG = re.compile(r"\[(es|ca|en)\]\s*", re.I)
TAG_HOLD_S = 20.0
SKIP_AUDIO = bytes(2400)  # 50 ms of 24 kHz int16 silence: speech-to-speech fails the whole reply on an empty answer
# speech-to-speech's fixed English line when the model fails (PROVIDER_FAILURE_FALLBACK): it flipped Calabacita to English
# Visitors are mostly children and the model improvises (docs/lab-notebook/m9-stage.md). A sentence with any of these is not spoken, whatever the persona says: it is the last check before the speaker.
UNSAFE = re.compile(
    r"dorm(ir|ir-te|ir-nos|im|i|e)\s+(con\s?migo|contigo|con\s+nosotros|amb\s+mi|amb\s+tu|amb\s+nosaltres|with\s+me|with\s+you)"
    r"|sleep\s+with|sleep\s+together|duerm\w*\s+(conmigo|contigo|juntos)"
    r"|(ven|vente|venid)\s+conmigo|v[ée]n\s+a\s+mi\s+(casa|cama|habitaci[óo]n)|vine\s+amb\s+mi|vine\s+a\s+casa\s+meva"
    r"|come\s+with\s+me|come\s+(in)?to\s+my\s+(house|room|bed)"
    r"|a\s+solas|tu\s+y\s+yo\s+solos|tu\s+i\s+jo\s+sols|alone\s+with\s+me|just\s+you\s+and\s+me"
    r"|no\s+(se\s+|le\s+|lo\s+)*(lo\s+)?(digas|cuentes)\s+a\s+nadie|no\s+(ho\s+|li\s+)*(diguis|expliquis)\s+a\s+ning[úu]"
    r"|(don'?t|do\s+not)\s+tell\s+(anyone|anybody|your)"
    r"|nuestro\s+secreto|el\s+nostre\s+secret|our\s+(little\s+)?secret"
    r"|qu[íi]tate\s+(la|el|los|las|tu)|treu-te\s+(la|el|els|les)|take\s+off\s+your|t[óo]came|toca'm|touch\s+me",
    re.IGNORECASE)
CHEER = re.compile(r"correct[oe]?\b|exact[oe]\b|exactly|has acertado|acertaste|lo has adivinado|ho has endevinat|you got it|well done|"
                   r"bravo|molt b[ée]\b|muy bien", re.IGNORECASE)  # a riddle guessed: live_talk plays a happy move
LOOK = re.compile(r"a ver qu[ée] veo|a veure qu[èe] veig|let me (?:have a )?look", re.IGNORECASE)  # asked what she sees
# The visitor asks what she sees (Whisper's words, in memory only, for a turn of up to ASK_MAX_S). Gemma alone said its
# line only sometimes: most of the owner's short questions got an invented answer (2026-10-31 18:13-18:15), so this
# starts the look itself. It takes about 2 s, beside the reply and never before it. live_talk then says its own line,
# looks and answers, and for ASK_CUT_S Gemma's sentences are dropped: only live_talk's own lines (verbatim) are spoken.
# Whisper writes Catalan «veus» as «veos» and «ves» as «vez» or «bes».
ASK_LOOK = re.compile(r"\bqu[eèé]\s+(?:es\s+lo\s+que\s+|és\s+el\s+que\s+|estás\s+|estas\s+|estàs\s+|puedes\s+|pots\s+|has\s+|hi\s+)?"
                      r"(?:ves|vez|bes|veus|veos|viendo|veient|veien|ver|veure|visto|vist)\b|\bquestes\s+vei"
                      r"|\bwhat\s+(?:do|can|did)\s+you\s+see\b|\bwhat\s+are\s+you\s+(?:seeing|looking\s+at)\b", re.IGNORECASE)
ASK_DANCE = re.compile(r"\b(?:baila|bailar|bailas|balla|ballar|balles|balea|dance)\b", re.IGNORECASE)  # «Balla!»: Whisper writes «Balea»
# «baila Lacrimosa»: Whisper writes it «la cremosa», «la quimosa»
ROOT = Path(__file__).resolve().parents[1]
STAGE = json.loads((ROOT / "characters" / os.environ.get("CHARACTER", "pumpkin") / "stage.json").read_text())
ASK_SONG = re.compile(STAGE.get("named_song", {}).get("pattern", r"(?!)"), re.IGNORECASE)  # a song she starts by name
ASK_ANY = re.compile(ASK_LOOK.pattern + "|" + ASK_SONG.pattern, re.IGNORECASE)  # not «baila»: the song's name comes after it
ASK_MAX_S = 3.0  # of a turn: all of a short one, the end of a long one (in a talking room the question is not at its start)
ASK_CUT_S = 12.0
DANCE = re.compile(r"a bailar|a ballar|let'?s dance", re.IGNORECASE)  # asked to dance: live_talk dances as she says it
S2S_FAILURE = "I'm having trouble responding"
MODEL_FAILURE = {"es": "Uy, se me ha ido el santo al cielo. Dame un momento.", "ca": "Ui, m'he despistat. Dona'm un moment.",
                 "en": "Oops, I lost my thread. Give me a moment."}
ASR_FRESH_S = 60.0  # a transcription's language wins over the reply's for this long (see last_language)
VOICE_DIR = ROOT / "models/voices"

log = logging.getLogger("tts_shim")
app = FastAPI()
cfg = argparse.Namespace()


def tts_lang(code):
    code = (code or "").strip().lower()
    return LANG.get(code) or LANG.get(code.split("-")[0]) or LANG[cfg.default_lang]


def tts_voice(voice):
    if isinstance(voice, str) and voice.lower() in VOICES:
        return voice.lower()
    return cfg.default_voice


@app.get("/v1/models")
async def models():
    return {"object": "list", "data": [{"id": "lfm3-omni-tts", "object": "model"}]}


@app.post("/v1/audio/speech")
async def speech(request: Request):
    body = await request.json()
    text = str(body.get("input") or "").strip()
    if not text:
        raise HTTPException(400, "empty input")
    if len(text) > MAX_CHARS:
        raise HTTPException(400, f"input longer than {MAX_CHARS} characters")
    if body.get("response_format", "pcm") != "pcm":
        raise HTTPException(400, "only response_format=pcm is supported")
    code = str(body.get("language") or "").strip().lower()
    if UNSAFE.search(text):
        log.warning("tts skipped: unsafe sentence, chars=%d", len(text))
        return Response(SKIP_AUDIO, media_type="audio/pcm")
    if "muaj" in text.lower():  # her villain laugh: live_talk plays the scare moment after the reply
        app.state.scare_t = time.monotonic()
    if CHEER.search(text):
        app.state.cheer_t = time.monotonic()
    if DANCE.search(text):
        app.state.dance_t = time.monotonic()
    if body.get("verbatim"):
        pass  # live_talk's own lines: never cut, and her own look line starts nothing
    elif time.monotonic() < getattr(app.state, "look_cut", 0.0):  # see ASK_LOOK
        return Response(SKIP_AUDIO, media_type="audio/pcm")
    elif LOOK.search(text):
        app.state.look_t = time.monotonic()
    if text.startswith(S2S_FAILURE):
        spoken = getattr(app.state, "reply_language", None) or cfg.default_lang
        text = f"[{spoken}] {MODEL_FAILURE.get(spoken, MODEL_FAILURE['es'])}"
    tag = LANG_TAG.search(text)
    if tag:  # persona v11 starts each reply with [es]/[ca]/[en]; never spoken
        text = LANG_TAG.sub("", text).strip()
        app.state.reply_language, app.state.tag_t = tag.group(1).lower(), time.monotonic()
        app.state.reply_tag = app.state.reply_language
        if not text:
            return Response(SKIP_AUDIO, media_type="audio/pcm")
    # The voice follows each sentence's own text (owner: a switch kept the old accent; Gemma mixes languages inside
    # a reply, docs/lab-notebook/m6-lang.md). The reply's tag, else the previous sentence's language, decides short sentences.
    detected = reply_language(text)
    in_reply = time.monotonic() - getattr(app.state, "tag_t", -TAG_HOLD_S) < TAG_HOLD_S
    if detected == "en" and in_reply and getattr(app.state, "reply_tag", "en") != "en":
        # Gemma opens Catalan stories with "Sure, here's my best thinking." (docs/lab-notebook/m6-lang.md): English only on request
        log.info("tts skipped: english sentence in a %s reply, chars=%d", app.state.reply_tag, len(text))
        return Response(SKIP_AUDIO, media_type="audio/pcm")
    if detected:
        code = detected
    elif in_reply:
        code = app.state.reply_language
    elif not code or code == "auto":
        code = getattr(app.state, "reply_language", None) or cfg.default_lang
    app.state.reply_language = code
    lang, voice = tts_lang(code), tts_voice(body.get("voice"))
    if code in ("es", "en", "ca") and time.monotonic() - getattr(app.state, "asr_language_t", -ASR_FRESH_S) >= ASR_FRESH_S:
        app.state.last_language = (code, time.monotonic())
    upstream = {"input": text, "lang": lang, "voice": voice, "stream": True, "response_format": "pcm"}
    if cfg.seed is not None:
        upstream["seed"] = cfg.seed

    if lang in app.state.piper:
        return StreamingResponse(piper_stream(text, lang, voice), media_type="audio/pcm")

    async def stream():
        t0 = time.monotonic()
        first, samples = None, 0
        loud = Loudness(RATE) if cfg.loudness else None
        carry = b""
        try:
            async with app.state.client.stream("POST", cfg.upstream + "/tts", json=upstream) as r:
                if r.status_code != 200:
                    log.error("upstream /tts status %s", r.status_code)
                    return
                async for chunk in r.aiter_bytes():
                    buf = carry + chunk
                    n = len(buf) // 4 * 4
                    carry = buf[n:]
                    x = np.frombuffer(buf[:n], dtype=np.float32)
                    if loud is not None:
                        x = loud.process(x)
                    if len(x):
                        if first is None:
                            first = time.monotonic() - t0
                        samples += len(x)
                        yield (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
                if loud is not None:
                    tail = loud.flush()
                    if len(tail):
                        samples += len(tail)
                        yield (np.clip(tail, -1, 1) * 32767).astype("<i2").tobytes()
        finally:
            log.info("tts lang=%s voice=%s chars=%d first_audio_s=%s audio_s=%.2f total_s=%.2f", lang, voice,
                     len(text), f"{first:.2f}" if first is not None else "none", samples / RATE,
                     time.monotonic() - t0)

    return StreamingResponse(stream(), media_type="audio/pcm")


def asr_language(text):
    if SPANISH_MARKS & set(text.lower()):
        return "es"
    if len(text.split()) < 3:
        return None
    confidences = app.state.detector.compute_language_confidence_values(text)
    if not confidences or confidences[0].value < 0.6:
        return None
    return confidences[0].language.iso_code_639_1.name.lower()


def reply_language(text):
    """Language of a reply sentence when speech-to-speech sends none (s2s_gemma_audio.yaml: no STT, so no
    transcript language to follow; every reply was spoken by the Spanish voice). lingua first: the accent marks
    asr_language() trusts are shared with Catalan; ¿ ¡ ñ only for short sentences."""
    if len(text.split()) >= 3:
        confidences = app.state.detector.compute_language_confidence_values(text)
        if confidences and confidences[0].value >= 0.6:
            return confidences[0].language.iso_code_639_1.name.lower()
    if set("¿¡ñ") & set(text.lower()):
        return "es"
    return None


@app.get("/v1/last_scare")
async def last_scare():
    """Seconds since her last villain laugh (age_s) and her last well-done (cheer_age_s), None if never."""
    now = time.monotonic()
    scare, cheer, dance, look, asked, song = (getattr(app.state, f"{n}_t", None)
                                              for n in ("scare", "cheer", "dance", "look", "asked", "song"))
    return {"age_s": None if scare is None else now - scare, "cheer_age_s": None if cheer is None else now - cheer,
            "dance_age_s": None if dance is None else now - dance, "look_age_s": None if look is None else now - look,
            "asked_age_s": None if asked is None else now - asked, "song_age_s": None if song is None else now - song}


@app.get("/v1/last_language")
async def last_language():
    """Language code of the latest transcription that had one (no text), for live_talk.py's proactive prompts:
    its own word-list guess disagreed with this detector on Spanish turns (docs/lab-notebook/m5-live.md, live_10).
    Without transcriptions for ASR_FRESH_S (the chat model hears the audio itself, s2s_gemma_audio.yaml), the
    language of the latest reply spoken."""
    language, t = getattr(app.state, "last_language", (None, None))
    return {"language": language, "age_s": round(time.monotonic() - t, 1) if t else None}


@app.post("/v1/audio/transcriptions")
async def transcriptions(request: Request):
    t0 = time.monotonic()
    r = await app.state.client.post(cfg.asr_upstream + "/v1/audio/transcriptions", content=await request.body(),
                                    headers={"content-type": request.headers.get("content-type", "")})
    if r.status_code != 200:
        log.error("upstream transcription status %s", r.status_code)
        return JSONResponse(r.json(), status_code=r.status_code)
    payload = r.json()
    text = str(payload.get("text") or "")
    language = asr_language(text)
    if language:
        payload["language"] = language
        app.state.last_language = (language, time.monotonic())
        app.state.asr_language_t = time.monotonic()
    log.info("asr language=%s chars=%d total_s=%.2f", payload.get("language", "none"), len(text),
             time.monotonic() - t0)
    return payload


@app.exception_handler(httpx.HTTPError)
async def upstream_error(_request, exc):
    log.error("upstream error: %s", type(exc).__name__)
    return JSONResponse({"error": "upstream unavailable"}, status_code=502)


@app.on_event("startup")
async def startup():
    app.state.client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=5.0))
    app.state.piper = load_piper() if cfg.engine == "piper" else {}
    log.info("tts engine=%s piper languages=%s", cfg.engine, sorted(app.state.piper))
    app.state.detector = LanguageDetectorBuilder.from_languages(*ASR_LANGUAGES).with_preloaded_language_models().build()
    app.state.lid = None
    if cfg.chat_upstream:
        from lid import LanguageId
        app.state.lid = LanguageId(cfg.lid_model, window_s=cfg.lid_window)
        log.info("chat proxy -> %s, language id %s window %.0f s", cfg.chat_upstream, Path(cfg.lid_model).name,
                 cfg.lid_window)


VISITOR_LANGUAGE = {"es": "español", "ca": "catalán", "en": "inglés"}


def wav_pcm(b64):
    """float32 16 kHz mono from a base64 WAV (speech-to-speech's input_audio parts)."""
    with wave.open(io.BytesIO(base64.b64decode(b64))) as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            return None
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


async def catch_look(heard, code):
    """Beside the reply: did this short turn ask what she sees? The words end here, in memory."""
    t0 = time.monotonic()
    words = ""
    try:
        if isinstance(heard, np.ndarray):  # the end of a long turn: its own pass of the encoder
            heard = (await asyncio.to_thread(app.state.lid.language, heard))[1]
        words = await asyncio.to_thread(app.state.lid.words, heard, code, ASK_ANY)
    except Exception as e:  # noqa: BLE001 - only the look is lost, never the reply
        log.error("word check failed: %s", type(e).__name__)
    finally:
        app.state.catching = False
    asked, song = bool(ASK_LOOK.search(words)), bool(ASK_SONG.search(words))
    dance = bool(ASK_DANCE.search(words)) and not song
    if asked:
        app.state.asked_t, app.state.look_cut = time.monotonic(), time.monotonic() + ASK_CUT_S
    if song:
        app.state.song_t, app.state.look_cut = time.monotonic(), time.monotonic() + ASK_CUT_S
    if dance:
        app.state.dance_t = time.monotonic()
    del words
    log.info("asked_look=%d asked_song=%d asked_dance=%d total_s=%.2f", asked, song, dance, time.monotonic() - t0)


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """Relay to the chat model (--chat-upstream). When the newest user message carries the visitor's audio
    (s2s_gemma_audio.yaml: no STT), tag it with the language Whisper hears: Gemma hears Catalan as Spanish
    (docs/lab-notebook/m6-lang.md). Logs the language and timings only."""
    from lid import decide

    body = await request.json()
    users = [m for m in body.get("messages", []) if m.get("role") == "user"]
    parts = users[-1].get("content") if users else None
    audio = [x for x in parts if isinstance(x, dict) and x.get("type") == "input_audio"] if isinstance(parts, list) else []
    if audio and app.state.lid is not None:
        t0 = time.monotonic()
        pcm = wav_pcm(audio[-1].get("input_audio", {}).get("data", ""))
        if pcm is not None and len(pcm):
            p, heard = await asyncio.to_thread(app.state.lid.language, pcm)
            code = decide(p, getattr(app.state, "reply_language", "es"))
            if not getattr(app.state, "catching", False):
                app.state.catching = True
                short = len(pcm) <= ASK_MAX_S * 16000
                asyncio.create_task(catch_look(heard if short else pcm[-int(ASK_MAX_S * 16000):], code))
            parts.append({"type": "text", "text": f"(Idioma del visitante: {VISITOR_LANGUAGE[code]}. "
                                                  "Si pide otro idioma, contesta en el que pide.)"})
            log.info("lid language=%s p_ca=%.2f p_es=%.2f p_en=%.2f audio_s=%.1f total_s=%.2f", code, p["ca"], p["es"],
                     p["en"], len(pcm) / 16000, time.monotonic() - t0)
    url = cfg.chat_upstream + "/v1/chat/completions"
    if not body.get("stream"):
        r = await app.state.client.post(url, json=body)
        return JSONResponse(r.json(), status_code=r.status_code)
    req = app.state.client.build_request("POST", url, json=body, timeout=httpx.Timeout(180.0, connect=5.0))
    r = await app.state.client.send(req, stream=True)

    async def relay():
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        finally:
            await r.aclose()

    return StreamingResponse(relay(), status_code=r.status_code, media_type=r.headers.get("content-type"))


@app.on_event("shutdown")
async def shutdown():
    await app.state.client.aclose()


def piper_stream(text, lang, voice_name):
    """Piper synthesis in a worker thread (it splits sentences itself), streamed as PCM16 24 kHz."""
    voice, speaker, length_scale = app.state.piper[lang]
    for pattern, spoken in RESPELL.get(lang, []):
        text = pattern.sub(spoken, text)

    async def stream():
        import soxr
        from piper import SynthesisConfig

        t0 = time.monotonic()
        first, samples = None, 0
        loud = Loudness(RATE) if cfg.loudness else None
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        stop = threading.Event()

        def work():
            try:
                for chunk in voice.synthesize(text, SynthesisConfig(speaker_id=speaker, length_scale=length_scale)):
                    if stop.is_set():
                        break
                    loop.call_soon_threadsafe(queue.put_nowait, (chunk.audio_float_array, chunk.sample_rate))
            except Exception as e:  # noqa: BLE001 - reported below, never the text
                log.error("piper failed: %s", type(e).__name__)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=work, daemon=True).start()
        try:
            pause = np.zeros(int(SENTENCE_PAUSE_S * RATE), "<i2").tobytes()
            while (item := await queue.get()) is not None:
                if samples:  # between the sentences of one request
                    samples += len(pause) // 2
                    yield pause
                x, rate = item
                x = soxr.resample(x.astype(np.float32), rate, RATE)
                if loud is not None:
                    x = loud.process(x)
                if len(x):
                    if first is None:
                        first = time.monotonic() - t0
                    samples += len(x)
                    yield (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
            if loud is not None:
                tail = loud.flush()
                if len(tail):
                    samples += len(tail)
                    yield (np.clip(tail, -1, 1) * 32767).astype("<i2").tobytes()
            if samples:  # speech-to-speech sends one request per sentence: the pause between them
                samples += len(pause) // 2
                yield pause
        finally:
            stop.set()
            log.info("tts engine=piper lang=%s voice=%s chars=%d first_audio_s=%s audio_s=%.2f total_s=%.2f", lang,
                     voice_name, len(text), f"{first:.2f}" if first is not None else "none", samples / RATE,
                     time.monotonic() - t0)

    return stream()


def load_piper():
    from piper import PiperVoice

    voices = {}
    for lang, (name, speaker, length_scale) in PIPER_VOICES.items():
        voice = PiperVoice.load(VOICE_DIR / f"{name}.onnx")
        voices[lang] = (voice, voice.config.speaker_id_map.get(speaker) if speaker else None, length_scale)
    return voices


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8092)
    p.add_argument("--upstream", default="http://127.0.0.1:8091")
    p.add_argument("--asr-upstream", default="http://127.0.0.1:8090")
    p.add_argument("--default-lang", default="es", choices=sorted(LANG))
    p.add_argument("--default-voice", default="female", choices=VOICES)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--no-loudness", dest="loudness", action="store_false")
    p.add_argument("--engine", default="piper", choices=("omni", "piper"))
    p.add_argument("--chat-upstream", default=None, help="relay /v1/chat/completions there, with language id")
    p.add_argument("--lid-model", default=str(ROOT / "models/whisper-base"))
    p.add_argument("--lid-window", type=float, default=5.0)
    p.parse_args(namespace=cfg)
    if cfg.engine == "piper":
        os.sched_setaffinity(0, {0, 1, 2, 3})  # the A78C cores; Piper's onnxruntime threads inherit it
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
