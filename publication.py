"""Compose a report from existing measurements, without refitting any model."""
from itertools import chain

TITLES = {
    "slide": "Single-slide profile", "roi": "ROI comparison",
    "overview": "Cohort overview", "response": "Treatment response",
    "longitudinal": "Longitudinal comparison", "immune": "Immune microenvironment",
    "custom": "Custom report",
}
FORMATS = {"executive": 2, "scientific": 10, "complete": None}
TABLES = {"findings.csv": "Findings and evidence", "report_sections.csv": "Report outline"}


def settings(raw, mode):
    if not isinstance(raw, dict):
        raise ValueError("Choose a report template and format.")
    template, length = raw.get("template"), raw.get("format")
    allowed = {"custom"}
    if mode in ("slide", "roi"):
        allowed.add(mode)
    else:
        allowed.update(("overview", "immune"))
        if mode == "groups":
            allowed.add("response")
        if mode == "paired":
            allowed.add("longitudinal")
    if not isinstance(template, str) or template not in allowed:
        raise ValueError("Choose a template compatible with the selected comparison.")
    if not isinstance(length, str) or length not in FORMATS:
        raise ValueError("Choose Executive, Scientific or Comprehensive.")
    # A portable recipe never imports free-text findings or old measurements.
    return dict(template=template, format=length)


def _review(items, edits):
    by_id = {}
    if not isinstance(edits, list) or len(edits) > 3:
        raise ValueError("Review the findings for this report.")
    for edit in edits:
        if not isinstance(edit, dict) or not isinstance(edit.get("id"), str) or edit["id"] in by_id:
            raise ValueError("Invalid finding selection.")
        by_id[edit["id"]] = edit
    for item in items:
        edit = by_id.pop(item["id"], {})
        original = item["text"]
        text = edit.get("text", original)
        visible = edit.get("visible", True)
        if not isinstance(visible, bool) or not isinstance(text, str):
            raise ValueError("Invalid finding text or visibility.")
        text = " ".join(text.split())
        if (not text and visible) or len(text) > 220 or any(ord(c) < 32 for c in text):
            raise ValueError("Use 1 to 220 characters per visible finding.")
        item.update(original=original, text=text, edited=text != original, visible=visible)
    if by_id:
        raise ValueError("The underlying results changed. Review the new findings before editing.")


def prepare(req, report, coded, recipe):
    """Use top-level edits only for an explicit draft revision, never for a batch update."""
    from report_findings import findings
    choice = req.get("publication", req.get("settings", {}).get("publication", recipe.get("publication")))
    if choice is None:
        return  # Older reports retain their original outline and table contract.
    mode = recipe["mode"]
    options = settings(choice, mode)
    recipe["publication"] = options
    template = options["template"]
    items = findings(report, coded, template, recipe.get("focus", ""))
    _review(items, [] if req.get("reselect") else req.get("publication", {}).get("edits", []))
    source = report.get("primary", "")
    if source == "All":
        source = "All sources"
    if recipe.get("timepoint"):
        source += "  /  " + recipe["timepoint"]
    if mode in ("slide", "roi"):
        context = ("Single section" if mode == "slide" else
                   f'One section  /  {len(recipe["regions"])} regions  /  Overlap allowed')
        context += "  /  " + ("QC applied" if recipe.get("qc") else "All cells")
    elif mode == "descriptive":
        context = f'Descriptive cohort  /  {source}  /  Patient means'
    else:
        design = "Complete pairs by measurement" if mode == "paired" else "Independent groups"
        context = f'{report["a"]} minus {report["b"]}  /  {source}  /  {design}'
    # Pre-2.5 projects kept these notices in the saved report warnings.
    warnings = report.get("warnings", [])
    simulated = (bool(report.get("_simulated")) or recipe.get("kind") == "demo"
                 or any(w.startswith("Simulated cohort.") for w in warnings))
    copies = any(w.startswith("Exemplar copies duplicate one field.") for w in warnings)
    report["_publication"] = dict(options, title=TITLES[template], findings=items, context=context,
                                  simulated=simulated, copies=copies)
    if req.get("reselect"):
        report["_layout"] = {k: dict(v, auto=True) for k, v in report["_layout"].items()
                             if v["caption"] or k.startswith("analysis_")}
        report["_reselect"] = True


