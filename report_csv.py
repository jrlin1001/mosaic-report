"""Individual CSV downloads for a completed, coded cohort run."""


# Only register known products of the report pipeline. Never enumerate input files.
_TABLES = (
    ("results.csv", "Analysis results"),
    ("patients.csv", "Patient values"),
    ("measurements.csv", "Section measurements"),
    ("batch_qc.csv", "Quality checks"),
    ("roi_summary.csv", "ROI summary"),
    ("gate_summary.csv", "Gate summary"),
    ("cohort_counts.csv", "Cohort counts"),
    ("region_counts.csv", "Region coverage"),
    ("batch_counts.csv", "Batch counts"),
    ("ifm_components.csv", "IFM components"),
    ("model/topic_weights.csv", "LDA topic weights"),
    ("exclusions.csv", "Exclusions"),
    ("changes.csv", "Changes since prior run"),
)


def downloads(ws, coded, report):
    """Write PDF summary tables before archiving and register the same CSV bytes."""
    from cohort import _write_csv

    for field, name, columns in (
        ("counts", "cohort_counts.csv", ("group", "patients", "samples", "slides", "cells")),
        ("regions", "region_counts.csv", ("scope", "slides", "cells")),
        ("batches", "batch_counts.csv", ("batch", "group", "slides", "cells")),
    ):
        rows = [{"set": report["primary"], **{key: row[key] for key in columns}}
                for row in report.get(field, ())]
        _write_csv(coded / name, rows)

    # A MATLAB summary can supply the heatmap without a fitted model file.
    weights = report.get("weights")
    path = coded / "model" / "topic_weights.csv"
    if weights and not path.exists():
        path.parent.mkdir(exist_ok=True)
        _write_csv(path, [
            {"feature": feature, **{f"topic_{i}": x for i, x in enumerate(row, 1)}}
            for feature, row in zip(weights["markers"], weights["matrix"], strict=True)
        ])

    tables = list(_TABLES)
    if report.get("regional"):
        import regional
        tables.extend(regional.TABLES)
    if report.get("update"):
        import update_report
        tables.extend(update_report.TABLES)
    return [dict(ws.download(coded / name), label=label)
            for name, label in tables if (coded / name).is_file()]
