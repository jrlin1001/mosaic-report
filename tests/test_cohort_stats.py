"""Synthetic, coded study summaries with known patient-level answers."""
import json
import unittest

from cohort_stats import compute


def row(patient, group, fraction, n=100, sample=None, visit="", source="Site A", **kwargs):
    return dict(patient=patient, group=group, scope="Whole", timepoint=visit,
                sample=sample or patient, source=source, n=n, values={"gate:T": fraction}, **kwargs)


CONFIG = dict(mode="groups", a="R", b="NR", repeat="equal")


def contrast(output, feature="gate:T", scope="Whole", source="All"):
    return next(r for r in output["results"] if
                (r["feature"], r["scope"], r["set"]) == (feature, scope, source))


class CohortTests(unittest.TestCase):
    def setUp(self):
        self.rows = [row("P1", "R", 0, n=300), row("P1", "R", .4, sample="Extra"),
                     row("P2", "R", .3), row("P3", "NR", .6), row("P4", "NR", .9)]

    def test_equal_weighting_bootstrap_and_family(self):
        for rec in self.rows:
            rec["values"].update({"gate:Constant": 0, "double:T_M": rec["values"]["gate:T"]})
        out = compute(self.rows, CONFIG)
        json.dumps(out, allow_nan=False)
        r = contrast(out)
        self.assertEqual((r["na"], r["nb"], r["a"], r["b"], r["effect"]), (2, 2, 25, 75, -50))
        self.assertEqual((r["low"], r["high"]), (-70, -30))
        self.assertAlmostEqual(r["ratio"], 1/3)
        self.assertAlmostEqual(r["p"], 1/3)
        self.assertAlmostEqual(r["q"], 2/3)
        self.assertAlmostEqual(contrast(out, "double:T_M")["q"], 1/3)
        self.assertIsNone(contrast(out, "gate:Constant")["ratio"])
        self.assertEqual(len(out["patients"]), 12)
        self.assertEqual(out["patients"][0]["value"], 20)
        self.assertEqual(out["patients"][0]["cells"], 400)

    def test_cell_weighting_only_within_patient(self):
        r = contrast(compute(self.rows, dict(CONFIG, repeat="weighted")))
        self.assertEqual(r["values_a"], [10, 30])
        self.assertEqual(r["effect"], -55)
        self.rows[0]["denominators"] = {"gate:T": 100}
        r = contrast(compute(self.rows, dict(CONFIG, repeat="weighted")))
        self.assertEqual(r["effect"], -50)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            compute(self.rows, dict(CONFIG, repeat="reject"))
        self.rows[1]["sample"] = "P1"  # second section of same specimen
        self.assertEqual(contrast(compute(self.rows, dict(CONFIG, repeat="reject")))["na"], 2)

    def test_missing_scopes_small_arms_and_zero_cells(self):
        roi = [dict(self.rows[0], scope="InsideROI", n=0),
               dict(self.rows[1], scope="InsideROI", n=40),
               dict(self.rows[2], scope="InsideROI", n=20),
               dict(self.rows[3], scope="InsideROI", n=50)]
        out = compute(self.rows + roi, dict(CONFIG, min_cells=25))
        r = contrast(out, scope="InsideROI")
        self.assertEqual((r["na"], r["nb"], r["effect"]), (1, 1, -20))
        self.assertEqual((r["omitted_a"], r["omitted_b"]), (1, 1))
        self.assertEqual((r["low"], r["high"], r["p"], r["q"]), (None,) * 4)
        self.assertEqual(contrast(out)["effect"], -50)
        self.assertTrue(out["warnings"])
        one = contrast(compute(self.rows[:2], CONFIG))
        self.assertEqual((one["nb"], one["b"], one["effect"]), (0, None, None))

    def test_paired_visits_match_on_id_and_feature(self):
        data = [row("P3", "", .8, visit="Before"), row("P1", "", .7, visit="After"),
                row("P2", "", .5, visit="After"), row("P2", "", .6, visit="Before"),
                row("P1", "", .8, visit="Before")]
        for r in data:
            r["values"].update({"ifm:Score": 3, "mean:Intensity": 2.6,
                                "topic:2": 0.3 if r["patient"] != "P1" else None})
        cfg = dict(CONFIG, mode="paired", a="After", b="Before")
        out = compute(data, cfg)
        r = contrast(out)
        self.assertEqual(r["na"], r["nb"])
        self.assertEqual(r["omitted_b"], 1)
        self.assertEqual(r["values_b"], [60, 80])
        self.assertEqual((r["effect"], r["low"], r["high"]), (-10, -10, -10))
        self.assertEqual(contrast(out, "ifm:Score")["p"], 1)
        self.assertEqual(contrast(out, "mean:Intensity")["a"], 2.6)
        self.assertEqual(contrast(out, "topic:2")["na"], 1)
        self.assertEqual(contrast(out, "topic:2")["a"], 30)
        self.assertNotIn("P3", json.dumps(out["patients"]))
        self.assertEqual(out, compute(data[::-1], cfg))

    def test_independent_sources_and_pooling(self):
        extra = [row("P1", "R", .4, sample="New", source="Site B"),
                 row("P5", "NR", .4, source="Site B")]
        out = compute(self.rows+extra, dict(CONFIG, primary="Site A", sensitivity=True))
        self.assertEqual(out["primary"], "Site A")
        self.assertEqual(contrast(out, source="Site A")["effect"], -50)
        self.assertEqual(contrast(out, source="Site B")["effect"], 0)
        self.assertEqual((contrast(out)["na"], contrast(out)["nb"]), (2, 3))
        self.assertAlmostEqual(contrast(out)["a"], (80/3+30)/2)
        self.assertEqual(len(out["results"]), 3)
        with self.assertRaisesRegex(ValueError, "primary measurements"):
            compute(self.rows+[dict(x, n=1) for x in extra],
                    dict(CONFIG, primary="Site B", sensitivity=True, min_cells=5))
        reversed_data = [dict(x,patient=x["patient"][::-1]) for x in (self.rows+extra)[::-1]]
        self.assertEqual(contrast(out), contrast(compute(reversed_data, CONFIG)))

    def test_descriptive_and_visit_subset(self):
        data = self.rows + [row("P2", "R", .6, visit="Later", demo=True)]
        cfg = dict(mode="descriptive", timepoint="Later")
        r = contrast(compute(data, cfg))
        self.assertEqual((r["na"],r["nb"],r["a"],r["p"]),(1,0,60,None))
        with self.assertRaisesRegex(ValueError, "Demo"):
            compute(data, CONFIG)

    def test_invalid_inputs(self):
        private = "restricted-test-code"
        with self.assertRaisesRegex(ValueError,"Conflicting") as error:
            compute([row(private, "R", 0), row(private, "NR", 1)], CONFIG)
        self.assertNotIn(private, str(error.exception))
        for bad in [row("", "R", 0), row("P2","R",1.3), row("P2","R",float("nan")),
                    row("P2","R",.5,n=-1), row("P2","R",.5,n=1.5)]:
            with self.assertRaises(ValueError):
                compute(self.rows+[bad], CONFIG)
        for cfg in [dict(CONFIG, repeat="unweighted"), dict(CONFIG, a="NR"),
                    dict(CONFIG, min_cells=999), dict(CONFIG, primary="Not found")]:
            with self.assertRaises(ValueError):
                compute(self.rows,cfg)
