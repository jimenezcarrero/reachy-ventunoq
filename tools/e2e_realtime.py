"""End-to-end check of the local realtime backend with the app's own client library (openai realtime SDK).

Streams a 16 kHz mono WAV (synthetic question) in 20 ms chunks at real-time pace, then silence, using the same
session shape as reachy_mini_conversation_app.huggingface_realtime (native-rate PCM, server VAD). Prints one JSON
line per turn with event timings (monotonic, seconds from the end of the question audio), the transcript and the
reply text (synthetic inputs only), the tool calls, and the reply audio length. Optionally writes the reply audio
(16 kHz int16). SESSION is a text file with the instructions, or the JSON printed by app_session.py (instructions,
tools, greeting). --greet first sends the greeting prompt as the app does at session start and times its reply
(seconds from sending it) as a separate line.

--chain sends all WAVs as consecutive turns of one session (history test) instead of one session per WAV.

usage: e2e_realtime.py URL SESSION WAV [WAV ...] [--greet] [--chain] [--out DIR]
"""

import argparse
import asyncio
import base64
import json
import time
import wave
from pathlib import Path

import numpy as np
from openai import AsyncOpenAI
from websockets.exceptions import ConnectionClosedError

RATE = 16000
CHUNK = RATE // 50  # 20 ms


def read_wav(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


async def receive(conn, events, reply_audio, texts, calls):
    async for ev in conn:
        now = time.monotonic()
        key = ev.type
        if key == "response.output_audio.delta":
            reply_audio.append(np.frombuffer(base64.b64decode(ev.delta), np.int16))
            key = "first_audio"
        if key not in events:
            events[key] = now
        if ev.type == "conversation.item.input_audio_transcription.completed":
            texts["transcript"] = ev.transcript
        elif ev.type == "response.output_audio_transcript.delta":
            texts["reply"] += ev.delta
        elif ev.type == "response.function_call_arguments.done":
            calls.append({"name": getattr(ev, "name", None), "arguments": ev.arguments, "t": now})
        elif ev.type == "error":
            events.setdefault("error_detail", getattr(ev.error, "message", str(ev.error)))
        elif ev.type == "response.done":
            return


def summary(events, t0, texts, calls, reply_audio, key):
    audio = np.concatenate(reply_audio) if reply_audio else np.zeros(0, np.int16)
    rel = {k: round(v - t0, 2) for k, v in events.items() if isinstance(v, float)}
    if "error_detail" in events:
        rel["error_detail"] = events["error_detail"]
    return {key: rel, **texts, "tool_calls": [{**c, "t": round(c["t"] - t0, 2)} for c in calls],
            "reply_audio_s": round(len(audio) / RATE, 2)}, audio


async def greet(conn, prompt, timeout_s=40.0):
    events, reply_audio, texts, calls = {}, [], {"reply": ""}, []
    t0 = time.monotonic()
    await conn.conversation.item.create(
        item={"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}]})
    await conn.response.create()
    try:
        await asyncio.wait_for(receive(conn, events, reply_audio, texts, calls), timeout_s)
    except asyncio.TimeoutError:
        events["timeout"] = time.monotonic()
    return summary(events, t0, texts, calls, reply_audio, "t_from_greeting_sent_s")


async def turn(conn, pcm, silence_s=2.0, timeout_s=40.0):
    events, reply_audio, texts, calls = {}, [], {"transcript": "", "reply": ""}, []
    t_end = None

    async def sender():
        nonlocal t_end
        t0 = time.monotonic()
        for i in range(0, len(pcm), CHUNK):
            await conn.input_audio_buffer.append(audio=base64.b64encode(pcm[i:i + CHUNK].tobytes()).decode())
            await asyncio.sleep(max(0.0, t0 + (i + CHUNK) / RATE - time.monotonic()))
        t_end = time.monotonic()
        zero = np.zeros(CHUNK, np.int16).tobytes()
        for k in range(int(silence_s * 50)):
            await conn.input_audio_buffer.append(audio=base64.b64encode(zero).decode())
            await asyncio.sleep(max(0.0, t_end + (k + 1) * 0.02 - time.monotonic()))

    send = asyncio.create_task(sender())
    try:
        await asyncio.wait_for(receive(conn, events, reply_audio, texts, calls), timeout_s)
    except asyncio.TimeoutError:
        events["timeout"] = time.monotonic()
    except BaseException:
        send.cancel()
        raise
    await send
    return summary(events, t_end, texts, calls, reply_audio, "t_from_question_end_s")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("session")
    p.add_argument("wavs", nargs="+")
    p.add_argument("--greet", action="store_true")
    p.add_argument("--out")
    p.add_argument("--chain", action="store_true")
    a = p.parse_args()
    http = a.url.replace("ws://", "http://").removesuffix("/realtime")
    client = AsyncOpenAI(base_url=http, websocket_base_url=a.url.removesuffix("/realtime"), api_key="local")
    text = Path(a.session).read_text()
    session = json.loads(text) if a.session.endswith(".json") else {"instructions": text}
    for wavs in ([a.wavs] if a.chain else [[w] for w in a.wavs]):
        t_reject, tries = None, 0
        while True:  # the single session slot frees a moment after the previous client closes
            try:
                results = await run_session(client, session, wavs, a.greet)
                break
            except ConnectionClosedError as e:
                tries += 1
                t_reject = t_reject or time.monotonic()
                if e.rcvd is None or e.rcvd.code != 1008 or time.monotonic() - t_reject > 30:
                    raise
                await asyncio.sleep(0.25)
        for (kind, (res, audio)), wav in zip(results, ([None] if a.greet else []) + wavs):
            res["wav"] = Path(wav).name if wav else None
            res["kind"] = kind
            res["slot_retries"] = tries  # session time is not included: retries happen only on a 1008 rejection
            print(json.dumps(res, ensure_ascii=False), flush=True)
            if a.out and len(audio):
                with wave.open(str(Path(a.out) / f"reply_{kind}_{Path(wav).stem if wav else kind}.wav"), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(audio.tobytes())


async def run_session(client, session, wavs, with_greeting):
    async with client.realtime.connect(model="local") as conn:  # one session per visitor
        update = {
            "type": "realtime", "instructions": session["instructions"],
            "audio": {"input": {"format": {"type": "audio/pcm", "rate": None},
                                "transcription": {"model": "gpt-4o-transcribe"},
                                "turn_detection": {"type": "server_vad", "interrupt_response": True}},
                      "output": {"format": {"type": "audio/pcm", "rate": None}}},
        }
        if session.get("tools"):
            update.update(tools=session["tools"], tool_choice="auto")
        await conn.session.update(session=update)
        results = []
        if with_greeting:
            results.append(("greeting", await greet(conn, session["greeting"])))
        for wav in wavs:
            results.append(("question", await turn(conn, read_wav(wav))))
        return results


if __name__ == "__main__":
    asyncio.run(main())
