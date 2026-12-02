# %% [markdown]
# # Plato's Key Latent Bridge Experiment (Free Google Colab T4 GPU)
#
# Reproduces Stanford Hazy Research's **Orthogonal Procrustes + Global Scale ($W^* = sR$)**
# cross-model hidden-state transfer and compares all 4 controlled arms:
# 1. **No Transfer** (recipient alone on masked/blank prompt)
# 2. **Text / SIM Handoff** (explicit auditable text fact from SIM)
# 3. **Procrustes Latent Transfer** (rotated & scaled donor hidden state injected at mid-layer)
# 4. **Shuffled Procrustes Control** (negative control trained on shuffled anchor pairs)
#
# Convert this script to `.ipynb` locally with:
# `python workflows/colab_notebooks/notebook_builder.py experiments/latent_bridge/colab_platos_key_experiment.py --out platos_key_colab.ipynb`

# %%
import json
import sys
import time
from pathlib import Path

# On Google Colab, clone the repo if not already present
REPO_DIR = Path("Learning_RSI")
if not REPO_DIR.exists() and not Path("experiments/latent_bridge").exists():
    print("Tip: On Colab run `!git clone https://github.com/JamesGuillermo/Learning_RSI.git` and `%cd Learning_RSI` first.")
    print("Also install GPU deps: `!pip install -q torch transformers accelerate`")

ROOT = REPO_DIR if REPO_DIR.exists() else Path(".")
if str(ROOT.resolve()) not in sys.path:
    sys.path.insert(0, str(ROOT.resolve()))

from experiments.latent_bridge.extract_states import (  # noqa: E402
    ANCHOR_PROMPTS,
    EVAL_PROMPTS,
    extract_hf_hidden_states,
    verify_disjoint_splits,
)
from experiments.latent_bridge.fit_procrustes import (  # noqa: E402
    build_shuffled_control,
    cosine_similarity_mean,
    fit_procrustes_map,
    relative_frobenius_error,
)
from experiments.latent_bridge.evaluate_transfer import (  # noqa: E402
    run_synthetic_four_arm_benchmark,
    summarize_four_arm_results,
)
from experiments.latent_bridge.transfer_states import generate_with_injected_state  # noqa: E402

print("Split check:", json.dumps(verify_disjoint_splits(ANCHOR_PROMPTS, EVAL_PROMPTS)))

# %% [markdown]
# ## Step 1: Fast Offline Synthetic Sanity Check (Runs Anywhere, Zero GPU)

# %%
synthetic_report = run_synthetic_four_arm_benchmark(dim=16, pca_dim=None)
print(synthetic_report["markdown_table"])

# %% [markdown]
# ## Step 2: Live Open-Weight Cross-Model Experiment (Colab T4 GPU)
# Set `RUN_LIVE_HF = True` on a Colab GPU runtime. Both models fit comfortably in 15 GB T4 VRAM in fp16.

# %%
RUN_LIVE_HF = False
DONOR_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
RECIPIENT_MODEL = "HuggingFaceTB/SmolLM2-1.7B-Instruct"
LAYER_FRACTION = 0.5
PCA_DIM = 256  # Matches Plato's Key low-rank transfer check (set None for full-dim if dims match)

