"""Disjoint anchor/eval factual prompts and optional HuggingFace hidden-state extractor.

Zero external dependencies at import time: `torch` and `transformers` are imported lazily
inside `extract_hf_hidden_states()` so CI and offline tests never require GPU packages.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class FactualPrompt:
    item_id: str
    split: str  # "anchor" or "eval"
    entity: str
    prompt: str
    expected_answer: str
    sim_hint: str


# Strict train/anchor vs. held-out evaluation split (0 shared entities or answers)
ANCHOR_PROMPTS: tuple[FactualPrompt, ...] = (
    FactualPrompt("A01", "anchor", "France", "The capital of France is", "Paris", "France -> Paris"),
    FactualPrompt("A02", "anchor", "Japan", "The capital of Japan is", "Tokyo", "Japan -> Tokyo"),
    FactualPrompt("A03", "anchor", "Italy", "The capital of Italy is", "Rome", "Italy -> Rome"),
    FactualPrompt("A04", "anchor", "Germany", "The capital of Germany is", "Berlin", "Germany -> Berlin"),
    FactualPrompt("A05", "anchor", "Spain", "The capital of Spain is", "Madrid", "Spain -> Madrid"),
    FactualPrompt("A06", "anchor", "Egypt", "The capital of Egypt is", "Cairo", "Egypt -> Cairo"),
    FactualPrompt("A07", "anchor", "Brazil", "The capital of Brazil is", "Brasilia", "Brazil -> Brasilia"),
    FactualPrompt("A08", "anchor", "Canada", "The capital of Canada is", "Ottawa", "Canada -> Ottawa"),
    FactualPrompt("A09", "anchor", "Greece", "The capital of Greece is", "Athens", "Greece -> Athens"),
    FactualPrompt("A10", "anchor", "Norway", "The capital of Norway is", "Oslo", "Norway -> Oslo"),
    FactualPrompt("A11", "anchor", "Sweden", "The capital of Sweden is", "Stockholm", "Sweden -> Stockholm"),
    FactualPrompt("A12", "anchor", "Poland", "The capital of Poland is", "Warsaw", "Poland -> Warsaw"),
    FactualPrompt("A13", "anchor", "Austria", "The capital of Austria is", "Vienna", "Austria -> Vienna"),
    FactualPrompt("A14", "anchor", "Ireland", "The capital of Ireland is", "Dublin", "Ireland -> Dublin"),
    FactualPrompt("A15", "anchor", "Portugal", "The capital of Portugal is", "Lisbon", "Portugal -> Lisbon"),
    FactualPrompt("A16", "anchor", "Thailand", "The capital of Thailand is", "Bangkok", "Thailand -> Bangkok"),
    FactualPrompt("A17", "anchor", "Kenya", "The capital of Kenya is", "Nairobi", "Kenya -> Nairobi"),
    FactualPrompt("A18", "anchor", "Peru", "The capital of Peru is", "Lima", "Peru -> Lima"),
    FactualPrompt("A19", "anchor", "Chile", "The capital of Chile is", "Santiago", "Chile -> Santiago"),
    FactualPrompt("A20", "anchor", "Mexico", "The capital of Mexico is", "Mexico City", "Mexico -> Mexico City"),
    FactualPrompt("A21", "anchor", "South Korea", "The capital of South Korea is", "Seoul", "South Korea -> Seoul"),
    FactualPrompt("A22", "anchor", "Finland", "The capital of Finland is", "Helsinki", "Finland -> Helsinki"),
    FactualPrompt("A23", "anchor", "Denmark", "The capital of Denmark is", "Copenhagen", "Denmark -> Copenhagen"),
    FactualPrompt("A24", "anchor", "Hungary", "The capital of Hungary is", "Budapest", "Hungary -> Budapest"),
)

EVAL_PROMPTS: tuple[FactualPrompt, ...] = (
    FactualPrompt("E01", "eval", "Argentina", "The capital of Argentina is", "Buenos Aires", "Argentina -> Buenos Aires"),
    FactualPrompt("E02", "eval", "Czechia", "The capital of Czechia is", "Prague", "Czechia -> Prague"),
    FactualPrompt("E03", "eval", "Belgium", "The capital of Belgium is", "Brussels", "Belgium -> Brussels"),
    FactualPrompt("E04", "eval", "Netherlands", "The capital of the Netherlands is", "Amsterdam", "Netherlands -> Amsterdam"),
    FactualPrompt("E05", "eval", "Switzerland", "The capital of Switzerland is", "Bern", "Switzerland -> Bern"),
    FactualPrompt("E06", "eval", "Vietnam", "The capital of Vietnam is", "Hanoi", "Vietnam -> Hanoi"),
    FactualPrompt("E07", "eval", "Philippines", "The capital of the Philippines is", "Manila", "Philippines -> Manila"),
    FactualPrompt("E08", "eval", "Morocco", "The capital of Morocco is", "Rabat", "Morocco -> Rabat"),
    FactualPrompt("E09", "eval", "Iceland", "The capital of Iceland is", "Reykjavik", "Iceland -> Reykjavik"),
    FactualPrompt("E10", "eval", "Colombia", "The capital of Colombia is", "Bogota", "Colombia -> Bogota"),
    FactualPrompt("E11", "eval", "New Zealand", "The capital of New Zealand is", "Wellington", "New Zealand -> Wellington"),
    FactualPrompt("E12", "eval", "Romania", "The capital of Romania is", "Bucharest", "Romania -> Bucharest"),
)


def verify_disjoint_splits(
    anchors: tuple[FactualPrompt, ...] = ANCHOR_PROMPTS,
    evals: tuple[FactualPrompt, ...] = EVAL_PROMPTS,
) -> dict[str, Any]:
    """Assert zero entity, prompt, or answer leakage between anchor training and held-out eval."""
    a_entities = {p.entity.lower() for p in anchors}
    e_entities = {p.entity.lower() for p in evals}
    a_answers = {p.expected_answer.lower() for p in anchors}
    e_answers = {p.expected_answer.lower() for p in evals}
    a_prompts = {p.prompt.lower() for p in anchors}
    e_prompts = {p.prompt.lower() for p in evals}
    entity_overlap = sorted(a_entities & e_entities)
    answer_overlap = sorted(a_answers & e_answers)
    prompt_overlap = sorted(a_prompts & e_prompts)
    ok = not (entity_overlap or answer_overlap or prompt_overlap)
    return {
        "ok": ok,
        "anchor_count": len(anchors),
        "eval_count": len(evals),
        "entity_overlap": entity_overlap,
        "answer_overlap": answer_overlap,
        "prompt_overlap": prompt_overlap,
    }


def extract_hf_hidden_states(
    model_name: str,
    prompts: list[FactualPrompt],
    *,
    layer_fraction: float = 0.5,
    device: str | None = None,
) -> dict[str, Any]:
    """Extract last-token hidden states at a target relative layer depth using HuggingFace Transformers."""
    try:
        import torch  # type: ignore[import-not-found]
        from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "extract_hf_hidden_states requires optional GPU/ML packages: `pip install torch transformers accelerate` "
            "(or run experiments/latent_bridge/colab_platos_key_experiment.py on a free Google Colab T4 GPU)."
        ) from exc

    run_device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    dtype = torch.float16 if run_device == "cuda" else torch.float32
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForCausalLM.from_pretrained(model_name, torch_dtype=dtype).to(run_device)
    model.eval()

    num_layers = int(getattr(model.config, "num_hidden_layers", 1))
    layer_idx = max(1, min(num_layers, round(num_layers * layer_fraction)))

    states: list[list[float]] = []
    item_ids: list[str] = []
    with torch.no_grad():
        for item in prompts:
            encoded = tokenizer(item.prompt, return_tensors="pt").to(run_device)
            outputs = model(**encoded, output_hidden_states=True)
            # hidden_states[0] is embeddings; hidden_states[layer_idx] is output of transformer layer_idx
            vec = outputs.hidden_states[layer_idx][0, -1, :].detach().float().cpu().tolist()
            states.append([float(v) for v in vec])
            item_ids.append(item.item_id)

    return {
        "model": model_name,
        "layer_index": layer_idx,
        "num_layers": num_layers,
        "layer_fraction": layer_fraction,
        "hidden_dim": len(states[0]) if states else 0,
        "item_ids": item_ids,
        "states": states,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract hidden states for Plato's Key anchor/eval prompts.")
    parser.add_argument("--model", required=True, help="HuggingFace model ID (e.g. Qwen/Qwen2.5-1.5B-Instruct)")
    parser.add_argument("--split", choices=["anchor", "eval"], default="anchor")
    parser.add_argument("--layer-fraction", type=float, default=0.5)
    parser.add_argument("--out", required=True, help="Output JSON file path")
    args = parser.parse_args(argv)

    prompts = list(ANCHOR_PROMPTS if args.split == "anchor" else EVAL_PROMPTS)
    payload = extract_hf_hidden_states(args.model, prompts, layer_fraction=args.layer_fraction)
    dest = Path(args.out).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"saved": str(dest), "model": args.model, "count": len(prompts), "hidden_dim": payload["hidden_dim"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
