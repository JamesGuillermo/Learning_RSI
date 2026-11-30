"""Optional historical rejection-risk classifier for mature SIM ledgers (>= 25 entries).

Core `crsi-kit` remains 100% zero-dependency Python 3.11+ stdlib:
- If `scikit-learn` is installed (`pip install -e ".[ml]"`), trains a lightweight
  TF-IDF + balanced LogisticRegression model over pre-edit features only
  (`problem_id`, `target`, `stack_tags`, `rationale`) to avoid target leakage.
- If `scikit-learn` is NOT installed, falls back cleanly to a pure-Python
  Laplace-smoothed Multinomial Naive Bayes classifier (`engine="stdlib_nb"`).
- If the ledger has fewer than 25 labeled Accepted/Rejected entries (or fewer
  than 3 entries in either class), returns `available=False` so risk_advisor
  relies strictly on transparent deterministic rules.
"""

from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
import re
from typing import Any

MIN_TRAIN_SAMPLES = 25
MIN_PER_CLASS = 3
_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def sklearn_available() -> bool:
    """Return True if optional `scikit-learn` dependency is installed."""
    try:
        import sklearn  # noqa: F401

        return True
    except ImportError:
        return False


def _tokenize(text: str) -> list[str]:
    return [tok for tok in _TOKEN_RE.findall(str(text or "").lower()) if len(tok) >= 2]


def _build_feature_text(
    *,
    targets: list[str] | str,
    rationale: str,
    problem_id: str | None = None,
    stack_tags: list[str] | None = None,
) -> str:
    """Build strictly pre-edit feature text (never includes post-eval outcomes/signatures)."""
    if isinstance(targets, str):
        t_list = [part.strip() for part in targets.split(",") if part.strip()]
    else:
        t_list = [str(item).strip() for item in targets if str(item).strip()]
    target_tokens: list[str] = []
    for t in t_list:
        norm = t.replace("\\", "/")
        target_tokens.append(norm)
        target_tokens.append(f"file_{Path(norm).name}")
        if Path(norm).suffix:
            target_tokens.append(f"ext_{Path(norm).suffix.lstrip('.')}")

    parts = [
        f"pid_{problem_id}" if problem_id else "",
        " ".join(target_tokens),
        " ".join(f"stack_{s}" for s in (stack_tags or []) if s),
        str(rationale or ""),
    ]
    return " ".join(p for p in parts if p).strip()


def _predict_stdlib_nb(
    train_texts: list[str],
    labels: list[int],
    query_text: str,
) -> dict[str, Any]:
    """Pure-Python Laplace-smoothed Multinomial Naive Bayes classifier."""
    rej_counts: Counter[str] = Counter()
    acc_counts: Counter[str] = Counter()
    vocab: set[str] = set()
    rej_docs = 0
    acc_docs = 0

    for text, label in zip(train_texts, labels):
        tokens = _tokenize(text)
        vocab.update(tokens)
        if label == 1:
            rej_docs += 1
            rej_counts.update(tokens)
        else:
            acc_docs += 1
            acc_counts.update(tokens)

    total_docs = rej_docs + acc_docs
    vocab_size = max(1, len(vocab))
    rej_total = sum(rej_counts.values())
    acc_total = sum(acc_counts.values())

    # Balanced-dampened log prior so moderate class imbalance doesn't overwhelm token evidence
    prior_rej = (rej_docs + 1.0) / (total_docs + 2.0)
    prior_acc = (acc_docs + 1.0) / (total_docs + 2.0)
    log_odds = math.log(prior_rej / prior_acc)

    query_tokens = _tokenize(query_text)
    token_contribs: dict[str, float] = {}
    for tok in query_tokens:
        if tok not in vocab:
            continue
        p_rej = (rej_counts[tok] + 1.0) / (rej_total + vocab_size)
        p_acc = (acc_counts[tok] + 1.0) / (acc_total + vocab_size)
        delta = math.log(p_rej / p_acc)
        log_odds += delta
        token_contribs[tok] = token_contribs.get(tok, 0.0) + delta

    clamped = max(-20.0, min(20.0, log_odds))
    prob = 1.0 / (1.0 + math.exp(-clamped))
    top_risk_terms = [
        tok for tok, weight in sorted(token_contribs.items(), key=lambda pair: pair[1], reverse=True)
        if weight > 0.15
    ][:5]
    return {
        "available": True,
        "engine": "stdlib_nb",
        "predicted_reject_prob": round(prob, 4),
        "train_size": total_docs,
        "accepted_count": acc_docs,
        "rejected_count": rej_docs,
        "top_risk_terms": top_risk_terms,
        "sklearn_installed": sklearn_available(),
    }