def _priority(pub, parts):
    """Rank available figure types by the study question, never by significance."""
    template = pub["template"]
    lead = [r["section"] for r in pub["findings"] if r["visible"]]
    if template in ("slide", "roi"):
        core = ["overview", "markers", "composition", "methods"]
    elif template == "immune":
        core = ["ifm", "topic", "regional", "graph", "pair", "gate", "overview", "qc", "methods"]
    elif template == "response":
        core = ["regional", "gate", "double", "mean", "sources", "overview", "qc", "methods", "volcano"]
    elif template == "longitudinal":
        core = ["regional", "gate", "mean", "ifm", "topic", "overview", "qc", "methods", "sources"]
    elif template == "custom":
        core = list(parts)
    else:
        core = ["overview", "regional", "gate", "qc", "methods", "ifm", "topic", "regional_pairs"]
    first = [] if template in ("custom", "slide", "roi", "immune") else lead
    # Reserve a slot for the update and the evidence, even on an expanded cohort.
    return list(dict.fromkeys(["findings", "update", *first, *core, *parts]))


def compose(report, parts):
    """Stream figure groups. Manual inclusions and saved analyses survive short formats."""
    from publication_page import summary
    pub = report["_publication"]
    layout = report["_layout"]
    items = [r for r in pub["findings"] if r["visible"]]
    parts = {"findings": ("Key findings", [summary(report, dict(pub, findings=items))]), **parts}
    # Peek once so empty generators (disabled modules) never use a page slot.
    available = {}
    for key, (name, group) in parts.items():
        pages = iter(group)
        first = next(pages, None)
        if first is not None:
            available[key] = name, chain((first,), pages)
    rank = [k for k in _priority(pub, available) if k in available]
    manual = {key for key in rank if key.startswith("analysis_") or
              not layout.get(key, {}).get("auto", True)}
    budget = FORMATS[pub["format"]]
    candidates = [k for k in rank if k not in manual]
    selected = candidates[:budget]
    extra = budget - len(selected) if budget else 0
    # Read in narrative order. The rank above controls inclusion independently.
    lead = ["findings", "overview", "update"]
    if pub["template"] == "immune":
        lead += ["ifm", "topic", "regional", "graph", "pair"]
    elif pub["template"] == "response":
        lead += ["gate", "double", "regional", "sources"]
    elif pub["template"] == "longitudinal":
        lead += ["regional", "regional_pairs", "gate", "mean"]
    lead.append("qc")
    default = list(dict.fromkeys([*lead, *available]))
    order = default if report.get("_reselect") else list(dict.fromkeys([*layout, *default]))
    # An imported v2.4 layout or a list of tutorial captions predates the summary.
    if "findings" not in layout:
        order.remove("findings")
        order.insert(0, "findings")
    if "update" in available and "update" not in layout and "overview" in order:
        order.remove("update")
        order.insert(order.index("overview") + 1, "update")
    count = 0
    outline = report["_outline"] = []
    for key in order:
        if key not in available:
            continue
        name, pages = available[key]
        rule = layout.get(key, {})
        auto = key not in manual
        included = key in selected if auto else rule.get("visible", True)
        start, total = count, 0
        for page in pages:
            total += 1
            if not included or (auto and budget and total > 1 and not extra):
                page.fig.clear()
                continue
            if auto and budget and total > 1:
                extra -= 1
            page.caption = rule.get("caption", "") if count == start else ""
            count += 1
            yield page
        if not auto:
            reason = "Added analysis" if key.startswith("analysis_") else "Manual choice"
        elif not included:
            reason = "Outside the automatic page limit"
        elif count - start < total:
            reason = f"First {count-start} of {total} pages selected"
        elif key == "findings":
            reason = "Summary of eligible measurements"
        elif key in {f["section"] for f in items}:
            reason = "Supports a selected finding"
        else:
            reason = pub["title"] + " template"
        outline.append(dict(key=key, title=name, visible=included, caption=rule.get("caption", ""),
                            start=start, pages=count-start, total=total, auto=auto, reason=reason))
    if not count:
        raise ValueError("Include at least one section in the report.")


def export(report, coded):
    """Publish the actual page map and only those statements printed in this run."""
    from cohort import _write_csv
    for name in TABLES:
        (coded / name).unlink(missing_ok=True)
    pub = report.get("_publication")
    if not pub:
        return
    outline = report["_outline"]
    pages = {r["key"]: r["start"] + 1 for r in outline if r["pages"]}
    _write_csv(coded / "report_sections.csv", [
        dict(template=pub["template"], format=pub["format"], section=r["key"], title=r["title"],
             first_page=pages.get(r["key"]), included_pages=r["pages"], available_pages=r["total"],
             automatic=r["auto"], reason=r["reason"]) for r in outline])
    if "findings" in pages:
        _write_csv(coded / "findings.csv", [
            dict(item, summary_page=pages["findings"], section_first_page=pages.get(item["section"]))
            for item in pub["findings"] if item["visible"]])


def register(ws, entry, report, coded):
    if "_publication" in report:
        entry["publication"] = report["_publication"]
        entry["tables"].extend(dict(ws.download(coded / name), label=label)
                               for name, label in TABLES.items() if (coded / name).is_file())
