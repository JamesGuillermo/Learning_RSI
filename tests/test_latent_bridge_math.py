"""Offline unit tests for the isolated Plato's Key latent_bridge research lab (zero GPU / zero downloads)."""

from __future__ import annotations

import math
from pathlib import Path
import random
import tempfile
import unittest

from experiments.latent_bridge.evaluate_transfer import (
    _random_orthogonal_matrix,
    run_synthetic_four_arm_benchmark,
)
from experiments.latent_bridge.extract_states import ANCHOR_PROMPTS, EVAL_PROMPTS, verify_disjoint_splits
from experiments.latent_bridge.fit_procrustes import (
    ProcrustesMap,
    build_shuffled_control,
    compose_maps,
    cosine_similarity_mean,
    fit_procrustes_map,
    relative_frobenius_error,
)
from experiments.latent_bridge.transfer_states import apply_chained_maps
from workflows.colab_notebooks.notebook_builder import build_colab_notebook, validate_notebook_syntax

REPO_ROOT = Path(__file__).resolve().parents[1]


def _apply_true_transform(rows: list[list[float]], rot: list[list[float]], scale: float) -> list[list[float]]:
    return [[scale * sum(row[k] * rot[c][k] for k in range(len(row))) for c in range(len(rot))] for row in rows]


class LatentBridgeMathTests(unittest.TestCase):
    def test_procrustes_recovers_exact_rotation_and_scale_stdlib(self) -> None:
        rng = random.Random(101)
        dim = 8
        a_train = [[rng.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(20)]
        a_test = [[rng.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(10)]
        true_rot = _random_orthogonal_matrix(dim, seed=7)
        true_scale = 3.25
        b_train = _apply_true_transform(a_train, true_rot, true_scale)
        b_test = _apply_true_transform(a_test, true_rot, true_scale)

        pmap = fit_procrustes_map(a_train, b_train, prefer_numpy=False)
        self.assertEqual(pmap.backend, "stdlib")
        self.assertAlmostEqual(pmap.scale, true_scale, places=5)

        pred = pmap.transform(a_test, prefer_numpy=False)
        cos = cosine_similarity_mean(pred, b_test)
        err = relative_frobenius_error(pred, b_test)
        self.assertGreater(cos, 0.9999)
        self.assertLess(err, 1e-6)

        # Round-trip JSON persistence
        with tempfile.TemporaryDirectory() as tmp:
            path = pmap.save_json(Path(tmp) / "map.json")
            reloaded = ProcrustesMap.load_json(path)
            self.assertGreater(cosine_similarity_mean(reloaded.transform(a_test, prefer_numpy=False), b_test), 0.9999)

    def test_procrustes_cross_dimension_pca_projection(self) -> None:
        rng = random.Random(202)
        rank = 5
        d_a, d_b = 10, 8
        # Build shared rank-5 latent factors embedded in different dimensional spaces via orthonormal columns
        latent_train = [[rng.gauss(0.0, 1.0) for _ in range(rank)] for _ in range(24)]
        latent_test = [[rng.gauss(0.0, 1.0) for _ in range(rank)] for _ in range(10)]
        basis_a = [row[:rank] for row in _random_orthogonal_matrix(d_a, seed=11)]  # d_a x rank
        basis_b = [row[:rank] for row in _random_orthogonal_matrix(d_b, seed=29)]  # d_b x rank

        def _embed(z: list[list[float]], basis: list[list[float]], scale: float) -> list[list[float]]:
            d_out = len(basis)
            return [[scale * sum(row[k] * basis[c][k] for k in range(rank)) for c in range(d_out)] for row in z]

        a_train = _embed(latent_train, basis_a, 1.0)
        b_train = _embed(latent_train, basis_b, 2.0)
        a_test = _embed(latent_test, basis_a, 1.0)
        b_test = _embed(latent_test, basis_b, 2.0)

        pmap = fit_procrustes_map(a_train, b_train, pca_dim=rank, prefer_numpy=False)
        self.assertEqual(pmap.source_dim, d_a)
        self.assertEqual(pmap.target_dim, d_b)
        self.assertEqual(pmap.rank, rank)
        pred = pmap.transform(a_test, prefer_numpy=False)
        self.assertGreater(cosine_similarity_mean(pred, b_test), 0.999)
        self.assertLess(relative_frobenius_error(pred, b_test), 1e-4)

    def test_chaining_a_to_b_to_c_and_shuffled_control(self) -> None:
        rng = random.Random(303)
        dim = 6
        a_train = [[rng.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(20)]
        a_test = [[rng.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(10)]
        rot_ab = _random_orthogonal_matrix(dim, seed=31)
        rot_bc = _random_orthogonal_matrix(dim, seed=47)
        b_train = _apply_true_transform(a_train, rot_ab, 1.8)
        c_train = _apply_true_transform(b_train, rot_bc, 0.75)
        b_test = _apply_true_transform(a_test, rot_ab, 1.8)
        c_test = _apply_true_transform(b_test, rot_bc, 0.75)

        map_ab = fit_procrustes_map(a_train, b_train, prefer_numpy=False)
        map_bc = fit_procrustes_map(b_train, c_train, prefer_numpy=False)
        map_ac = compose_maps(map_ab, map_bc)

        pred_composed = map_ac.transform(a_test, prefer_numpy=False)
        pred_chained = apply_chained_maps(a_test, [map_ab, map_bc], prefer_numpy=False)
        self.assertGreater(cosine_similarity_mean(pred_composed, c_test), 0.9999)
        self.assertGreater(cosine_similarity_mean(pred_chained, c_test), 0.9999)
        self.assertAlmostEqual(map_ac.scale, 1.8 * 0.75, places=5)

        # Shuffled negative control must degrade sharply compared to true alignment
        shuf_ab = build_shuffled_control(a_train, b_train, seed=99, prefer_numpy=False)
        shuf_cos = cosine_similarity_mean(shuf_ab.transform(a_test, prefer_numpy=False), b_test)
        self.assertLess(shuf_cos, 0.45)
        self.assertTrue(math.isfinite(shuf_cos))

    def test_disjoint_splits_and_four_arm_benchmark(self) -> None:
        split = verify_disjoint_splits(ANCHOR_PROMPTS, EVAL_PROMPTS)
        self.assertTrue(split["ok"])
        self.assertEqual(split["entity_overlap"], [])
        self.assertEqual(split["answer_overlap"], [])

        report = run_synthetic_four_arm_benchmark(dim=10, noise_std=0.03, prefer_numpy=False)
        arms = report["arms"]
        self.assertGreater(arms["procrustes_transfer"]["mean_cosine"], 0.98)
        self.assertEqual(arms["procrustes_transfer"]["accuracy"], 1.0)
        self.assertEqual(arms["text_sim_handoff"]["accuracy"], 1.0)
        self.assertLess(arms["shuffled_control"]["mean_cosine"], 0.45)
        self.assertLess(arms["shuffled_control"]["accuracy"], arms["procrustes_transfer"]["accuracy"])
        self.assertIn("Procrustes Latent Transfer", report["markdown_table"])

    def test_colab_notebook_script_builds_valid_ipynb(self) -> None:
        script = REPO_ROOT / "experiments" / "latent_bridge" / "colab_platos_key_experiment.py"
        self.assertTrue(script.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            out_nb = build_colab_notebook(script, Path(tmp) / "platos_key.ipynb", title="Plato's Key Lab")
            errors = validate_notebook_syntax(out_nb)
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
