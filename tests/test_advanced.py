"""Check pooled embeddings, section-scoped graph statistics and permutation inference."""
import importlib.util
import json
import unittest

import numpy as np
import pandas as pd

from advanced import analyze


def fixture(section="one"):
    meta = dict(id=section, dataset="D", slideName="S", section=section, x="X", y="Y", um_per_unit=.5)
    data = pd.DataFrame(dict(CellID=[2, 3, 1, 4], X=[0, 6, 0, 100], Y=[0, 0, 8, 100],
                             kind=["A", "A", "B", "B"], x1=[0, 1, 2, 7], x2=[2, 1, 1, 4]),
                        index=[12, 5, 4, 8])
    return meta, data


class Advanced(unittest.TestCase):
    def test_pooled_pca(self):
        a, b = fixture(), fixture("two")
        b[1]["x1"] += 10
        original = a[1].copy()
        out, report = analyze([a, b], dict(methods=["pca"], features=["x1", "x2"]))
        self.assertTrue(out["one"].index.equals(original.index))
        self.assertAlmostEqual(pd.concat(out.values()).PCA1.mean(), 0)
        self.assertGreater(abs(out["one"].PCA1.mean()), .1)
        first = report["pca"][0]
        self.assertAlmostEqual(first["variance1"] + first["variance2"], 1)
        pd.testing.assert_frame_equal(original, a[1])
        json.dumps(report, allow_nan=False)

    def test_graph_counts_and_permutation_reproducibility(self):
        a, b = fixture(), fixture("two")
        b[0]["um_per_unit"] = 1
        cfg = dict(methods=["interaction"], phenotype="kind", cutoff_um=5, permutations=99, seed=0)
        out, report = analyze([a, b], cfg)
        self.assertEqual(report, analyze([a, b], cfg)[1])
        self.assertEqual(out["one"].DelaunayDegree.tolist(), [2, 2, 2, 0])
        np.testing.assert_allclose(out["one"].DelaunayMean_um, [3.5, 4, 4.5, np.nan])
        self.assertTrue(out["two"].DelaunayDegree.eq(0).all())
        rows = report["interaction"]
        self.assertEqual([r["observed"] for r in rows], [1, 2, 0, 0, 0, 0])
        self.assertEqual([r["expected"] for r in rows], [.5, 2, .5, 0, 0, 0])
        for pair in rows:
            self.assertTrue(.01 <= pair["p_value"] <= pair["q_value"] <= 1)
        json.dumps(report, allow_nan=False)

    def test_one_dimensional_graph_and_validation(self):
        a = fixture()
        a[1]["Y"] = 0
        a[1]["X"] = [0, 1, 2, 3]
        out, report = analyze([a], dict(methods=["delaunay"]))
        self.assertEqual(out["one"].DelaunayDegree.tolist(), [1, 2, 2, 1])
        self.assertEqual(report["delaunay"][0]["edges"], 3)
        with self.assertRaisesRegex(ValueError, "permutations"):
            analyze([a], dict(methods=["interaction"], phenotype="kind"))
        with self.assertRaisesRegex(ValueError, "perplexity|Perplexity"):
            analyze([a], dict(methods=["tsne"], features=["x1", "x2"]))
        a[1]["X"] = 0
        with self.assertRaisesRegex(ValueError, "distinct"):
            analyze([a], dict(methods=["delaunay"]))

    def test_tsne(self):
        out, _ = analyze([fixture()], dict(methods=["tsne"], features=["x1", "x2"], perplexity=2))
        self.assertEqual(list(out["one"]), ["tSNE1", "tSNE2"])
        self.assertTrue(np.isfinite(out["one"].to_numpy()).all())

    @unittest.skipUnless(importlib.util.find_spec("networkx"), "requires networkx")
    def test_louvain(self):
        out, _ = analyze([fixture()], dict(methods=["phenograph"], features=["x1", "x2"], k=3))
        self.assertTrue(out["one"].PhenoGraph.eq(1).all())

    @unittest.skipUnless(importlib.util.find_spec("umap"), "requires umap-learn")
    def test_umap(self):
        out, _ = analyze([fixture()], dict(methods=["umap"], features=["x1", "x2"], k=3))
        self.assertTrue(np.isfinite(out["one"].to_numpy()).all())


if __name__ == "__main__":
    unittest.main()
