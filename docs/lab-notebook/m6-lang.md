# M6 language control with Gemma hearing the audio, 2026-10-30 — simulated (synthetic speech through the real stack)

Owner after live_17: "difficult to control the language", "it tends to respond in English when I change from
Spanish to Catalan", and the voice kept the old accent after a switch. Wanted: change completely when asked and when
someone speaks another language; tomorrow mostly Spanish and Catalan.

Test: one session of 10 synthetic questions (m6-models.md, Piper voices) through ws://:8765 with
tools/e2e_realtime.py --chain; expected reply language es ca ca es ca en es ca en ca (es9 "Ahora háblame en español",
es10 "¿Me hablas en inglés?" asked in Spanish, ca5 "Parla en català"). tools/lang_switch_score.py: reply [xx] tag
and lingua on the reply text.

| step | reply language right | tag right |
|---|---|---|
| persona v10 (no tag) | 5/10 (all 5 Catalan answered in Spanish, even "Parla en català") | - |
| v11: language rule + [es]/[ca]/[en] tag + ca/en examples | 7/10, 7/10 | 7, 7 |
| v11b: + more Catalan examples, reminder at the end | 7/10, 7/10 (same 3 Catalan misses) | 7, 7 |
| v11c: + Whisper-base language id in the shim's chat relay, "(Idioma del visitante: X.)" | 7/10, 9/10 | 9, 9 |
| + "if they ask for another language, use it"; voice per sentence from its text | **9/10, 9/10** (all Spanish and Catalan right) | 9, 9 |

Cause: Gemma hears Catalan as Spanish. Asked "which language is this audio", it said Spanish for all 4 Catalan
questions and transcribed "Hola! Com et dius?" as "Hola, ¿cómo te llamas?".

Language id (tools/lid_check.py, backend/lid.py; 27 synthetic files es/ca/en, Piper and Omni voices):
whisper-base 30 s input 25/27, 1.44 s; whisper-small 25/27, 4.82 s; whisper-base 8 s window 24/27, 0.46 s; 5 s
window 25/27, 0.34 s; with the rule "Catalan from p_ca >= 0.08" (Spanish files <= 0.01, short Catalan 0.1-0.2)
27/27. In the relay 0.45-0.63 s per turn. Threshold from synthetic voices: check with real speech.
Models: openai/whisper-base @e37978b9 (282 MB), whisper-small @973afd24 (927 MB, not used), models/*/REVISION.

Voice: the shim takes each sentence's language from its text (lingua, >= 3 words); the reply tag (else the previous
sentence) decides short ones, and the tag is never spoken. Remaining miss: "¿Me hablas en inglés?" said in Spanish
starts in Spanish and switches to English mid-reply (each part now in its own voice).

## Real voices and English (2026-10-30 16:00-16:20)

Boot run, owner speaking on the robot: Whisper scores English far higher on real short turns than on synthetic speech
(0.42-0.68, one ca 0.23 / es 0.35 / en 0.43 sent to English; with EN_MIN 0.75 still 0.82-0.97 on 1-2 s turns). What the
owner said in those turns is not known (no transcripts). Owner: "it changes to English", rare tomorrow.
So decide() never starts English: es or ca only; English starts on request (the model, persona v12: "only if asked")
and continues only while the last reply was English and p_en >= 0.75. /v1/last_language now follows the reply language.
Gemma opens Catalan stories with "Sure, here's my best thinking/happy.": inside a [es]/[ca] reply a sentence detected
as English is skipped (50 ms of silence: speech-to-speech fails the whole reply on an empty answer).

Chain es es ca es en en es en es ca (en2 "Can you tell me a joke?" unasked -> Spanish; en3 "Can you speak English,
please?" -> English; en2 again -> English; es1 -> Spanish): 9/10, 9/10. Miss: es10 "¿Me hablas en inglés?" asked in
Spanish stays in Spanish.
