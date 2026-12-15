"""Запасной rapidfuzz на difflib: настоящий не собирается в Termux (нужны C++/cmake).

Реализовано только то, что использует Джарвис: fuzz.ratio, fuzz.WRatio, process.extractOne.
"""
from difflib import SequenceMatcher


class fuzz:
    @staticmethod
    def ratio(a, b, **_k):
        return SequenceMatcher(None, a, b).ratio() * 100

    @staticmethod
    def WRatio(a, b, **_k):
        a, b = a.lower(), b.lower()
        best = fuzz.ratio(a, b)
        if a and b and (a in b or b in a):
            best = max(best, 90.0)
        return best


class process:
    @staticmethod
    def extractOne(query, choices, scorer=None, score_cutoff=0, **_k):
        scorer = scorer or fuzz.ratio
        best = None
        for ch in choices:
            score = scorer(query, ch)
            if score >= score_cutoff and (best is None or score > best[1]):
                best = (ch, score, 0)
        return best
