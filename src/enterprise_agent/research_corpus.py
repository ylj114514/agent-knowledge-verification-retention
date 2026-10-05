"""Versioned source/table sidecars; never mutate corpus, index or gold labels."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.catalog import DataCatalog
from enterprise_agent.quality_corpus import normalized_lines, read_registered_source_page

DATA_VERSION = "rn-v1"

# These are assistant-selected observations, not independently reviewed labels.
# Row/cell relations are intentionally explicit rather than inferred from matching numbers.
FACT_SPECS = (
    ("midea23_expense", "midea_2023", 247, 40, (38, 38), (4, 4), "研发费用", "rd_expense", "千元", ("2023", "2022"), ("14583311", "12618506"), (36, 43)),
    ("midea24_expense", "midea_2024", 248, 39, (37, 37), (4, 4), "研发费用", "rd_expense", "千元", ("2024", "2023"), ("16232771", "14583311"), (35, 42)),
    ("haier23_expensed", "haier_2023", 37, 5, (1, 1), (4, 4), "本期费用化研发投入", "rd_expensed_investment", "元", ("2023",), ("10219284796",), (4, 9)),
    ("haier23_capital", "haier_2023", 37, 6, (1, 1), (4, 4), "本期资本化研发投入", "rd_capitalized_investment", "元", ("2023",), ("601960544",), (4, 9)),
    ("haier24_expensed", "haier_2024", 44, 33, (1, 1), (32, 32), "本期费用化研发投入", "rd_expensed_investment", "元", ("2024",), ("10733830471.53",), (28, 37)),
    ("haier24_capital", "haier_2024", 44, 34, (1, 1), (32, 32), "本期资本化研发投入", "rd_capitalized_investment", "元", ("2024",), ("554613800.38",), (28, 37)),
    ("haier24_expense", "haier_2024", 201, 35, (34, 34), (33, 33), "研发费用", "rd_expense", "元", ("2024", "2023"), ("10740112353.47", "10380219803.05"), (31, 38)),
    ("gree23_capital", "gree_2023", 27, 51, (48, 48), (51, 52), "研发投入资本化的金额", "rd_capitalized_investment", "元", ("2023", "2022"), ("244361090.38", "148307649.64"), (46, 54)),
    ("gree24_capital", "gree_2024", 34, 25, (22, 22), (25, 26), "研发投入资本化的金额", "rd_capitalized_investment", "元", ("2024", "2023"), ("235863112.11", "244361090.38"), (20, 28)),
    ("gree24_expense", "gree_2024", 200, 45, (43, 43), None, "研发费用", "rd_expense", "元", ("2024", "2023"), ("6904084981.92", "6762136262.23"), (41, 48)),
)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_new_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def _span(text, bounds):
    return "\n".join(text.splitlines()[bounds[0] - 1:bounds[1]])


def source_span(doc, page, text, bounds):
    if not (1 <= bounds[0] <= bounds[1] <= len(text.splitlines())):
        raise ValueError("Support interval must stay within the actual source page")
    return {"doc_id": doc["doc_id"], "source_version": doc["sha256"],
            "pdf_page": page["pdf_page"], "printed_page": page.get("printed_page"),
            "line_start": bounds[0], "line_end": bounds[1],
            "evidence_id": f"{doc['doc_id']}:p{page['pdf_page']}:L{bounds[0]}-{bounds[1]}",
            "quote": _span(text, bounds)}


def build_research_corpus(root, output_dir, *, index=None, render=False, renderer=None):
    """Save reproducible observations and reviewer to-dos in an independent version."""
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError("Research corpus output exists; choose a new version, do not delete history")
    if not output_dir.is_relative_to(root / "artifacts" / "research_next"):
        raise ValueError("Research sidecars must remain under artifacts/research_next")
    if index is None:
        from enterprise_agent.retrieval import EvidenceIndex
        index = EvidenceIndex(root)
    catalog = DataCatalog(root)
    output_dir.mkdir(parents=True)
    original_pages = {}
    facts = []
    todo = []
    images = {}
    for spec in FACT_SPECS:
        (fact_id, doc_id, page_no, row_line, heading, unit_span, row_label,
         metric, unit, years, values, context) = spec
        doc = catalog._documents[doc_id]
        page = next(p for p in catalog._pages(doc_id) if p["pdf_page"] == page_no)
        key = (doc_id, page_no)
        if key not in original_pages:
            original_pages[key] = read_registered_source_page(root, doc_id, page_no, catalog)
        original = original_pages[key]
        body = _span(page["text"], context)
        # Every matching chunk is navigation only; retain exact body/hash relations.
        chunks = [c for c in index.chunks if c["doc_id"] == doc_id
                  and c["pdf_page"] == page_no
                  and c["line_start"] <= row_line <= c["line_end"]]
        exact_row_values = [v.replace(",", "") for v in re.findall(
            r"(?<![\w.])\d[\d,]*(?:\.\d+)?", page["text"].splitlines()[row_line - 1])]
        value_tokens_match = exact_row_values[:len(values)] == list(values)
        if not value_tokens_match:
            raise ValueError(f"Chosen table row no longer matches assistant observation: {fact_id}")
        image_relative = (output_dir / "images" / f"{doc_id}-p{page_no}.png").relative_to(root).as_posix()
        image_file = root / image_relative
        old_image = root / f"data/source_checks/{doc_id}_page{page_no}.png"
        if key not in images:
            image_file.parent.mkdir(parents=True, exist_ok=True)
            if old_image.is_file():
                shutil.copyfile(old_image, image_file)
                images[key] = {"origin": "preserved_previous_source_render", "available": True}
            elif render and renderer:
                subprocess.run([str(renderer), "-f", str(page_no), "-l", str(page_no),
                                "-r", "110", "-png", "-singlefile",
                                str(root / doc["pdf_path"]), str(image_file.with_suffix(""))],
                               check=True, capture_output=True)
                images[key] = {"origin": "original_pdf_poppler_render", "available": image_file.is_file()}
            else:
                images[key] = {"origin": "not_rendered", "available": False}
        row_context = source_span(doc, page, page["text"], context)
        heading_ref = source_span(doc, page, page["text"], heading)
        unit_ref = source_span(doc, page, page["text"], unit_span) if unit_span else None
        status = {"source_hash_matches_registration": original["source_hash_verified"],
                  "parsed_page_matches_reextraction": normalized_lines(page["text"]) == normalized_lines(original["raw_text"]),
                  "numeric_tokens_match_selected_row": value_tokens_match,
                  "chunk_row_body_matches_parsed": all(c["raw_text"] == _span(page["text"], (c["line_start"], c["line_end"])) for c in chunks),
                  "column_relation_verified": False, "metric_scope_semantics_verified": False,
                  "scope": "byte/text/position checks only; not independent visual/cell/semantic verification"}
        fact = {"fact_id": fact_id, "doc_id": doc_id, "source_version": doc["sha256"],
                "company": doc["company"], "report_period": doc["report_period"],
                "pdf_page": page_no, "printed_page": page.get("printed_page"),
                "line_start": context[0], "line_end": context[1],
                "metric": metric, "row_label": row_label, "row_line": row_line,
                "column_period": years[0], "unit": unit, "value": values[0],
                "cells": [{"column_period": year, "column_index": i + 1,
                           "unit": unit, "value": value, "verification_status": "assistant_observed_independent_human_pending"}
                          for i, (year, value) in enumerate(zip(years, values))],
                "header_evidence": heading_ref, "unit_evidence": unit_ref,
                "context_evidence": row_context, "evidence_ids": [c["evidence_id"] for c in chunks],
                "original_text": _span(original["raw_text"], context), "parsed_text": body,
                "chunk_text": "\n\n".join(c["raw_text"] for c in chunks),
                "chunk_spans": [{"evidence_id": c["evidence_id"], "line_start": c["line_start"], "line_end": c["line_end"],
                                  "includes_heading": c["line_start"] <= heading[0] and c["line_end"] >= heading[1],
                                  "includes_unit": bool(unit_span and c["line_start"] <= unit_span[0] and c["line_end"] >= unit_span[1])} for c in chunks],
                "program_check": status,
                "assistant_review": {"status": "text_checked_visual_pending", "actor": "development_assistant", "basis": "source reextraction and explicit table-cell observation; not a human signature"},
                "independent_human_review": {"status": "pending", "reviewer": None, "reason": None},
                "pending_reason": "Confirm original PDF row/column, table scope, unit and exact citation. Multiyear table mapping is an assistant observation. " + ("No local unit on this note page; follow financial-statement unit convention before approving." if unit_span is None else ""),
                "image_path": image_relative if images[key]["available"] else None,
                "image_provenance": images[key], "source_url": doc["url"], "is_synthetic": False}
        facts.append(fact)
        todo.append({"review_item_id": "review-" + fact_id, "fact_id": fact_id, "status": "pending",
                     "reviewer": None, "required_checks": ["original_pdf_visual", "column_period_binding", "unit_binding", "metric_scope", "citation_support"],
                     "reason": fact["pending_reason"], "image_path": fact["image_path"]})
    payload = {"schema_version": 1, "dataset_version": DATA_VERSION,
               "created_at": datetime.now(timezone.utc).isoformat(), "index_version": index.index_version,
               "facts": facts, "review_boundary": "Development-assistant and program checks are separate from independent human review; pending is never passed."}
    write_new_json(output_dir / "facts.public.json", payload)
    write_new_json(output_dir / "human-review-todo.public.json", {"items": todo})
    write_new_json(output_dir / "source-pages.public.json", {"pages": [
        {**source, "parsed_text": next(p for p in catalog._pages(doc_id) if p["pdf_page"] == page_no)["text"]}
        for (doc_id, page_no), source in original_pages.items()]})
    return payload


def save_assistant_visual_review(root):
    """Record the assistant's actually inspected eight images; never a human signoff."""
    root = Path(root)
    folder = root / "artifacts/research_next/rn-v1/corpus"
    facts_file = folder / "facts.public.json"
    facts = json.loads(facts_file.read_text(encoding="utf-8"))["facts"]
    pages = json.loads((folder / "source-pages.public.json").read_text(encoding="utf-8"))["pages"]
    differences = []
    for p in pages:
        old, new = p["parsed_text"].splitlines(), p["raw_text"].splitlines()
        altered = [{"line": i + 1, "parsed": left, "source_reextracted": right}
                   for i, (left, right) in enumerate(zip(old, new)) if left != right]
        def no_padding(value):
            return "\n".join(re.sub(r"[ \t]", "", line) for line in value.splitlines())

        def numbers(value):
            return re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", value)
        differences.append({"doc_id": p["doc_id"], "pdf_page": p["pdf_page"],
                            "source_version": p["source_version"], "original_line_count": len(new),
                            "parsed_line_count": len(old),
                            "linewise_normalized_text_equal": normalized_lines(p["parsed_text"]) == normalized_lines(p["raw_text"]),
                            "linewise_nonpadding_characters_equal": no_padding(p["parsed_text"]) == no_padding(p["raw_text"]),
                            "numeric_token_sequences_equal": numbers(p["parsed_text"]) == numbers(p["raw_text"]),
                            "altered_lines": altered,
                            "interpretation": "Observed horizontal padding differences do not prove a numeric error, nor do whitespace removal and matching values prove visual cell relations."})
    entries = []
    for f in facts:
        image_path = root / f["image_path"]
        if not image_path.is_file():
            raise ValueError("No actual original-PDF image for assistant visual record")
        entries.append({"fact_id": f["fact_id"], "doc_id": f["doc_id"], "pdf_page": f["pdf_page"],
                        "source_version": f["source_version"], "image_path": f["image_path"],
                        "image_sha256": sha256(image_path), "review_type": "development_assistant_visual",
                        "actor": "development_assistant", "status": "assistant_checked_selected_fields",
                        "checked_fields": ["metric_row", "current_previous_period_columns", "displayed_value", "displayed_unit_if_local"],
                        "independent_human_review": "pending", "human_reviewer": None,
                        "note": "Actual selected images inspected in this development session; not an independent human signature or approval."})
    write_new_json(folder / "source-differences.public.json", {"pages": differences})
    write_new_json(folder / "assistant-visual-review.public.json", {
        "schema_version": 1, "facts_sha256": sha256(facts_file),
        "created_at": datetime.now(timezone.utc).isoformat(), "reviews": entries,
        "original_pages_inspected": len(pages), "independent_human_approved": 0,
        "separate_from_program_and_human": True})
    return {"assistant_selected_fact_checks": len(entries), "independent_human_approved": 0}
