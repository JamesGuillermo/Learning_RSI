"""Optional isolated research lab reproducing Plato's Key (Orthogonal Procrustes + Global Scale).

Strictly decoupled from `crsi_kit/` core so `crsi-kit` remains 100% zero-dependency stdlib.
"""

from experiments.latent_bridge.fit_procrustes import (
    ProcrustesMap,
    build_shuffled_control,
    compose_maps,
    cosine_similarity_mean,
    fit_procrustes_map,
    relative_frobenius_error,
)

__all__ = [
    "ProcrustesMap",
    "build_shuffled_control",
    "compose_maps",
    "cosine_similarity_mean",
    "fit_procrustes_map",
    "relative_frobenius_error",
]