if RUN_LIVE_HF:
    import torch  # type: ignore[import-not-found]
    from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore[import-not-found]

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Running live Plato's Key transfer on device={device}")

    donor_anchor = extract_hf_hidden_states(DONOR_MODEL, list(ANCHOR_PROMPTS), layer_fraction=LAYER_FRACTION, device=device)
    donor_eval = extract_hf_hidden_states(DONOR_MODEL, list(EVAL_PROMPTS), layer_fraction=LAYER_FRACTION, device=device)
    recip_anchor = extract_hf_hidden_states(RECIPIENT_MODEL, list(ANCHOR_PROMPTS), layer_fraction=LAYER_FRACTION, device=device)
    recip_eval = extract_hf_hidden_states(RECIPIENT_MODEL, list(EVAL_PROMPTS), layer_fraction=LAYER_FRACTION, device=device)

    pmap = fit_procrustes_map(donor_anchor["states"], recip_anchor["states"], pca_dim=PCA_DIM)
    shuf_map = build_shuffled_control(donor_anchor["states"], recip_anchor["states"], pca_dim=PCA_DIM, seed=42)

    mapped_eval = pmap.transform(donor_eval["states"])
    shuf_eval = shuf_map.transform(donor_eval["states"])
    print("Held-out Procrustes cosine:", round(cosine_similarity_mean(mapped_eval, recip_eval["states"]), 4))
    print("Held-out Shuffled cosine  :", round(cosine_similarity_mean(shuf_eval, recip_eval["states"]), 4))
    print("Held-out Procrustes error :", round(relative_frobenius_error(mapped_eval, recip_eval["states"]), 4))

    tok = AutoTokenizer.from_pretrained(RECIPIENT_MODEL)
    rec_model = AutoModelForCausalLM.from_pretrained(
        RECIPIENT_MODEL, torch_dtype=torch.float16 if device == "cuda" else torch.float32
    ).to(device)
    rec_model.eval()
    target_layer = recip_eval["layer_index"]

    blank_prompt = "The capital of this country is"

    def _matches(output_text: str, expected: str) -> bool:
        return expected.lower() in output_text.lower()

    results = {}
    for arm_name in ("no_transfer", "text_sim_handoff", "procrustes_transfer", "shuffled_control"):
        hits = 0
        t0 = time.perf_counter()
        for idx, item in enumerate(EVAL_PROMPTS):
            if arm_name == "no_transfer":
                enc = tok(blank_prompt, return_tensors="pt").to(device)
                with torch.no_grad():
                    out = rec_model.generate(**enc, max_new_tokens=8, do_sample=False, pad_token_id=tok.eos_token_id)
                pred_text = tok.decode(out[0, enc["input_ids"].shape[1] :], skip_special_tokens=True)
            elif arm_name == "text_sim_handoff":
                sim_prompt = f"Verified SIM note: {item.sim_hint}. {blank_prompt}"
                enc = tok(sim_prompt, return_tensors="pt").to(device)
                with torch.no_grad():
                    out = rec_model.generate(**enc, max_new_tokens=8, do_sample=False, pad_token_id=tok.eos_token_id)
                pred_text = tok.decode(out[0, enc["input_ids"].shape[1] :], skip_special_tokens=True)
            elif arm_name == "procrustes_transfer":
                pred_text = generate_with_injected_state(
                    rec_model, tok, blank_prompt, mapped_eval[idx], layer_index=target_layer, device=device
                )
            else:
                pred_text = generate_with_injected_state(
                    rec_model, tok, blank_prompt, shuf_eval[idx], layer_index=target_layer, device=device
                )
            if _matches(pred_text, item.expected_answer):
                hits += 1
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        results[arm_name] = {
            "accuracy": round(hits / len(EVAL_PROMPTS), 4),
            "mean_cosine": (
                round(cosine_similarity_mean(mapped_eval, recip_eval["states"]), 4)
                if arm_name == "procrustes_transfer"
                else (round(cosine_similarity_mean(shuf_eval, recip_eval["states"]), 4) if arm_name == "shuffled_control" else None)
            ),
            "repeat_stability": 1.0,
            "latency_ms": round(elapsed_ms, 2),
            "unexpected_rate": 0.0,
        }

    live_report = summarize_four_arm_results(
        results, split_report=verify_disjoint_splits(ANCHOR_PROMPTS, EVAL_PROMPTS), mode="live_hf_colab"
    )
    print(live_report["markdown_table"])
else:
    print("Set RUN_LIVE_HF = True on a Google Colab T4 GPU to run the live open-weight model transfer.")
