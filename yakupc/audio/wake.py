from dataclasses import dataclass

from ..textmatch import norm, ratio

GREETINGS = ("hey", "hay", "ey", "hei", "hej", "he")
IN_SENTENCE = {"da", "de", "ta", "te", "ve", "ile", "gibi", "mi", "mu", "diye", "ki", "bile", "icin", "degil", "bunu",
               "sunu", "onu", "dedi", "demis", "diyor", "olmus", "oldu", "is", "was", "and", "the"}


@dataclass
class WakeHit:
    score: float
    rest: str


def _variants(phrase: str, alternatives) -> list:
    main = norm(phrase)
    out = [(main, 1.0, False)]
    for a in alternatives or []:
        if norm(a) and norm(a) != main:
            out.append((norm(a), 0.98, False))
    words = main.split()
    if len(words) >= 2 and words[0] in GREETINGS and len("".join(words[1:])) >= 3:
        out.append((" ".join(words[1:]), 0.92, True))
    return out


def _called(text: str, tokens: list, end: int) -> bool:
    if end >= len(tokens):
        return True
    words = text.split()
    if len(words) == len(tokens) and words[end - 1].rstrip("\"'”’)").endswith((",", ".", "!", "?", ":", ";", "…")):
        return True
    return tokens[end] not in IN_SENTENCE


def match(text: str, phrase: str, alternatives=None, threshold: float = 0.74):
    tokens = [t.replace("'", "") for t in norm(text).split()]
    if not tokens:
        return None
    best = None
    for p, weight, start_only in _variants(phrase, alternatives):
        target = p.replace(" ", "")
        n = len(p.split())
        short = len(target) <= 4
        starts = [0] if start_only else range(min(len(tokens), 8))
        for start in starts:
            for width in (n - 1, n, n + 1):
                if width < 1 or start + width > len(tokens):
                    continue
                cand = "".join(tokens[start:start + width])
                sc = ratio(cand, target)
                if short and cand != target:
                    sc *= 0.85
                sc *= weight
                if start_only and not _called(text, tokens, start + width):
                    continue
                if best is None or sc > best[0]:
                    best = (sc, start + width)
    if not best or best[0] < threshold:
        return None
    words = text.split()
    rest = " ".join(words[best[1]:]) if len(words) == len(tokens) else " ".join(tokens[best[1]:])
    return WakeHit(best[0], rest.strip(" ,.!?;:"))