def _predict_sklearn(
    train_texts: list[str],
    labels: list[int],
    query_text: str,
) -> dict[str, Any]:
    """Lightweight scikit-learn TF-IDF + LogisticRegression classifier."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=1500)
    x_train = vec.fit_transform(train_texts)
    clf = LogisticRegression(class_weight="balanced", max_iter=300, random_state=42)
    clf.fit(x_train, labels)

    x_query = vec.transform([query_text])
    prob = float(clf.predict_proba(x_query)[0][1])

    feature_names = vec.get_feature_names_out()
    coefs = clf.coef_[0]
    row = x_query.tocoo()
    scored_terms = [
        (float(coefs[col] * val), str(feature_names[col]))
        for col, val in zip(row.col, row.data)
        if float(coefs[col] * val) > 0.0
    ]
    scored_terms.sort(reverse=True)
    top_risk_terms = [term for _, term in scored_terms[:5]]

    rej_docs = sum(1 for y in labels if y == 1)
    acc_docs = len(labels) - rej_docs
    return {
        "available": True,
        "engine": "sklearn_tfidf_lr",
        "predicted_reject_prob": round(prob, 4),
        "train_size": len(labels),
        "accepted_count": acc_docs,
        "rejected_count": rej_docs,
        "top_risk_terms": top_risk_terms,
        "sklearn_installed": True,
    }


def predict_rejection_risk(
    entries: list[dict[str, Any]],
    *,
    targets: list[str] | str,
    rationale: str,
    problem_id: str | None = None,
    stack_tags: list[str] | None = None,
    min_samples: int = MIN_TRAIN_SAMPLES,
    prefer_sklearn: bool = True,
) -> dict[str, Any]:
    """Estimate rejection probability from historical Accepted/Rejected SIM entries."""
    train_texts: list[str] = []
    labels: list[int] = []
    for entry in entries:
        verdict = entry.get("verdict")
        if verdict not in ("Accepted", "Rejected"):
            continue
        txt = _build_feature_text(
            targets=str(entry.get("target", "")),
            rationale=str(entry.get("rationale", "")),
            problem_id=str(entry.get("problem_id", "")).strip() or None,
            stack_tags=entry.get("stack_tags") or [],
        )
        if not txt:
            continue
        train_texts.append(txt)
        labels.append(1 if verdict == "Rejected" else 0)

    rej_docs = sum(1 for y in labels if y == 1)
    acc_docs = len(labels) - rej_docs
    has_sklearn = sklearn_available()

    if len(labels) < max(1, int(min_samples)):
        return {
            "available": False,
            "reason": "insufficient_history",
            "min_required": int(min_samples),
            "train_size": len(labels),
            "accepted_count": acc_docs,
            "rejected_count": rej_docs,
            "sklearn_installed": has_sklearn,
        }
    if rej_docs < MIN_PER_CLASS or acc_docs < MIN_PER_CLASS:
        return {
            "available": False,
            "reason": "insufficient_class_balance",
            "min_required": int(min_samples),
            "min_per_class": MIN_PER_CLASS,
            "train_size": len(labels),
            "accepted_count": acc_docs,
            "rejected_count": rej_docs,
            "sklearn_installed": has_sklearn,
        }

    query_text = _build_feature_text(
        targets=targets,
        rationale=rationale,
        problem_id=problem_id,
        stack_tags=stack_tags,
    )
    if prefer_sklearn and has_sklearn:
        try:
            return _predict_sklearn(train_texts, labels, query_text)
        except Exception:  # noqa: BLE001
            pass

    return _predict_stdlib_nb(train_texts, labels, query_text)
