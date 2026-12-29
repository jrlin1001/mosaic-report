"""Optional H5AD conversion, with independent tests for the core table interchange."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from interchange import build_parts, main, restore


class Interchange(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        manifest = []
        for i in range(2):
            name = f"sample{i}.csv"
            manifest.append(dict(dataset=f"D{i}", slideName="001", section="A", patient="0004",
                                 x="Xt", y="Yt", um_per_unit=1, units="um", role="train", path=name))
            pd.DataFrame({"CellID": [1, 2], "Xt": [17, 19], "Yt": [7, 8],
                          "CD45": [0, i + 1], "CK": [5, 6], "CD45p": [0, 1],
                          "UMAP1": [1, 0], "UMAP2": [0, -1], "imageid": ["old", "old"],
                          "Zone/A": ["a", "b"]}).to_csv(self.root / name, index=False)
        pd.DataFrame(manifest).to_csv(self.root / "manifest.csv", index=False)

    def test_observations_markers_and_sparse_return(self):
        parts = build_parts(self.root, ["CK", "CD45"])
        data = SimpleNamespace(**parts, var_names=parts["var"].index)
        self.assertTrue(data.obs.index.is_unique)
        self.assertEqual(data.obs.patient.tolist(), ["0004"] * 4)
        self.assertEqual(data.obs.imageid.nunique(), 2)
        np.testing.assert_array_equal(data.obsm["spatial"][0], [17, 7])
        np.testing.assert_array_equal(data.obsm["X_umap"][1], [0, -1])
        np.testing.assert_array_equal(data.X[-1], [6, 2])
        data.X = csr_matrix(data.X)
        data.obs["annotation"] = ["one", "two", "three", "four"]
        restore(data, self.root / "out")
        result = pd.read_csv(self.root / "out/section-002.csv")
        self.assertEqual(result.CellID.tolist(), [1, 2])
        self.assertEqual(result.annotation.tolist(), ["three", "four"])
        self.assertEqual(result["Zone/A"].tolist(), ["a", "b"])
        self.assertEqual(result.imageid.tolist(), ["old", "old"])
        self.assertEqual(result.CD45.tolist(), [0, 2])
        self.assertEqual(pd.read_csv(self.root / "out/manifest.csv", dtype=str).slideName.tolist(), ["001", "001"])

    def test_missing_markers_rejected(self):
        with self.assertRaisesRegex(ValueError, "requested markers"):
            build_parts(self.root, ["CK", "no_such_marker"])

    @unittest.skipUnless(importlib.util.find_spec("anndata"), "optional anndata installation")
    def test_h5ad_io(self):
        target = self.root / "cohort.h5ad"
        main(["to-h5ad", str(self.root), str(target), "--markers", "CK", "CD45"])
        main(["from-h5ad", str(target), str(self.root / "back")])
        for i in (1, 2):
            before = pd.read_csv(self.root / f"sample{i-1}.csv")
            after = pd.read_csv(self.root / f"back/section-{i:03d}.csv")
            pd.testing.assert_frame_equal(before, after, check_dtype=False)


if __name__ == "__main__":
    unittest.main()
