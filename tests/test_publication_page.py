"""Exercise the summary as a complete, printable letter-sized page."""
import io
import unittest

from publication_page import summary


def example(**overrides):
    row = dict(label="CD8a positivity · Tumor center", text="CD8a positivity differed by 7.97 percentage points.",
               source="regional_results.csv", row=23, feature="gate:CD8ap", unit="%",
               label_a="Group A", label_b="Group B", a=12, b=4.02, na=12, nb=12,
               effect=7.97, low=7.11, high=8.03, q=.0004)
    return dict(row, **overrides)


class SummaryTests(unittest.TestCase):
    def page(self, rows, mode="groups", **options):
        config = dict(title="Cohort overview", format="scientific", template="overview",
                      simulated=True, context="Baseline measurements", findings=rows)
        page = summary(dict(mode=mode, patient="PRIVATE"), dict(config, **options))
        self.addCleanup(page.fig.clear)
        return page

    def labels(self, page):
        return "\n".join(t.get_text() for t in page.fig.texts)

    def test_vectors_and_evidence(self):
        page = self.page([example(edited=True)])
        labels = self.labels(page)
        for expected in ["SIMULATED DATA", "Author edit", "regional_results.csv", "row 23",
                         "7.97 percentage points", "95% CI", "7.11 to 8.03", "BH q", "<.001",
                         "12.00%", "4.02%", "n = 12", "CSV rows exclude the header"]:
            self.assertIn(expected, labels)
        self.assertNotIn("PRIVATE", labels)
        pdf = io.BytesIO()
        page.fig.savefig(pdf, format="pdf")
        self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
        self.assertNotIn(b"/Subtype /Image", pdf.getvalue())

    def test_signed_and_positive_zero_based_scales(self):
        rows = [example(feature="mean:X", unit="raw", a=-5, b=2),
                example(feature="mean:X", unit="raw", a=3, b=-10),
                example(feature="ifm:IFM1", unit="score", a=3, b=2)]
        a, b, score = self.page(rows).fig.axes
        self.assertEqual(a.get_xlim(), (-1, 1))
        self.assertEqual(b.get_xlim(), (-1, 1))
        self.assertEqual(score.get_xlim(), (0, 1))
        # Both means use the same ±10 range. IFM is always drawn from 0 to 4.
        self.assertEqual(a.lines[-4].get_xdata().tolist(), [0, -.5])
        self.assertEqual(b.lines[-2].get_xdata().tolist(), [0, -1])
        self.assertEqual(score.lines[-4].get_xdata().tolist(), [0, .75])

    def test_single_arm_and_matched_counts(self):
        zero = example(a=0, b=None, effect=None, low=None, high=None, q=None)
        page = self.page([zero, dict(zero, a=50)], mode="descriptive", simulated=False)
        self.assertNotIn("Group B", self.labels(page))
        self.assertNotIn("BH q", self.labels(page))
        self.assertNotIn("SIMULATED", self.labels(page))
        self.assertEqual(page.fig.axes[0].lines[-2].get_xdata().tolist(), [0, 0])
        self.assertEqual(page.fig.axes[1].lines[-2].get_xdata().tolist(), [0, 50/60])
        self.assertIn("patient pairs", self.labels(self.page([example()], mode="paired")))
        self.assertIn("measured cells", self.labels(self.page([zero], template="slide")))

    def test_long_narrative_layout_and_caption(self):
        rows = [example(label="extended marker " * 12, text="W"*220, edited=True) for _ in range(3)]
        page = self.page(rows, context="W"*100)
        self.assertEqual(self.labels(page).count("W"*220), 0)  # long words must wrap
        self.assertEqual(sum(t.get_text().count("W") for t in page.fig.texts
                             if t.get_text().startswith("W") and "…" not in t.get_text()), 660)
        page.caption = "This is an outline caption. " * 5
        page.footer(1, "2026-12-30 UTC", "All")
        fig = page.fig
        fig.canvas.draw()
        boxes = [t.get_window_extent() for t in fig.texts if t.get_text()]
        for i, box in enumerate(boxes):
            self.assertTrue(fig.bbox.contains(box.x0, box.y0))
            self.assertTrue(fig.bbox.contains(box.x1, box.y1))
            self.assertFalse(any(box.overlaps(other) for other in boxes[i+1:]))

    def test_empty_and_unsupported_evidence(self):
        page = self.page([], format="executive")
        self.assertIn("No findings selected", self.labels(page))
        self.assertFalse(page.fig.axes)
        with self.assertRaises(ValueError):
            self.page([example(a=float("nan"))])
        with self.assertRaises(ValueError):
            self.page([example()]*4)

    def test_paired_coverage_is_distinct_from_measured_counts(self):
        counts = [dict(group=visit, patients=n, samples=n+1, slides=n+2, cells=950*n)
                  for visit, n in (("T1", 21), ("T0", 24))]
        page = summary(dict(mode="paired", counts=counts), dict(
            title="Longitudinal comparison", template="longitudinal", format="executive",
            findings=[example(na=3, nb=3, label_a="T1", label_b="T0")]))
        self.addCleanup(page.fig.clear)
        text = self.labels(page)
        self.assertIn("Whole-tissue coverage", text)
        self.assertIn("Counts precede pairing", text)
        self.assertIn("Fewer than five patients", text)
        self.assertIn("n = 3", text)
