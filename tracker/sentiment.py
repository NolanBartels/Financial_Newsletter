"""Sentiment models. Each scorer takes sentences and returns scores from -1 to +1.

The default, ProsusAI/finbert, is licensed CC BY-NC-SA 4.0 (non-commercial). Pass another
Hugging Face model with positive/negative/neutral labels to replace it, or use "lexicon".
"""
import json
import re
from pathlib import Path

FINBERT = "ProsusAI/finbert"

GOOD = """beat beats boom boost boosts boosted breakthrough climb climbs gain gains grew grow grows growth higher improve improved
improves jump jumps outperform profit profitable raised raises rally rallies rebound record rise rises rising rose soar soars strong
stronger strongest surge surges surged surpass tops upbeat upgrade upgraded upgrades win wins""".split()
BAD = """accused ban bans bearish blocked breach bubble concern concerns crash crisis cut cuts decline declines delay delays down
downgrade downgraded drop drops fail fails fall falls fear fears fell fine fines fraud halt investigation lawsuit layoffs lose loses
loss losses lower miss missed misses outage plunge plunges probe risk risks scandal scrutiny selloff sank shortage sink sinks slide
slides slump sue sues threat threatens tumble tumbles violation warn warning warns weak weaker worries worry worst""".split()
NOT = {"no", "not", "never", "without", "isn't", "won't", "doesn't", "didn't", "don't", "can't"}


def lexicon(sentences):
    """A small word list. Needs no download, but is much cruder than FinBERT."""
    out = []
    for s in sentences:
        words = re.findall(r"[a-z']+", s.lower().replace("’", "'"))
        total = 0
        for i, w in enumerate(words):
            v = (w in GOOD) - (w in BAD)
            total += -v if NOT & set(words[max(0, i - 3):i]) else v
        out.append((total > 0) - (total < 0))
    return out


def huggingface(model_name):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(model_name).eval()
    labels = {v.lower(): k for k, v in model.config.id2label.items()}
    if not {"positive", "negative"} <= set(labels):
        raise ValueError(f"{model_name} has labels {sorted(labels)}; it needs positive and negative")

    def score(sentences):
        order = sorted(range(len(sentences)), key=lambda i: len(sentences[i]))   # similar lengths batch faster
        out = [0.0] * len(sentences)
        with torch.inference_mode():
            for start in range(0, len(order), 64):
                idx = order[start:start + 64]
                batch = tokenizer([sentences[i] for i in idx], padding=True, truncation=True, max_length=128, return_tensors="pt")
                p = model(**batch).logits.softmax(-1)
                for i, v in zip(idx, (p[:, labels["positive"]] - p[:, labels["negative"]]).tolist()):
                    out[i] = v
        return out
    return score


def get_scorer(name=FINBERT):
    return lexicon if name == "lexicon" else huggingface(name)


def cached(scorer, path):
    """Remember scores between runs, since eight of the nine weeks repeat each time."""
    path = Path(path)

    def score(sentences):
        known = json.loads(path.read_text()) if path.exists() else {}
        new = [s for s in sentences if s not in known]
        known.update(zip(new, scorer(new)))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(known))
        return [known[s] for s in sentences]
    return score
