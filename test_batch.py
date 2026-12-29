"""Black-box checks for batch.py. Run with python test_batch.py in this folder."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path


CLI = Path(__file__).with_name("batch.py").resolve()
SETTINGS = {
    "area_gate": "CKp", "k": 25, "cutoff": 0.5, "border_um": 100,
    "cluster_gate": "CD20p", "link_um": 50, "size_cutoff": 5,
    "features": ["Ap", "Bp"], "window_um": 200, "n_topics": 2, "seed": 42,
}
OFFSETS = {"o00": (0, 0), "o10": (100, 0), "o01": (0, 100), "o11": (100, 100)}


class BatchChecks(unittest.TestCase):
    def run_batch(self, sections, **options):
        # Each input row is x and y in micrometers, CK positivity, CD20 positivity.
        # CellID always restarts at 1, including for sections sharing a slide name.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / "inputs"
            inputs.mkdir()
            manifest = inputs / "manifest.csv"
            with manifest.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["dataset", "slideName", "section", "path", "x",
                                 "y", "um_per_unit", "role"])
                for i, (dataset, section, scale, role, points) in enumerate(sections):
                    tsv = i % 2 == 1
                    path = inputs / (f"cells{i}.tsv" if tsv else f"cells{i}.csv")
                    x, y = ("X_centroid", "Y_centroid") if tsv else ("Xt", "Yt")
                    writer.writerow([dataset, "Slide1", section, path.name, x, y, scale, role])
                    with path.open("w", newline="", encoding="utf-8") as g:
                        w = csv.writer(g, delimiter="\t" if tsv else ",")
                        w.writerow(["CellID", x, y, "CKp", "CD20p", "Ap", "Bp"])
                        for cid, (u, v, ck, cd20) in enumerate(points, 1):
                            a = int((u // 100 + v // 100) % 2 == 0)
                            w.writerow([cid, u / scale, v / scale, ck, cd20, a, 1 - a])
            settings = root / "settings.json"
            settings.write_text(json.dumps({**SETTINGS, **options}), encoding="utf-8")
            output = root / "results"
            run = subprocess.run([sys.executable, str(CLI), str(manifest), str(settings),
                                  str(output)], cwd=root, capture_output=True, text=True,
                                 timeout=90)
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            results = []
            for i, (_, _, _, _, points) in enumerate(sections, 1):
                with (output / f"{i:03}.csv").open(encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
                rows.sort(key=lambda r: int(r["CellID"]))
                self.assertEqual([int(r["CellID"]) for r in rows], list(range(1, len(points) + 1)))
                self.check_topics(points, rows)
                results.append(rows)
            return results

    def check_topics(self, points, rows):
        # Compare the MATLAB local frame numbering, independently per section and shift.
        for suffix, (dx, dy) in OFFSETS.items():
            width = max((x + dx) // 200 + 1 for x, _, _, _ in points)
            assigned = {}
            for (x, y, _, _), row in zip(points, rows):
                frame = (x + dx) // 200 + 1 + width * ((y + dy) // 200)
                self.assertEqual(int(row["frame_" + suffix]), frame)
                topic = int(row["topics_" + suffix])
                self.assertIn(topic, (1, 2))
                self.assertEqual(topic, assigned.setdefault(frame, topic))
        # Topic IDs depend on training. Check the voting rule without relying on an ID.
        for row in rows:
            votes = Counter(int(row["topics_" + s]) for s in OFFSETS)
            count = max(votes.values())
            winners = [t for t, n in votes.items() if n == count]
            self.assertEqual(int(row["vote_count"]), count)
            self.assertEqual(int(row["tied"]), int(len(winners) > 1))
            self.assertEqual(int(row["final_topics"]), min(winners))
            self.assertEqual(int(row["topics"]), min(winners))

    def test_sections_and_components(self):
        # The second group spans the exact 100 um exterior border at x=124.
        # The third is a connected chain of six, spanning more than one link.
        cells = ([(x, 0, 1, int(x < 6)) for x in range(25)] +
                 [(x, 0, 0, int(x < 115)) for x in range(110, 135)] +
                 [(200 + 40 * i, 200, 0, int(i < 6)) for i in range(25)])
        other = [(x, y, 0, int(i < 5)) for i, (x, y, _, _) in enumerate(cells)]
        a, b, c = self.run_batch([
            ("D1", "A", 1, "train", cells),
            ("D2", "A", 0.5, "apply", other),
            ("D1", "B", 1, "apply", other),
        ])
        for i, row in enumerate(a[:50]):
            distance = -1 if i < 25 else cells[i][0] - 24
            expected = 1 if i < 25 else (2 if 0 < distance < 100 else 0)
            self.assertEqual(int(row["Region"]), expected)
            self.assertAlmostEqual(float(row["TDist"]), distance)
        clusters = [int(row["ClusterID"]) for row in a]
        self.assertEqual(set(clusters), {0, 1, 2})
        self.assertEqual(clusters[:6], [clusters[0]] * 6)
        self.assertEqual(clusters[50:56], [clusters[50]] * 6)
        self.assertEqual({clusters[0], clusters[50]}, {1, 2})
        self.assertEqual(clusters[6:50] + clusters[56:], [0] * (len(a) - 12))
        for row in b + c:
            self.assertEqual(int(row["Region"]), 0)
            self.assertEqual(float(row["TDist"]), -1)
            self.assertEqual(int(row["ClusterID"]), 0)

    def test_pooled_training_and_held_out_application(self):
        from batch import run, read_table
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            matrix="CellID,Xt,Yt,CKp,CD20p,Ap,Bp\n"
            for i,(a,b) in enumerate([(1,0),(0,1),(0,0)]):
                (root/f"{i}.csv").write_text(matrix+f"1,0,0,1,1,{a},{b}\n2,50,0,1,1,{a},{b}\n",encoding="utf8")
            (root/"settings.json").write_text(json.dumps({**SETTINGS,"k":2,"size_cutoff":1}))
            head="dataset,slideName,section,path,x,y,um_per_unit,role\n"
            weights=[]
            for idx,roles in enumerate([["train","train","apply"],["train","apply","apply"],["train","train"]]):
                body="".join(f"D{i},S,A,{i}.csv,Xt,Yt,1,{role}\n" for i,role in enumerate(roles))
                manifest=root/"manifest.csv"
                manifest.write_text(head+body)
                output=root/f"run{idx}"
                run(manifest,root/"settings.json",output)
                weights.append(np.loadtxt(output/"topic_weights.csv",delimiter=",",skiprows=1,usecols=(1,2)))
                self.assertTrue(read_table(output/"001.csv").ClusterID.eq("1").all())
                if len(roles)==3:
                    other=read_table(output/"003.csv")
                    self.assertTrue(other.final_topics.eq("").all())
                    self.assertTrue(other.vote_count.eq("0").all())
            self.assertFalse(np.allclose(weights[0],weights[1]))
            self.assertTrue(np.allclose(weights[0],weights[2]))

    def test_includes_self_and_strict_cutoff(self):
        # The two adjacent CK+ cells require self-inclusion to form a core.
        # x=20 and x=30 each see one positive out of two, exactly the cutoff.
        points = [(x, 0, int(x in (0, 1, 30)), 0) for x in (0, 1, 20, 30, 100, 101, 300, 301)]
        (rows,) = self.run_batch([("Dataset", "Core", 0.5, "train", points)], k=2)
        self.assertEqual([int(r["Region"]) for r in rows], [1, 1, 2, 2, 2, 0, 0, 0])
        self.assertEqual([float(r["TDist"]) for r in rows], [-1, -1, 19, 29, 99, 100, 299, 300])


if __name__ == "__main__":
    unittest.main(verbosity=2)
