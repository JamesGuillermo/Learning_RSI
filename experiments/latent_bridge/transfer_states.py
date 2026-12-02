"""Apply fitted Procrustes maps to donor states and inject into recipient LLM forward passes."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from experiments.latent_bridge.fit_procrustes import Matrix, ProcrustesMap  # noqa: E402


def map_donor_states(
    donor_states: Sequence[Sequence[float]],
    procrustes_map: ProcrustesMap,
    *,
    prefer_numpy: bool = True,
) -> Matrix:
    """Transform donor hidden states into recipient hidden-state space."""
    return procrustes_map.transform(donor_states, prefer_numpy=prefer_numpy)


def apply_chained_maps(
    donor_states: Sequence[Sequence[float]],
    maps: Sequence[ProcrustesMap],
    *,
    prefer_numpy: bool = True,
) -> Matrix:
    """Chain multiple Procrustes maps sequentially (e.g. A -> B -> C)."""
    if not maps:
        raise ValueError("maps sequence must be non-empty")
    current: Sequence[Sequence[float]] = donor_states
    for pmap in maps:
        current = pmap.transform(current, prefer_numpy=prefer_numpy)
    return [[float(v) for v in row] for row in current]


def generate_with_injected_state(
    model: Any,
    tokenizer: Any,
    prompt: str,
    injected_vector: Sequence[float],
    *,
    layer_index: int,
    max_new_tokens: int = 8,
    device: str = "cpu",
) -> str:
    """Run a recipient HF CausalLM with the last-token hidden state at `layer_index` replaced by `injected_vector`.

    Used on GPU/Colab to test whether a Procrustes-mapped donor representation can steer
    a recipient model to output a fact without textual prompt context.
    """
    try:
        import torch  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("generate_with_injected_state requires `torch` installed.") from exc

    layers = None
    if hasattr(model, "model") and hasattr(model.model, "layers"):
        layers = model.model.layers
    elif hasattr(model, "transformer") and hasattr(model.transformer, "h"):
        layers = model.transformer.h
    if layers is None or layer_index < 1 or layer_index > len(layers):
        raise ValueError(f"Unsupported model architecture or invalid layer_index={layer_index}")

    target_module = layers[layer_index - 1]
    injected = {"done": False}

    def _hook(_module: Any, _inputs: Any, output: Any) -> Any:
        if injected["done"]:
            return output
        injected["done"] = True
        if isinstance(output, tuple):
            hidden = output[0].clone()
            vec = torch.tensor(injected_vector, dtype=hidden.dtype, device=hidden.device)
            hidden[0, -1, :] = vec
            return (hidden, *output[1:])
        hidden = output.clone()
        vec = torch.tensor(injected_vector, dtype=hidden.dtype, device=hidden.device)
        hidden[0, -1, :] = vec
        return hidden

    handle = target_module.register_forward_hook(_hook)
    try:
        encoded = tokenizer(prompt, return_tensors="pt").to(device)
        with torch.no_grad():
            out_ids = model.generate(
                **encoded,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        new_tokens = out_ids[0, encoded["input_ids"].shape[1] :]
        return str(tokenizer.decode(new_tokens, skip_special_tokens=True)).strip()
    finally:
        handle.remove()
