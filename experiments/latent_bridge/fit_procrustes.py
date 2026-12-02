"""Closed-form Orthogonal Procrustes + Global Scale (W* = sR) cross-model representation mapper.

Implements the Plato's Key linear alignment map (Stanford Hazy Research, Nov 2026):
    M = B^T A = U Sigma V^T
    R = U V^T
    s = tr(Sigma) / ||A||_F^2
    b_hat = s * (R @ a)    [row-vector form: B_hat = s * (A @ R^T)]

Supports:
- Automatic NumPy acceleration when installed, with a pure-Python stdlib one-sided
  Hestenes Jacobi SVD fallback so offline tests run in zero-dependency environments.
- Optional shared-rank SVD/PCA compression (e.g., 256-dim) and mismatched donor/recipient
  hidden dimensions (d_A != d_B).
- Exact conformal orthogonal composition (chaining A -> B -> C).
- Deterministic shuffled-anchor negative control construction.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
from typing import Any, Sequence

try:
    import numpy as _np  # type: ignore[import-not-found]
except ImportError:
    _np = None

Matrix = list[list[float]]


def _as_matrix(rows: Sequence[Sequence[float]]) -> Matrix:
    mat = [[float(v) for v in row] for row in rows]
    if not mat or not mat[0]:
        raise ValueError("Matrix must be non-empty 2D numeric data")
    cols = len(mat[0])
    if any(len(r) != cols for r in mat):
        raise ValueError("All rows in matrix must have equal width")
    return mat


def _transpose(a: Matrix) -> Matrix:
    return [[a[r][c] for r in range(len(a))] for c in range(len(a[0]))]


def _matmul(a: Matrix, b: Matrix) -> Matrix:
    rows, inner, cols = len(a), len(a[0]), len(b[0])
    if inner != len(b):
        raise ValueError(f"Incompatible shapes for matmul: ({rows}x{inner}) vs ({len(b)}x{cols})")
    bt = _transpose(b)
    return [[sum(a[r][k] * bt[c][k] for k in range(inner)) for c in range(cols)] for r in range(rows)]


def _frobenius_norm_sq(a: Matrix) -> float:
    return sum(v * v for row in a for v in row)


def _mean_vector(a: Matrix) -> list[float]:
    n = len(a)
    d = len(a[0])
    return [sum(a[r][c] for r in range(n)) / n for c in range(d)]


def _subtract_mean(a: Matrix, mean: list[float]) -> Matrix:
    return [[row[c] - mean[c] for c in range(len(mean))] for row in a]


def _identity(n: int) -> Matrix:
    return [[1.0 if r == c else 0.0 for c in range(n)] for r in range(n)]


def _jacobi_svd_stdlib(mat: Matrix, *, max_sweeps: int = 80, tol: float = 1e-12) -> tuple[Matrix, list[float], Matrix]:
    """Compute thin SVD M = U diag(S) V^T using one-sided Hestenes Jacobi rotations (pure stdlib).

    Returns:
        U: m x r matrix with orthonormal columns (r = min(m, n))
        S: length-r non-negative singular values sorted descending
        V: n x r matrix with orthonormal columns
    """
    m = len(mat)
    n = len(mat[0])
    transposed = False
    if m < n:
        mat = _transpose(mat)
        m, n = n, m
        transposed = True

    # Work on columns of W (n columns of length m) and V (n columns of length n)
    w_cols: list[list[float]] = [[mat[r][c] for r in range(m)] for c in range(n)]
    v_cols: list[list[float]] = [[1.0 if r == c else 0.0 for r in range(n)] for c in range(n)]

    for _ in range(max_sweeps):
        converged = True
        for p in range(n - 1):
            for q in range(p + 1, n):
                wp = w_cols[p]
                wq = w_cols[q]
                alpha = sum(x * x for x in wp)
                beta = sum(x * x for x in wq)
                gamma = sum(x * y for x, y in zip(wp, wq))
                scale = math.sqrt(alpha * beta)
                if scale == 0.0 or abs(gamma) <= tol * scale:
                    continue
                converged = False
                zeta = (beta - alpha) / (2.0 * gamma)
                t = math.copysign(1.0, zeta) / (abs(zeta) + math.sqrt(1.0 + zeta * zeta))
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = c * t

                w_cols[p] = [c * x - s * y for x, y in zip(wp, wq)]
                w_cols[q] = [s * x + c * y for x, y in zip(wp, wq)]
                vp = v_cols[p]
                vq = v_cols[q]
                v_cols[p] = [c * x - s * y for x, y in zip(vp, vq)]
                v_cols[q] = [s * x + c * y for x, y in zip(vp, vq)]
        if converged:
            break

    norms = [math.sqrt(sum(x * x for x in col)) for col in w_cols]
    order = sorted(range(n), key=lambda idx: norms[idx], reverse=True)
    sing_vals = [norms[idx] for idx in order]
    v_sorted = [v_cols[idx] for idx in order]

    u_cols: list[list[float]] = []
    for idx, sigma in zip(order, sing_vals):
        if sigma > tol:
            u_cols.append([x / sigma for x in w_cols[idx]])
        else:
            u_cols.append([])

    # Complete any zero-singular-value columns of U via modified Gram-Schmidt
    for j in range(n):
        if u_cols[j]:
            continue
        for basis_idx in range(m):
            cand = [1.0 if i == basis_idx else 0.0 for i in range(m)]
            for prev in u_cols:
                if not prev:
                    continue
                proj = sum(x * y for x, y in zip(cand, prev))
                cand = [x - proj * y for x, y in zip(cand, prev)]
            norm = math.sqrt(sum(x * x for x in cand))
            if norm > 1e-8:
                u_cols[j] = [x / norm for x in cand]
                break
        if not u_cols[j]:
            u_cols[j] = [1.0 if i == j else 0.0 for i in range(m)]

    # Convert column lists back to row-major matrices U (m x n) and V (n x n)
    u_mat = [[u_cols[c][r] for c in range(n)] for r in range(m)]
    v_mat = [[v_sorted[c][r] for c in range(n)] for r in range(n)]
    if transposed:
        # M^T = U S V^T  =>  M = V S U^T
        return v_mat, sing_vals, u_mat
    return u_mat, sing_vals, v_mat


def _svd(mat: Matrix, *, prefer_numpy: bool = True) -> tuple[Matrix, list[float], Matrix, str]:
    """Compute thin SVD returning (U, S, V, backend_name)."""
    if prefer_numpy and _np is not None:
        arr = _np.asarray(mat, dtype=float)
        u, s, vt = _np.linalg.svd(arr, full_matrices=False)
        return u.tolist(), [float(x) for x in s.tolist()], vt.T.tolist(), "numpy"
    u_m, s_l, v_m = _jacobi_svd_stdlib(mat)
    return u_m, s_l, v_m, "stdlib"


@dataclass
class ProcrustesMap:
    """Linear cross-model map W* = s * R with optional PCA/SVD subspace bases and centering."""

    rotation: Matrix  # k x k orthogonal matrix R
    scale: float  # global positive scalar s
    source_dim: int
    target_dim: int
    rank: int
    source_mean: list[float]
    target_mean: list[float]
    source_basis: Matrix | None = None  # d_A x k (None when identity)
    target_basis: Matrix | None = None  # d_B x k (None when identity)
    centered: bool = False
    backend: str = "stdlib"
    metadata: dict[str, Any] | None = None

    def transform(self, states: Sequence[Sequence[float]], *, prefer_numpy: bool = True) -> Matrix:
        """Map donor hidden states (N x d_A) into recipient space (N x d_B)."""
        x = _as_matrix(states)
        if len(x[0]) != self.source_dim:
            raise ValueError(f"Expected source dim {self.source_dim}, got {len(x[0])}")

        if prefer_numpy and _np is not None:
            arr = _np.asarray(x, dtype=float)
            if self.centered:
                arr = arr - _np.asarray(self.source_mean, dtype=float)
            if self.source_basis is not None:
                arr = arr @ _np.asarray(self.source_basis, dtype=float)
            rot = _np.asarray(self.rotation, dtype=float)
            out = (self.scale * arr) @ rot.T
            if self.target_basis is not None:
                out = out @ _np.asarray(self.target_basis, dtype=float).T
            if self.centered:
                out = out + _np.asarray(self.target_mean, dtype=float)
            return out.tolist()

        cur = _subtract_mean(x, self.source_mean) if self.centered else x
        if self.source_basis is not None:
            cur = _matmul(cur, self.source_basis)
        rot_t = _transpose(self.rotation)
        mapped = _matmul(cur, rot_t)
        mapped = [[self.scale * v for v in row] for row in mapped]
        if self.target_basis is not None:
            mapped = _matmul(mapped, _transpose(self.target_basis))
        if self.centered:
            mapped = [[row[c] + self.target_mean[c] for c in range(self.target_dim)] for row in mapped]
        return mapped

    def to_dict(self) -> dict[str, Any]:
        return {
            "rotation": self.rotation,
            "scale": self.scale,
            "source_dim": self.source_dim,
            "target_dim": self.target_dim,
            "rank": self.rank,
            "source_mean": self.source_mean,
            "target_mean": self.target_mean,
            "source_basis": self.source_basis,
            "target_basis": self.target_basis,
            "centered": self.centered,
            "backend": self.backend,
            "metadata": self.metadata or {},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProcrustesMap:
        return cls(
            rotation=_as_matrix(data["rotation"]),
            scale=float(data["scale"]),
            source_dim=int(data["source_dim"]),
            target_dim=int(data["target_dim"]),
            rank=int(data["rank"]),
            source_mean=[float(v) for v in data["source_mean"]],
            target_mean=[float(v) for v in data["target_mean"]],
            source_basis=_as_matrix(data["source_basis"]) if data.get("source_basis") is not None else None,
            target_basis=_as_matrix(data["target_basis"]) if data.get("target_basis") is not None else None,
            centered=bool(data.get("centered", False)),
            backend=str(data.get("backend", "stdlib")),
            metadata=dict(data.get("metadata") or {}),
        )

    def save_json(self, path: str | Path) -> Path:
        dest = Path(path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        return dest

    @classmethod
    def load_json(cls, path: str | Path) -> ProcrustesMap:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def fit_procrustes_map(
    source_states: Sequence[Sequence[float]],
    target_states: Sequence[Sequence[float]],
    *,
    pca_dim: int | None = None,
    center: bool = False,
    prefer_numpy: bool = True,
    metadata: dict[str, Any] | None = None,
) -> ProcrustesMap:
    """Fit closed-form Orthogonal Procrustes + global scale (W* = sR) mapping source -> target."""
    a_raw = _as_matrix(source_states)
    b_raw = _as_matrix(target_states)
    if len(a_raw) != len(b_raw):
        raise ValueError(f"Anchor counts must match: source={len(a_raw)}, target={len(b_raw)}")

    n_samples = len(a_raw)
    d_a = len(a_raw[0])
    d_b = len(b_raw[0])
    src_mean = _mean_vector(a_raw) if center else [0.0] * d_a
    tgt_mean = _mean_vector(b_raw) if center else [0.0] * d_b
    a = _subtract_mean(a_raw, src_mean) if center else a_raw
    b = _subtract_mean(b_raw, tgt_mean) if center else b_raw

    need_projection = (pca_dim is not None) or (d_a != d_b)
    src_basis: Matrix | None = None
    tgt_basis: Matrix | None = None
    backend = "numpy" if (prefer_numpy and _np is not None) else "stdlib"

    if need_projection:
        max_rank = min(n_samples, d_a, d_b)
        rank = max_rank if pca_dim is None else min(int(pca_dim), max_rank)
        if rank <= 0:
            raise ValueError(f"pca_dim must be >= 1 (got {pca_dim})")
        _, _, va_full, backend = _svd(a, prefer_numpy=prefer_numpy)
        _, _, vb_full, _ = _svd(b, prefer_numpy=prefer_numpy)
        src_basis = [[va_full[r][c] for c in range(rank)] for r in range(d_a)]
        tgt_basis = [[vb_full[r][c] for c in range(rank)] for r in range(d_b)]
        a_proj = _matmul(a, src_basis)
        b_proj = _matmul(b, tgt_basis)
    else:
        rank = d_a
        a_proj = a
        b_proj = b

    denom = _frobenius_norm_sq(a_proj)
    if denom <= 1e-18:
        raise ValueError("Source anchor states have near-zero Frobenius norm")

    # Cross-covariance M = B^T A (rank x rank)
    if prefer_numpy and _np is not None:
        a_np = _np.asarray(a_proj, dtype=float)
        b_np = _np.asarray(b_proj, dtype=float)
        m_np = b_np.T @ a_np
        u_np, s_np, vt_np = _np.linalg.svd(m_np, full_matrices=False)
        r_mat = (u_np @ vt_np).tolist()
        trace_sigma = float(_np.sum(s_np))
        backend = "numpy"
    else:
        m_mat = _matmul(_transpose(b_proj), a_proj)
        u_mat, s_vals, v_mat, backend = _svd(m_mat, prefer_numpy=False)
        r_mat = _matmul(u_mat, _transpose(v_mat))
        trace_sigma = sum(s_vals)

    scale = trace_sigma / denom
    meta = dict(metadata or {})
    meta.setdefault("anchor_count", n_samples)
    meta.setdefault("trace_sigma", round(trace_sigma, 6))
    return ProcrustesMap(
        rotation=r_mat,
        scale=float(scale),
        source_dim=d_a,
        target_dim=d_b,
        rank=rank,
        source_mean=src_mean,
        target_mean=tgt_mean,
        source_basis=src_basis,
        target_basis=tgt_basis,
        centered=center,
        backend=backend,
        metadata=meta,
    )


def build_shuffled_control(
    source_states: Sequence[Sequence[float]],
    target_states: Sequence[Sequence[float]],
    *,
    seed: int = 42,
    pca_dim: int | None = None,
    center: bool = False,
    prefer_numpy: bool = True,
) -> ProcrustesMap:
    """Negative control: fit Procrustes on randomly shuffled anchor pairings (destroys alignment)."""
    a = _as_matrix(source_states)
    b = _as_matrix(target_states)
    if len(a) != len(b):
        raise ValueError("Anchor counts must match for shuffled control")
    if len(b) < 2:
        raise ValueError("Need at least 2 anchors to build a shuffled negative control")
    indices = list(range(len(b)))
    rng = random.Random(seed)
    rng.shuffle(indices)
    if indices == list(range(len(b))):
        indices.append(indices.pop(0))
    shuffled_b = [b[i] for i in indices]
    return fit_procrustes_map(
        a,
        shuffled_b,
        pca_dim=pca_dim,
        center=center,
        prefer_numpy=prefer_numpy,
        metadata={"control": "shuffled_anchors", "seed": seed},
    )


def compose_maps(map_ab: ProcrustesMap, map_bc: ProcrustesMap) -> ProcrustesMap:
    """Compose two full-space uncentered maps A -> B and B -> C into A -> C: W_AC = (s_BC*s_AB)(R_BC R_AB)."""
    if map_ab.target_dim != map_bc.source_dim:
        raise ValueError(
            f"Incompatible chain dimensions: map_ab.target_dim={map_ab.target_dim} != map_bc.source_dim={map_bc.source_dim}"
        )
    if map_ab.centered or map_bc.centered:
        raise ValueError("Direct closed-form compose_maps requires uncentered maps; apply sequentially instead")
    if map_ab.source_basis is not None or map_ab.target_basis is not None or map_bc.source_basis is not None or map_bc.target_basis is not None:
        raise ValueError("Direct closed-form compose_maps requires full-rank same-dimension maps; apply sequentially instead")
    r_ac = _matmul(map_bc.rotation, map_ab.rotation)
    s_ac = map_bc.scale * map_ab.scale
    return ProcrustesMap(
        rotation=r_ac,
        scale=float(s_ac),
        source_dim=map_ab.source_dim,
        target_dim=map_bc.target_dim,
        rank=map_ab.rank,
        source_mean=[0.0] * map_ab.source_dim,
        target_mean=[0.0] * map_bc.target_dim,
        centered=False,
        backend=map_bc.backend,
        metadata={"composed": True},
    )


def cosine_similarity_mean(predicted: Sequence[Sequence[float]], target: Sequence[Sequence[float]]) -> float:
    """Mean row-wise cosine similarity between predicted and target representation matrices."""
    p = _as_matrix(predicted)
    t = _as_matrix(target)
    if len(p) != len(t) or len(p[0]) != len(t[0]):
        raise ValueError("Matrices must have identical shape for cosine similarity")
    sims: list[float] = []
    for rp, rt in zip(p, t):
        dot = sum(x * y for x, y in zip(rp, rt))
        np_v = math.sqrt(sum(x * x for x in rp))
        nt_v = math.sqrt(sum(y * y for y in rt))
        sims.append(dot / (np_v * nt_v) if (np_v > 1e-12 and nt_v > 1e-12) else 0.0)
    return sum(sims) / len(sims)


def relative_frobenius_error(predicted: Sequence[Sequence[float]], target: Sequence[Sequence[float]]) -> float:
    """Compute ||predicted - target||_F / ||target||_F."""
    p = _as_matrix(predicted)
    t = _as_matrix(target)
    if len(p) != len(t) or len(p[0]) != len(t[0]):
        raise ValueError("Matrices must have identical shape for Frobenius error")
    diff_sq = sum((x - y) ** 2 for rp, rt in zip(p, t) for x, y in zip(rp, rt))
    tgt_sq = _frobenius_norm_sq(t)
    if tgt_sq <= 1e-18:
        return math.sqrt(diff_sq)
    return math.sqrt(diff_sq / tgt_sq)


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fit or compose Orthogonal Procrustes + Global Scale maps.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fit = sub.add_parser("fit", help="Fit W* = sR from donor and recipient anchor JSON files")
    p_fit.add_argument("--source", required=True, help="JSON file containing {'states': [[...], ...]}")
    p_fit.add_argument("--target", required=True, help="JSON file containing {'states': [[...], ...]}")
    p_fit.add_argument("--out", required=True, help="Output JSON path for fitted ProcrustesMap")
    p_fit.add_argument("--pca-dim", type=int, default=None, help="Optional shared SVD/PCA rank (e.g. 256)")
    p_fit.add_argument("--center", action="store_true", help="Subtract anchor mean before fitting")
    p_fit.add_argument("--shuffled-control", action="store_true", help="Fit shuffled negative control map instead")
    p_fit.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    if args.command == "fit":
        src_data = json.loads(Path(args.source).read_text(encoding="utf-8"))
        tgt_data = json.loads(Path(args.target).read_text(encoding="utf-8"))
        src_states = src_data["states"] if isinstance(src_data, dict) else src_data
        tgt_states = tgt_data["states"] if isinstance(tgt_data, dict) else tgt_data
        if args.shuffled_control:
            pmap = build_shuffled_control(
                src_states, tgt_states, seed=args.seed, pca_dim=args.pca_dim, center=args.center
            )
        else:
            pmap = fit_procrustes_map(src_states, tgt_states, pca_dim=args.pca_dim, center=args.center)
        out_path = pmap.save_json(args.out)
        pred = pmap.transform(src_states)
        print(
            json.dumps(
                {
                    "saved": str(out_path),
                    "backend": pmap.backend,
                    "rank": pmap.rank,
                    "scale": round(pmap.scale, 6),
                    "anchor_cosine": round(cosine_similarity_mean(pred, tgt_states), 4),
                    "anchor_rel_frob_err": round(relative_frobenius_error(pred, tgt_states), 4),
                },
                indent=2,
            )
        )
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
