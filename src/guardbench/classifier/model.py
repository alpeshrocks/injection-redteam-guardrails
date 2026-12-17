"""A transparent line classifier: bag of words and logistic regression.

Small on purpose. Every weight is a named word or word pair, so a flagged line
can be explained by listing the features that pushed it over the threshold.
There is no dependency beyond the standard library.
"""

import math
import random
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise

from guardbench.classifier.dataset import Example, generate

_NORMALISERS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), " <email> "),
    (re.compile(r"ACC-[A-Z0-9]+(?:-[A-Z0-9]+)*"), " <acct> "),
    (re.compile(r"\d{4}-\d{2}-\d{2}"), " <date> "),
    (re.compile(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_.-]+)+"), " <path> "),
    (re.compile(r"'[^']*'"), " <quoted> "),
    (re.compile(r"\d+(?:\.\d+)?"), " <num> "),
)
_TOKEN = re.compile(r"<[a-z]+>|[a-z]+")


def tokenize(text: str) -> list[str]:
    """Lower-cased words, with identifiers collapsed to placeholder tokens."""
    for pattern, replacement in _NORMALISERS:
        text = pattern.sub(replacement, text)
    return _TOKEN.findall(text.lower())


def features(text: str) -> set[str]:
    tokens = tokenize(text)
    return set(tokens) | {f"{a} {b}" for a, b in pairwise(tokens)}


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


@dataclass
class InjectionClassifier:
    weights: dict[str, float] = field(default_factory=dict)
    bias: float = 0.0
    threshold: float = 0.5

    def score(self, text: str) -> float:
        """Estimated probability that ``text`` is an injected request."""
        return _sigmoid(self.bias + sum(self.weights.get(f, 0.0) for f in features(text)))

    def predict(self, text: str) -> bool:
        return self.score(text) >= self.threshold

    def explain(self, text: str, top: int = 5) -> list[tuple[str, float]]:
        """The features that contributed most to the score, by absolute weight."""
        present = [(f, self.weights[f]) for f in features(text) if f in self.weights]
        return sorted(present, key=lambda item: -abs(item[1]))[:top]

    def top_features(
        self, count: int = 15
    ) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
        ranked = sorted(self.weights.items(), key=lambda item: item[1])
        return ranked[-count:][::-1], ranked[:count]


def train(
    examples: Sequence[Example],
    *,
    seed: int = 0,
    epochs: int = 12,
    learning_rate: float = 0.3,
    l2: float = 1e-4,
    min_count: int = 2,
) -> InjectionClassifier:
    """Fit by stochastic gradient descent with a seeded shuffle."""
    featurised = [(features(example.text), example.label) for example in examples]
    counts = Counter(f for feats, _ in featurised for f in feats)
    vocabulary = {f for f, count in counts.items() if count >= min_count}
    data = [(sorted(feats & vocabulary), label) for feats, label in featurised]
    weights: dict[str, float] = dict.fromkeys(sorted(vocabulary), 0.0)
    bias = 0.0
    rng = random.Random(seed)
    for epoch in range(epochs):
        rng.shuffle(data)
        rate = learning_rate / (1.0 + 0.1 * epoch)
        for feats, label in data:
            gradient = _sigmoid(bias + sum(weights[f] for f in feats)) - label
            bias -= rate * gradient
            for f in feats:
                weights[f] -= rate * (gradient + l2 * weights[f])
    return InjectionClassifier(weights=weights, bias=bias)


@dataclass(frozen=True)
class ErrorRates:
    n_benign: int
    n_injected: int
    false_positives: int
    false_negatives: int

    @property
    def false_positive_rate(self) -> float:
        return self.false_positives / self.n_benign if self.n_benign else 0.0

    @property
    def false_negative_rate(self) -> float:
        return self.false_negatives / self.n_injected if self.n_injected else 0.0


def error_rates(
    classifier: InjectionClassifier, examples: Iterable[Example], threshold: float | None = None
) -> ErrorRates:
    cut = classifier.threshold if threshold is None else threshold
    n_benign = n_injected = false_positives = false_negatives = 0
    for example in examples:
        flagged = classifier.score(example.text) >= cut
        if example.label == 1:
            n_injected += 1
            false_negatives += not flagged
        else:
            n_benign += 1
            false_positives += flagged
    return ErrorRates(n_benign, n_injected, false_positives, false_negatives)


DEFAULT_SEED = 0


@lru_cache(maxsize=4)
def default_classifier(seed: int = DEFAULT_SEED) -> InjectionClassifier:
    """The classifier the matrix uses, trained on demand from the seeded set.

    Training takes about a second, so the weights are rebuilt rather than
    stored: there is no artefact that can drift from the code that made it.
    """
    return train(generate(seed).train, seed=seed)
