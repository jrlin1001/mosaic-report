"""Spatial integration tests. Run from the repository root with unittest discovery."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from spatial import run_spatial


ROOT = Path(__file__).resolve().parents[1]


def section(key, **kwargs):
    return dict(dict(id=key, dataset="study", slideName="s01", section=key, patient="p01",
                     x="X", y="Y", um_per_unit=1.0, role="train"), **kwargs)


def table():
    return pd.DataFrame(dict(CellID=[4, 3, 1, 2], X=[0, 2, 4, 12], Y=[0] * 4,
                             A=[True, True, False, False], B=[0, 1, 1, 0],
                             Type=["Mono", "B", "B", "T"]), index=[30, 19, 27, 5])


class SpatialChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def test_independent_sections_and_overrides(self):
        a, b = table(), table()
        b["A"] = 0
        pristine = a.copy()
        cfg = dict(methods=["area", "clusters"], area_gate="A", cluster_gate="B",
                   area_name="Tissue", cluster_name="Group", k=1, border_um=10, link_um=2,
                   size_cutoff=1, overrides={"second": {"size_cutoff": 2}})
        calls = []
        result = run_spatial([(section("first"), a), (section("second"), b)], cfg,
                             self.out, lambda *args: calls.append(args))
        self.assertEqual(calls[-1][0], calls[-1][1])
        pd.testing.assert_frame_equal(a, pristine)
        r, s = result["first"], result["second"]
        self.assertTrue(r.index.equals(a.index))
        self.assertEqual(r.Tissue.tolist(), [1, 1, 2, 0])
        self.assertEqual(r.TDist.tolist(), [-1, -1, 2, 10])
        self.assertEqual(r.Group.tolist(), [0, 1, 1, 0])
        self.assertTrue((s.TDist == -1).all() and (s.Tissue == 0).all() and (s.Group == 0).all())
        clusters = pd.read_csv(self.out / "clusters.csv")
        self.assertEqual(clusters.id.tolist(), ["first"])
        self.assertEqual(clusters.centroid_x_um.tolist(), [3])

    def test_missing_ingredients_skip_only_dependent_methods(self):
        cfg = dict(methods=["area", "clusters"], area_gate="A", cluster_gate="B", k=2,
                   size_cutoff=1, link_um=2, save_dist=False)
        data = table()
        result = run_spatial([(section("a"), data.drop(columns=["A"])),
                              (section("b"), data.drop(columns=["B"]))], cfg, self.out)
        self.assertEqual(list(result["a"]), ["ClusterID"])
        self.assertEqual(list(result["b"]), ["Region"])
        self.assertEqual(pd.read_csv(self.out / "skipped.csv").method.tolist(), ["area", "clusters"])
        self.assertFalse((self.out / "fitted.npz").exists())

    def test_nearest_target_excludes_self_preserves_zero_and_uses_scale(self):
        a = table()
        a["X"] = [0, 0, 4, 12]
        b = a.copy()
        b["B"] = 0
        cfg = dict(methods=["neighbors"], source="A", target="B", radius_um=2,
                   neighbors_k=1, phenotype="Type")
        result = run_spatial([(section("a", um_per_unit=0.5), a), (section("b"), b)], cfg, self.out)
        r = result["a"]
        # Two distinct cells at the same location. Row 1 is both a source and a target.
        np.testing.assert_allclose(r.NearestTarget_um, [0, 2, np.nan, np.nan])
        self.assertEqual(r.RadiusCount.tolist(), [2, 2, 2, 0])
        self.assertEqual(r.RadiusCount_B.tolist(), [2, 1, 1, 0])
        np.testing.assert_allclose(r.RadiusTargetFraction, [1, 0.5, 0.5, np.nan])
        np.testing.assert_allclose(r.RadiusFraction_B, [1, 0.5, 0.5, np.nan])
        self.assertEqual(r.KNNCount.tolist(), [1] * len(a))
        self.assertEqual(r.KNNTargetCount.iloc[:2].tolist(), [1, 0])
        self.assertTrue(result["b"].NearestTarget_um.isna().all())
        self.assertEqual(len(pd.read_csv(self.out / "composition.csv")), 12)
        summary = pd.read_csv(self.out / "neighbors.csv")
        self.assertEqual(summary.within_radius.tolist(), [2, 0])
        self.assertTrue(np.isnan(summary.fraction_within.iloc[1]))

    def test_no_other_neighbor(self):
        data = table().iloc[1:2]
        result = run_spatial([(section("a"), data)],
                             dict(methods=["neighbors"], source="A", target="B"), self.out)["a"]
        self.assertTrue(result.NearestTarget_um.isna().all())
        self.assertEqual(result.KNNCount.iloc[0], 0)
        self.assertTrue(result.KNNTargetFraction.isna().all())

    def test_model_reuse_feature_order_and_training_isolation(self):
        a = table()
        b = a.copy()
        b["A"], b["B"] = 0, 0
        cfg = dict(methods=["lda"], features=["B", "A"], n_topics=2, window_um=4)
        result = run_spatial([(section("train"), a), (section("held", role="apply"), b)],
                             cfg, self.out / "multi")
        self.assertTrue(result["held"].final_topics.isna().all())
        self.assertTrue(result["held"].vote_count.eq(0).all())
        run_spatial([(section("train"), a)], cfg, self.out / "train")
        for name in ("train", "multi"):
            weights = pd.read_csv(self.out / name / "topic_weights.csv", index_col=0)
            self.assertEqual(weights.index.tolist(), ["B", "A"])
            np.testing.assert_allclose(weights.sum(), 1)
        self.assertEqual((self.out / "multi/topic_weights.csv").read_bytes(),
                         (self.out / "train/topic_weights.csv").read_bytes())
        cfg["model_path"] = self.out / "train/fitted.npz"
        reuse = run_spatial([(section("held", role="apply"), a)], cfg, self.out / "reuse")
        pd.testing.assert_frame_equal(result["train"], reuse["held"])
        with self.assertRaisesRegex(ValueError, "features"):
            run_spatial([(section("held"), a)], {**cfg, "features": ["A", "B"]}, self.out / "bad")

    def test_three_complete_exemplar_copies(self):
        data = pd.read_csv(ROOT / "demo/Exemplar-001.csv")
        cfg = json.loads((ROOT / "settings.json").read_text())
        cfg.update(methods=["lda", "area", "clusters", "neighbors"], phenotype="Cluster",
                   source="CD45p", target="ECADp", neighbors_k=10, radius_um=20)
        sections = [(section(f"s{i}", dataset=f"copy{i}", section="F01", role="train" if i < 2 else "apply",
                             x="X_centroid", y="Y_centroid", um_per_unit=.65), data.copy()) for i in range(3)]
        results = run_spatial(sections, cfg, self.out)
        self.assertEqual(sum(map(len, results.values())), 32973)
        for key in ("s1", "s2"):
            pd.testing.assert_frame_equal(results["s0"], results[key])
        summary = pd.read_csv(self.out / "summary.csv")
        for col, expected in dict(cells=10991, area_cells=6121, border_cells=4868, other_cells=2,
                                  clusters=17, clustered_cells=2114, windows=262, within_radius=1680).items():
            self.assertEqual(summary[col].tolist(), [expected] * 3)
        self.assertEqual(len(pd.read_csv(self.out / "windows.csv")), 786)


if __name__ == "__main__":
    unittest.main()
