"""Spoken language identification (es / ca / en) for the visitor's turns, with Whisper's language token.

Gemma 4 E4B hears Catalan as Spanish (asked directly, it named every Catalan question "Spanish"; docs/lab-notebook/m6-lang.md), so
the visitor's language has its own detector. Whisper picks a language token after one decoder step; only <|es|>,
<|ca|>, <|en|> are compared. Whisper pads every input to 30 s (1.4 s per check with whisper-base on 4 A78C);
window_s shortens the encoder to the first window_s seconds (positional embeddings sliced): 0.34 s at 5 s, same
accuracy on the synthetic set (docs/lab-notebook/m6-lang.md). CA_MIN: Catalan wins from this probability on (Spanish
files scored <= 0.01, short Catalan phrases 0.1-0.2). EN_MIN: real voices on the robot's mic score English far higher
than synthetic ones (2026-10-30 boot run: 0.42-0.68 on short turns, and ca 0.23 / es 0.35 / en 0.43 went to English,
as the owner heard when switching to Catalan), and even with EN_MIN short turns reached 0.82-0.97 (after the reboot,
owner: "it changes to English", rare tomorrow). So the detector never starts English: it picks es or ca, English
begins when a visitor asks for it (the model does that) and continues only while they keep speaking it.
"""

import numpy as np
import torch
from transformers import WhisperForConditionalGeneration, WhisperProcessor

LANGS = ("es", "ca", "en")
CA_MIN = 0.08
EN_MIN = 0.75
WORD_TOKENS = 12  # enough for a short question, and each one costs a decoder pass


class LanguageId:
    def __init__(self, model_dir, threads=4, window_s=None):
        torch.set_num_threads(threads)
        self.processor = WhisperProcessor.from_pretrained(model_dir)
        self.model = WhisperForConditionalGeneration.from_pretrained(model_dir).eval()
        self.frames = None
        if window_s:  # 100 mel frames per second, two per encoder position
            self.frames = int(window_s * 100)
            enc = self.model.model.encoder
            weight = enc.embed_positions.weight[: self.frames // 2].detach().clone()
            enc.embed_positions = torch.nn.Embedding.from_pretrained(weight, freeze=True)
            enc.config.max_source_positions = self.frames // 2
        tok = self.processor.tokenizer
        self.start = tok.convert_tokens_to_ids("<|startoftranscript|>")
        self.ids = [tok.convert_tokens_to_ids(f"<|{code}|>") for code in LANGS]
        self(np.zeros(16000, np.float32))  # warm-up

    @torch.inference_mode()
    def language(self, pcm16k):
        """(probabilities over LANGS, the encoder's output for words()) for float32 16 kHz mono audio."""
        feats = self.processor(pcm16k, sampling_rate=16000, return_tensors="pt").input_features
        if self.frames:
            feats = feats[..., : self.frames]
        heard = self.model.model.encoder(feats)
        logits = self.model(encoder_outputs=heard, decoder_input_ids=torch.tensor([[self.start]])).logits[0, -1]
        return dict(zip(LANGS, torch.softmax(logits[self.ids], dim=-1).tolist())), heard

    @torch.inference_mode()
    def words(self, heard, code, stop=None):
        """The words of a short turn, ended early once they match stop. About 0.2 s per token on 4 threads: this runs
        beside the reply, never before it (1.9 s more before every short reply, 2026-10-31 18:26). In memory, never logged."""
        tok = self.processor.tokenizer
        ids = [self.start, self.ids[LANGS.index(code)], tok.convert_tokens_to_ids("<|transcribe|>"),
               tok.convert_tokens_to_ids("<|notimestamps|>")]
        first, text = len(ids), ""
        for _ in range(WORD_TOKENS):
            next_id = int(self.model(encoder_outputs=heard, decoder_input_ids=torch.tensor([ids])).logits[0, -1].argmax())
            if next_id == tok.eos_token_id:
                break
            ids.append(next_id)
            text = tok.decode(ids[first:], skip_special_tokens=True)
            if stop and stop.search(text):
                break
        return text

    def __call__(self, pcm16k):
        """Probabilities over LANGS for float32 16 kHz mono audio."""
        return self.language(pcm16k)[0]


def decide(p, current="es"):
    """Catalan from CA_MIN on (Whisper leans to Spanish on short Catalan), else Spanish. English only when the
    conversation is already in English (`current`, the language of the last reply) and the visitor still speaks it."""
    if current == "en" and p["en"] >= EN_MIN:
        return "en"
    return "ca" if p["ca"] >= CA_MIN else "es"
