# Plato's Key Latent Bridge Lab (`experiments/latent_bridge/`)

> **Strict Separation:** This directory is an **optional, isolated research lab**. It does **not** add any runtime dependencies to `crsi-kit` (core stays 100% zero-dependency Python 3.11+ stdlib) and does **not** replace `sim_ledger.json`.

---

## Why This Lab Exists (and Why It Stays Separate from `crsi-kit` Core)

Stanford Hazy Research's [**Plato's Key**](https://hazyresearch.stanford.edu/blog/2026-11-25-platos-key) (Nov 25, 2026) demonstrated that different open-weight LLMs (Qwen, Llama, Gemma, SmolLM, etc.) organize internal hidden-state representations with nearly identical geometry up to an **orthogonal rotation and global scalar scale**:

$$W^* = s R, \qquad M = B^T A = U \Sigma V^T, \qquad R = U V^T, \qquad s = \frac{\mathrm{tr}(\Sigma)}{\|A\|_F^2}$$

- **What this lab reproduces:** Closed-form Orthogonal Procrustes + Global Scale alignment, optional SVD/PCA subspace compression (e.g. `256`-dim), $A \to B \to C$ map chaining, strict anchor-vs-eval disjoint splits, and a **4-arm controlled benchmark** comparing:
  1. **No Transfer** (baseline)
  2. **Text / SIM Handoff** (explicit human-readable & auditable memory)
  3. **Procrustes Latent Transfer** ($W^* = s R$)
  4. **Shuffled Procrustes Control** (negative control with randomly permuted anchors)
- **Why SIM (`sim_ledger.json`) remains primary for `crsi-kit`:**
  - Hosted coding models (Gemini, Claude, GPT) do **not** expose internal hidden-state tensors or mid-layer activation injection hooks.
  - Engineering teams require **human-auditable, Git-diffable, security-gated** memory (`sim_ledger.json`) rather than opaque latent vectors.
  - Where open-weight local models *are* available, this lab lets you test empirically whether latent state transfer adds value over (or alongside) explicit SIM text handoff.

---

## Quickstart 1 — Instant Offline Math Benchmark (Zero GPU, Zero Dependencies)

Runs cleanly anywhere using pure-Python stdlib (or auto-accelerated with `numpy` if installed):

```bash
python experiments/latent_bridge/evaluate_transfer.py
python -m unittest tests/test_latent_bridge_math.py -v
```

---

## Quickstart 2 — Free Google Colab T4 GPU (Real Open-Weight Models)

Generate a ready-to-upload Colab `.ipynb` notebook with `crsi-kit`'s built-in builder:

```bash
python workflows/colab_notebooks/notebook_builder.py \
  experiments/latent_bridge/colab_platos_key_experiment.py \
  --out platos_key_colab.ipynb \
  --title "Platos Key 4-Arm Transfer Lab"
```

1. Upload `platos_key_colab.ipynb` to [Google Colab](https://colab.research.google.com/).
2. Select **Runtime → Change runtime type → T4 GPU**.
3. Run `!git clone https://github.com/JamesGuillermo/Learning_RSI.git && %cd Learning_RSI && pip install -q torch transformers accelerate`.
4. Flip `RUN_LIVE_HF = True` in Step 2 and run all cells to measure live cross-model transfer (`Qwen2.5-1.5B-Instruct` → `SmolLM2-1.7B-Instruct` or any two HF causal LMs).

---

## Files

| File | Role |
| :--- | :--- |
| `fit_procrustes.py` | Closed-form $W^* = sR$ (NumPy + stdlib Jacobi SVD fallback), PCA/SVD rank compression, $A \to B \to C$ composition, shuffled control, JSON save/load & CLI |
| `extract_states.py` | Disjoint 24-anchor / 12-eval factual prompt sets + leak verifier + lazy HuggingFace hidden-state extractor |
| `transfer_states.py` | Batch donor→recipient transformation, chained maps, and PyTorch mid-layer injection hook |
| `evaluate_transfer.py` | 4-arm controlled evaluator (No Transfer vs. Text/SIM vs. Procrustes vs. Shuffled Control) with JSON & Markdown scorecard |
| `colab_platos_key_experiment.py` | `# %%` Colab T4 notebook script for live open-weight model transfer |
