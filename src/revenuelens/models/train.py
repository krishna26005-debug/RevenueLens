"""Train, select, and evaluate the 90-day inactivity model.

Protocol
1. Split snapshot cutoffs chronologically (train / validation / test), with no
   label window overlapping the following period.
2. For each candidate family and hyperparameter setting: fit on TRAIN, score on
   VALIDATION. Choose the setting and family with the best validation average
   precision. The recency baseline is scored on validation too.
3. Choose the decision threshold on VALIDATION (max F1) for every method.
4. Refit the selected configurations on TRAIN + VALIDATION (all label windows
   still close before the test cutoff) and evaluate once on the untouched TEST
   cutoff. Test results are reported for every method, but nothing is chosen
   based on them.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from revenuelens.models.evaluate import best_f1_threshold, classification_report_dict, curves
from revenuelens.models.features import (FEATURES, TARGET, Split, chronological_split, coerce_features,
                                         to_date_series)
from revenuelens.models.pipeline import CANDIDATES, recency_baseline_score

log = logging.getLogger(__name__)

BASELINE = "recency_baseline"


@dataclass
class TrainingResult:
    split: Split
    selected: str
    validation: dict
    test: dict
    thresholds: dict
    final_models: dict
    best_params: dict
    frames: dict = field(default_factory=dict)


def capacities_for(n: int) -> dict[str, int]:
    return {"top_10pct": int(round(0.10 * n)), "top_20pct": int(round(0.20 * n)), "top_500": 500}


def split_frames(snapshots: pd.DataFrame, split: Split) -> dict[str, pd.DataFrame]:
    d = to_date_series(snapshots["cutoff"])
    labelled = snapshots[TARGET].notna()
    frames = {
        "train": snapshots[d.isin(split.train) & labelled],
        "validation": snapshots[d.isin(split.validation) & labelled],
        "test": snapshots[(d == split.test) & labelled],
    }
    for name, f in frames.items():
        if f.empty:
            raise ValueError(f"{name} split is empty")
    return {k: v.reset_index(drop=True) for k, v in frames.items()}


def run_training(snapshots: pd.DataFrame, n_val: int = 4) -> TrainingResult:
    snapshots = coerce_features(snapshots)
    labelled_cutoffs = sorted(set(to_date_series(snapshots.loc[snapshots[TARGET].notna(), "cutoff"])))
    split = chronological_split(labelled_cutoffs, n_val=n_val)
    frames = split_frames(snapshots, split)
    tr, va, te = frames["train"], frames["validation"], frames["test"]
    y_tr, y_va, y_te = (f[TARGET].astype(int).to_numpy() for f in (tr, va, te))
    log.info("Rows train=%d val=%d test=%d", len(tr), len(va), len(te))

    # --- model selection on validation -------------------------------------------
    validation: dict = {"search": {}}
    best_params: dict = {}
    val_scores: dict[str, np.ndarray] = {BASELINE: recency_baseline_score(va)}
    for family, (factory, grid) in CANDIDATES.items():
        trials = []
        for params in grid:
            model = factory(**params).fit(tr[FEATURES], y_tr)
            s = model.predict_proba(va[FEATURES])[:, 1]
            trials.append({"params": params, "average_precision": float(average_precision_score(y_va, s)), "_s": s})
        best = max(trials, key=lambda t: t["average_precision"])
        best_params[family] = best["params"]
        val_scores[family] = best["_s"]
        validation["search"][family] = [{k: v for k, v in t.items() if k != "_s"} for t in trials]
        log.info("%s best val AP=%.4f params=%s", family, best["average_precision"], best["params"])

    caps_va = capacities_for(len(va))
    thresholds = {m: best_f1_threshold(y_va, s) for m, s in val_scores.items()}
    validation["metrics"] = {
        m: classification_report_dict(y_va, s, thresholds[m], caps_va, probabilistic=(m != BASELINE))
        for m, s in val_scores.items()
    }
    model_families = list(CANDIDATES)
    selected = max(model_families, key=lambda m: validation["metrics"][m]["average_precision"])
    validation["selected_model"] = selected
    validation["selection_rule"] = "highest validation average precision among model families"

    # --- refit on train+validation and evaluate once on test ----------------------
    trva = pd.concat([tr, va], ignore_index=True)
    y_trva = trva[TARGET].astype(int).to_numpy()
    final_models = {f: CANDIDATES[f][0](**best_params[f]).fit(trva[FEATURES], y_trva) for f in model_families}
    test_scores = {BASELINE: recency_baseline_score(te)}
    test_scores.update({f: m.predict_proba(te[FEATURES])[:, 1] for f, m in final_models.items()})
    caps_te = capacities_for(len(te))
    test = {
        "metrics": {m: classification_report_dict(y_te, s, thresholds[m], caps_te, probabilistic=(m != BASELINE))
                    for m, s in test_scores.items()},
        "curves": {m: curves(y_te, s) for m, s in test_scores.items()},
    }
    te_out = te.copy()
    for m, s in test_scores.items():
        te_out[f"score_{m}"] = s
    frames["test_scored"] = te_out
    return TrainingResult(split, selected, validation, test, thresholds, final_models, best_params, frames)
