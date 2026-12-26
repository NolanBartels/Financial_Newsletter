"""Check a sentiment model against hand labels.

python -m tracker.evaluate config/labels.csv
"""
import argparse
import csv

from .sentiment import FINBERT, get_scorer

CLASSES = ("positive", "neutral", "negative")


def to_class(score, cut=0.33):
    return "positive" if score > cut else "negative" if score < -cut else "neutral"


def report(labels, predicted):
    right = sum(l == p for l, p in zip(labels, predicted))
    flipped = sum({l, p} == {"positive", "negative"} for l, p in zip(labels, predicted))
    lines = [f"{right} of {len(labels)} right ({right / len(labels):.0%}); {flipped} scored the opposite way"]
    for c in CLASSES:
        n = labels.count(c)
        lines.append(f"  labelled {c}: {sum(l == p == c for l, p in zip(labels, predicted))} of {n} right")
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("labels", help="CSV with columns text,label")
    p.add_argument("--model", default=FINBERT)
    a = p.parse_args()
    with open(a.labels) as f:
        rows = [r for r in csv.DictReader(f) if r["label"]]
    predicted = [to_class(s) for s in get_scorer(a.model)([r["text"] for r in rows])]
    print(report([r["label"] for r in rows], predicted))
    for r, got in zip(rows, predicted):
        if {r["label"], got} == {"positive", "negative"}:
            print(f"  flipped ({r['label']} -> {got}): {r['text']}")
