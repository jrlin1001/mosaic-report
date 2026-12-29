"""Reproducible report-time gates on copies of individual sections."""
import copy
import math
import numpy as np
import pandas as pd

from cohort_cells import _measurement


def example(ws):
    """Use the real table importer, including the section and cell ID checks."""
    from mosaic_batch import Batch
    from workspace import BASE
    batch = Batch(ws)
    try:
        name = "Single-cell-study.csv"
        batch.append(name, (BASE / "demo" / name).read_bytes(), 0)
        plan = batch.scan()
        for row in plan["rows"]:
            row["meta"]["units"] = "um"
        batch.load(ws, dict(rows=plan["rows"], replace=True, report=True))
        for s in ws.sections.values():
            s.simulation = True
        return ws.state(active=next(iter(ws.sections)))
    finally:
        batch.close()


def validate(preparation, study):
    if not isinstance(preparation, dict) or not isinstance(preparation.get("gates"), list):
        raise ValueError("Review the marker cutoffs in Prepare cells.")
    available = {item["name"] for item in study["review"]["markers"] if not item["binary"]}
    taken = {c.casefold() for c in study["columns"]}
    gates = []
    for rule in preparation["gates"]:
        if not isinstance(rule, dict) or not isinstance(rule.get("marker"), str) or rule["marker"] not in available:
            raise ValueError("Select a continuous marker from this cohort for each cutoff.")
        name = rule["marker"]
        new = _measurement(name + "p", set()).casefold()
        if new in taken:
            raise ValueError(f"{name}p already exists. Select the existing gate or change the input.")
        taken.add(new)
        cutoff = rule.get("threshold")
        if (isinstance(cutoff, bool) or not isinstance(cutoff, (int, float))
                or not math.isfinite(cutoff) or rule.get("op", ">=") not in (">=", ">")):
            raise ValueError("Choose a finite raw cutoff and a valid comparison.")
        gates.append(dict(marker=name, op=rule.get("op", ">="), threshold=float(cutoff)))
    return dict(gates=gates)


def prepare(sections, cfg):
    rules = cfg.get("preparation", {}).get("gates", [])
    if not rules:
        return sections
    output = []
    for s in sections:
        target = copy.copy(s)
        target.df = s.df.copy(deep=False)
        for gate in rules:
            name = gate["marker"]
            if name not in s.df:
                continue
            values = pd.to_numeric(s.df[name], errors="coerce")
            if (values.isna() & s.df[name].notna()).any() or not np.isfinite(values.dropna()).all():
                raise ValueError(f"Check nonnumeric or nonfinite values in {name} before gating.")
            calls = values.ge(gate["threshold"]) if gate["op"] == ">=" else values.gt(gate["threshold"])
            target.df[name+"p"] = calls.astype("Float64").to_numpy(dtype=float, na_value=np.nan)
            target.df.loc[values.isna(), name+"p"] = np.nan
        output.append(target)
    return output
