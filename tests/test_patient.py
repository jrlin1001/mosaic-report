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
