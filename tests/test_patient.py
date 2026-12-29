import json
from types import SimpleNamespace
import unittest

import pandas as pd

from patient import compare


def sample(patient, label, values, demo=False):
    return SimpleNamespace(meta=dict(patient=patient, cohort=label, timepoint=label, demo=demo),
                           df=pd.DataFrame({"CD45": values, "Flag": [1] * len(values)}))


class TestPatient(unittest.TestCase):
    def setUp(self):
        self.config = dict(by="cohort", a="A", b="B", markers=["CD45", "Flag"])
        self.data = [sample("p1","A",[0,0,0]), sample("p1","A",[4,None]),
                     sample("p2","A",[3]), sample("p3","B",[10]), sample("p4","B",[12])]

    def test_replicates_and_bh(self):
        result = compare(self.data, self.config)
        json.dumps(result, allow_nan=False)
        r, f = result["results"]
        self.assertEqual((r["n_a"], r["n_b"]), (2, 2))
        self.assertEqual((r["mean_a"], r["mean_b"], r["effect"]), (2., 11., -9.))
        self.assertAlmostEqual(r["p"], 1/3)
        self.assertAlmostEqual(r["q"], 2/3)
        self.assertEqual((f["measure"], f["p"], f["q"]), ("fraction", 1., 1.))

    def test_pairs_by_id_and_zero_differences(self):
        samples = [sample("2","A",[4]), sample("1","A",[15]),sample("3","A",[999]),
                   sample("1","B",[16]), sample("2","B",[5])]
        result = compare(samples, dict(self.config, by="timepoint"))
        self.assertTrue(result["paired"])
        r, f = result["results"]
        self.assertEqual((r["n_a"], r["omitted_a"], r["effect"]), (2, 1, -1.))
        self.assertEqual(f["p"], 1)
        with self.assertRaisesRegex(ValueError, "complete patient pairs"):
            compare(samples[:-1], dict(self.config, by="timepoint"))

    def test_rejects_missing_id_reused_id_demo_and_incomplete_data(self):
        for extra in [sample("", "B", [1]), sample("p1","B",[4]), sample("p9","B",[1], True)]:
            with self.assertRaises(ValueError):
                compare(self.data + [extra], self.config)
        with self.assertRaisesRegex(ValueError, "independent patients"):
            compare(self.data[:-1]+[sample("p4","B",[None])], self.config)
        with self.assertRaisesRegex(ValueError, "Missing"):
            compare(self.data, dict(self.config, markers=["Unmeasured"]))

    def test_bootstrap_units_and_reproducibility(self):
        result = compare(self.data, self.config)
        self.assertEqual((result["ci_level"], result["bootstrap_count"], result["bootstrap_seed"]),
                         (.95, 10000, 42))
        r, constant = result["results"]
        # Patient means [1,3] and [10,12] give bounds [-11,-7].
        self.assertEqual((r["low"], r["high"]), (-11., -7.))
        self.assertEqual((constant["low"], constant["high"]), (0., 0.))
        # Repeating all rows of one patient changes neither weight nor uncertainty.
        repeated = self.data + self.data[:2] * 7
        self.assertEqual(result, compare(repeated[::-1], self.config))

    def test_complete_pairs_resampled_as_units(self):
        shared = [sample(str(i), "A", [v]) for i, v in enumerate([10, 100, 1000, 10000])]
        shared += [sample(str(i), "B", [v]) for i, v in enumerate([9, 99, 999, 9999])]
        shared += [sample("missing", "B", [1e5])]
        result = compare(shared, dict(self.config, by="timepoint"))
        r = result["results"][0]
        self.assertEqual((r["effect"], r["low"], r["high"], r["omitted_b"]), (1., 1., 1., 1))

    def test_seeded_percentiles_and_marker_order(self):
        import numpy as np
        x = np.array([1., 3., 6., 12., 14., 25., 39.])
        y = np.array([10., 13., 21., 40., 42.])
        data = ([sample("a"+str(i), "A", [v]) for i, v in enumerate(x)] +
                [sample("b"+str(i), "B", [v]) for i, v in enumerate(y)])
        rng = np.random.default_rng(42)
        draws = rng.choice(x, (10000, len(x))).mean(1) - rng.choice(y, (10000, len(y))).mean(1)
        result = compare(data, self.config)["results"][0]
        np.testing.assert_allclose([result["low"], result["high"]], np.percentile(draws, [2.5, 97.5]))
        reversed_result = compare(data[::-1], dict(self.config, markers=["Flag", "CD45"]))["results"][1]
        self.assertEqual(result, reversed_result)

    def test_large_offset_and_constant_extremes(self):
        x = 1e16
        data = [sample("a","A",[x+2]), sample("b","A",[x+4]),
                sample("c","B",[x]), sample("d","B",[x+2])]
        r = compare(data, self.config)["results"][0]
        self.assertEqual((r["effect"], r["low"], r["high"]), (2., 0., 4.))
        data = [sample(k, group, [1e308, 1e308]) for k, group in enumerate("AABB", 1)]
        r = compare(data, self.config)["results"][0]
        self.assertEqual((r["effect"], r["low"], r["high"]), (0., 0., 0.))
