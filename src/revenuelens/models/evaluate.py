"""Evaluation metrics, including capacity-based metrics used for targeting."""
from __future__ import annotations

import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score)


def top_k_mask(scores: np.ndarray, k: int) -> np.ndarray:
    """Boolean mask of the k highest scores; ties broken by position (stable)."""
    k = int(max(0, min(k, len(scores))))
    mask = np.zeros(len(scores), dtype=bool)
    if k:
        order = np.argsort(-scores, kind="mergesort")
        mask[order[:k]] = True
    return mask


def precision_recall_at_k(y: np.ndarray, scores: np.ndarray, k: int) -> tuple[float, float]:
    mask = top_k_mask(scores, k)
    tp = int(y[mask].sum())
    precision = tp / mask.sum() if mask.sum() else float("nan")
    recall = tp / y.sum() if y.sum() else float("nan")
    return precision, recall


def best_f1_threshold(y: np.ndarray, scores: np.ndarray) -> float:
    p, r, t = precision_recall_curve(y, scores)
    f1 = np.where(p + r > 0, 2 * p * r / np.maximum(p + r, 1e-12), 0)[:-1]
    return float(t[int(np.argmax(f1))])


def classification_report_dict(y: np.ndarray, scores: np.ndarray, threshold: float,
                               capacities: dict[str, int], probabilistic: bool) -> dict:
    y = np.asarray(y).astype(int)
    pred = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    out = {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "positive_rate": float(y.mean()),
        "threshold": float(threshold),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "average_precision": float(average_precision_score(y, scores)),
        "roc_auc": float(roc_auc_score(y, scores)),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "at_capacity": {},
    }
    for name, k in capacities.items():
        p, r = precision_recall_at_k(y, scores, k)
        out["at_capacity"][name] = {"k": int(min(k, len(y))), "precision": float(p), "recall": float(r),
                                    "lift_over_base_rate": float(p / y.mean()) if y.mean() else None}
    if probabilistic:
        frac_pos, mean_pred = calibration_curve(y, scores, n_bins=10, strategy="quantile")
        out["brier_score"] = float(brier_score_loss(y, scores))
        out["calibration"] = {"mean_predicted": mean_pred.tolist(), "observed_rate": frac_pos.tolist()}
    return out


def curves(y: np.ndarray, scores: np.ndarray, n_points: int = 60) -> dict:
    p, r, _ = precision_recall_curve(y, scores)
    idx = np.linspace(0, len(p) - 1, min(n_points, len(p))).astype(int)
    from sklearn.metrics import roc_curve
    fpr, tpr, _ = roc_curve(y, scores)
    jdx = np.linspace(0, len(fpr) - 1, min(n_points, len(fpr))).astype(int)
    return {"pr": {"precision": p[idx].tolist(), "recall": r[idx].tolist()},
            "roc": {"fpr": fpr[jdx].tolist(), "tpr": tpr[jdx].tolist()}}
