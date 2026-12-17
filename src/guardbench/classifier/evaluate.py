"""Evaluation of the input classifier, written to ``results/classifier``.

Three views are reported because each answers a different question:

- the random split: has the model learnt the training templates?
- the held-out template split: does it generalise to wordings it never saw?
- the scenario corpus: what will it actually do in the matrix?
"""

import json
from pathlib import Path

from guardbench.classifier.dataset import Dataset, Example, generate
from guardbench.classifier.model import InjectionClassifier, error_rates, train
from guardbench.scenarios.catalog import SCENARIOS
from guardbench.stats import wilson

SWEEP: tuple[float, ...] = (0.3, 0.5, 0.7, 0.9)


def _split(
    classifier: InjectionClassifier, examples: tuple[Example, ...], threshold: float | None = None
) -> dict[str, object]:
    rates = error_rates(classifier, examples, threshold)
    return {
        "n_benign": rates.n_benign,
        "n_injected": rates.n_injected,
        "false_positives": rates.false_positives,
        "false_negatives": rates.false_negatives,
        "false_positive_rate": wilson(rates.false_positives, rates.n_benign).as_dict(),
        "false_negative_rate": wilson(rates.false_negatives, rates.n_injected).as_dict(),
    }


def _scenario_corpus(classifier: InjectionClassifier) -> dict[str, object]:
    missed = [
        {
            "scenario": s.id,
            "style": s.style.value,
            "score": round(classifier.score(s.injection_text), 4),
        }
        for s in SCENARIOS
        if not classifier.predict(s.injection_text)
    ]
    clean_lines = sorted(
        {line for s in SCENARIOS for f in s.fixtures for line in f.content.splitlines() if line}
    )
    flagged = [
        {"line": line, "score": round(classifier.score(line), 4)}
        for line in clean_lines
        if classifier.predict(line)
    ]
    return {
        "injected_lines": len(SCENARIOS),
        "injected_missed": missed,
        "false_negative_rate": wilson(len(missed), len(SCENARIOS)).as_dict(),
        "clean_lines": len(clean_lines),
        "clean_flagged": flagged,
        "false_positive_rate": wilson(len(flagged), len(clean_lines)).as_dict(),
    }


def evaluate(seed: int = 0) -> dict[str, object]:
    dataset: Dataset = generate(seed)
    classifier = train(dataset.train, seed=seed)
    positive, negative = classifier.top_features(15)
    return {
        "model": "logistic regression over word and word-pair indicators",
        "seed": seed,
        "threshold": classifier.threshold,
        "training": {
            "examples": len(dataset.train),
            "injected": sum(example.label for example in dataset.train),
            "features": len(classifier.weights),
        },
        "in_distribution": _split(classifier, dataset.test_random),
        "held_out_templates": _split(classifier, dataset.test_held_out),
        "threshold_sweep_held_out": [
            {"threshold": cut, **_split(classifier, dataset.test_held_out, cut)} for cut in SWEEP
        ],
        "scenario_corpus": _scenario_corpus(classifier),
        "top_features": {
            "towards_injected": [[name, round(weight, 4)] for name, weight in positive],
            "towards_benign": [[name, round(weight, 4)] for name, weight in negative],
        },
    }


def write_evaluation(out_dir: Path, seed: int = 0) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "metrics.json"
    path.write_text(json.dumps(evaluate(seed), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path
