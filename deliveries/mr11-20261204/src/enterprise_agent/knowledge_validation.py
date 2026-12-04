"""Source-backed, bounded validation for managed knowledge cards.

Original sources and old candidate databases are read only. Human semantic
approval is explicit and separate from deterministic integrity checks.
"""

from __future__ import annotations

import hashlib
import json
import io
import re
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

from enterprise_agent.catalog import DataCatalog


def readonly_db(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)


def _line_content(value):
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in value.splitlines()).strip()


def read_saved_candidate(root, identifier, *, runtime_dir=None):
    root = Path(root)
    runtime = Path(runtime_dir).resolve() if runtime_dir is not None else root / "runtime"
    if identifier.startswith("verification_"):
        path, table, column = runtime / "verification.sqlite3", "verification_candidates", "record_id"
    elif identifier.startswith("feedback_"):
        path, table, column = runtime / "quality_feedback.sqlite3", "quality_feedback_candidates", "candidate_id"
    else:
        raise ValueError("Unknown candidate ID prefix")
    if not path.exists():
        raise ValueError("Origin candidate database is unavailable")
    with readonly_db(path) as db:
        row = db.execute(f"SELECT payload,payload_sha256 FROM {table} WHERE {column}=?", (identifier,)).fetchone()
    if row is None:
        raise ValueError("Origin candidate does not exist")
    if hashlib.sha256(row[0].encode()).hexdigest() != row[1]:
        raise ValueError("Origin candidate integrity check failed")
    return json.loads(row[0])


class KnowledgeValidator:
    def __init__(self, root, *, origin_runtime_dir=None, public_catalog=None, workflow_sources=None):
        self.root = Path(root).resolve()
        self.origin_runtime_dir = (Path(origin_runtime_dir).resolve() if origin_runtime_dir is not None
                                   else self.root / "runtime")
        self.catalog = DataCatalog(root)
        self.public_catalog = public_catalog
        self.workflow_sources = workflow_sources
        if public_catalog is not None:
            from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog
            if (not isinstance(public_catalog, PublicBenchmarkCatalog)
                    or public_catalog.root != self.root):
                raise ValueError("Public source catalog must be explicitly versioned in this project")
        self._chunks = None

    def original_page(self, doc_id, pdf_page):
        raw = self.catalog._documents[doc_id]
        self.source(doc_id, raw["sha256"])
        path = self.root / (raw.get("pdf_path") or raw.get("raw_path") or raw.get("text_path"))
        if path.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(path.read_bytes()))
            if not 1 <= pdf_page <= len(reader.pages):
                raise ValueError("Original PDF page does not exist")
            return reader.pages[pdf_page - 1].extract_text(extraction_mode="layout") or ""
        if path.suffix.lower() == ".txt" and raw.get("is_synthetic") and pdf_page == 1:
            return path.read_text(encoding="utf-8-sig")
        raise ValueError("Original source is not a supported registered PDF or synthetic text")

    def source(self, doc_id, source_version):
        if doc_id.startswith("workflow:") and self.workflow_sources is not None:
            return self.workflow_sources.source(doc_id, source_version)
        if doc_id not in self.catalog._documents:
            if self.public_catalog is None:
                raise ValueError("Knowledge dependency is not a registered source")
            table = self.public_catalog.table(doc_id)
            original = self.public_catalog.read_raw_csv(doc_id)
            if (table["source_version"] != source_version
                    or original["source_version"] != source_version
                    or original["sha256"] != table["original_csv_sha256"]):
                raise ValueError("Public source version or original CSV hash differs")
            return {"doc_id": table["table_id"], "source_version": source_version,
                    "sha256": original["sha256"], "url": table["source_url"],
                    "source_kind": "official_tabfact_csv", "is_synthetic": False,
                    "publication_date": None,
                    "publication_date_note": "Upstream table publication date is not supplied; repository version is separate",
                    "benchmark_version": self.public_catalog.version,
                    "original_csv_sha256": original["sha256"]}
        raw = self.catalog._documents[doc_id]
        if raw.get("sha256") != source_version:
            raise ValueError("Source version differs from registered original hash")
        relative = raw.get("pdf_path") or raw.get("text_path") or raw.get("raw_path")
        if not relative:
            raise ValueError("Registered source has no original file")
        path = (self.root / relative).resolve()
        if not path.is_relative_to((self.root / "data/raw").resolve()) or not path.is_file():
            raise ValueError("Registered original file missing or outside raw sources")
        if hashlib.sha256(path.read_bytes()).hexdigest() != source_version:
            raise ValueError("Original source hash mismatch")
        return self.catalog.list_documents([doc_id])[0]

    def evidence(self, item):
        if not isinstance(item, dict) or not all(item.get(key) for key in ("evidence_id", "doc_id", "source_version")):
            raise ValueError("Evidence needs ID, document and source version")
        document = self.source(item["doc_id"], item["source_version"])
        identifier = item["evidence_id"]
        if document.get("source_kind") == "workflow_guide":
            return self.workflow_sources.evidence(item)
        if document.get("source_kind") == "official_tabfact_csv":
            from enterprise_agent.benchmark_tools import source_table_evidence
            table = self.public_catalog.table(item["doc_id"])
            match = re.fullmatch(r"tabfact:(.+):([0-9a-f]{16}):r(\d+)", identifier)
            if (match is None or match[1] != item["doc_id"]
                    or match[2] != table["original_csv_sha256"][:16]):
                raise ValueError("Public evidence ID differs from registered original CSV")
            row_id = int(match[3])
            if not 0 <= row_id <= len(table["rows"]):
                raise ValueError("Public evidence row is outside original table")
            result = source_table_evidence(table, [row_id] if row_id else [])
            return {**result, "ok": True, "evidence_id": identifier,
                    "raw_text": result["text"], "document": document,
                    "is_synthetic": False, "pdf_page": None, "printed_page": None,
                    "line_start": None, "line_end": None}
        # Registered page IDs, versioned page reads and verifier-expanded quotes.
        # ev: identifiers hash a chunk identity, not just raw text. Resolve those
        # through the registered index before considering page reader formats.
        match = None if identifier.startswith("ev:") else re.search(r"(?:^|:)" + re.escape(item["doc_id"]) + r":p(\d+):L(\d+)(?:-(\d+))?(?::([0-9a-f]+))?$", identifier)
        if match:
            page, start = map(int, match.groups()[:2])
            end = int(match.group(3) or start)
            if end < start or end - start >= 2000:
                raise ValueError("Evidence line bounds are invalid")
            original_text = self.original_page(item["doc_id"], page)
            page_record = next((row for row in self.catalog._pages(item["doc_id"]) if row["pdf_page"] == page), None)
            if page_record is None:
                raise ValueError("Registered parsed page missing")
            is_original_id = identifier.startswith(("source:", "source-period:"))
            text = original_text if is_original_id else page_record.get("text", "")
            lines = text.splitlines()
            if start < 1 or end > len(lines):
                raise ValueError("Evidence lines do not exist in actual page")
            selected = "\n".join(lines[start - 1:end])
            result = {"ok": True, "doc_id": item["doc_id"], "pdf_page": page, "line_start": start, "line_end": end,
                      "raw_text": selected, "text": selected, "printed_page": page_record.get("printed_page"),
                      "is_synthetic": bool(document.get("is_synthetic")), "company": document.get("company"),
                      "report_period": document.get("report_period"), "document": document}
            if is_original_id and identifier.split(":")[1] != item["source_version"][:20]:
                raise ValueError("Original evidence ID source version differs")
            if not is_original_id and _line_content(original_text) != _line_content(page_record.get("text", "")):
                raise ValueError("Registered parsed page differs from original re-extraction; human repair required")
            text_hash = hashlib.sha256(result["raw_text"].encode()).hexdigest()
            if match.group(4) and not text_hash.startswith(match.group(4)):
                raise ValueError("Versioned evidence text hash mismatch")
            if identifier.startswith("context:") and identifier.split(":")[2] != text_hash[:20]:
                raise ValueError("Context evidence ID text hash mismatch")
        else:
            if self._chunks is None:
                config_path = self.root / "config/retrieval.json"
                config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {"index_dir": "data/indexes/current"}
                index_path = (self.root / config["index_dir"]).resolve()
                if not index_path.is_relative_to((self.root / "data/indexes").resolve()):
                    raise ValueError("Configured index must remain in registered index directory")
                path = index_path / "chunks.jsonl"
                self._chunks = {}
                if path.exists():
                    manifest_path = index_path / "manifest.json"
                    if not manifest_path.exists():
                        raise ValueError("Registered chunk evidence requires index manifest")
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    expected = manifest.get("indexed_artifacts_sha256", {}).get("chunks.jsonl")
                    raw_chunks = path.read_bytes()
                    if not expected or hashlib.sha256(raw_chunks).hexdigest() != expected:
                        raise ValueError("Registered index chunk manifest integrity check failed")
                    for line in raw_chunks.decode("utf-8").splitlines():
                        row = json.loads(line)
                        self._chunks[row["evidence_id"]] = row
            chunk = self._chunks.get(identifier)
            if not chunk or chunk["doc_id"] != item["doc_id"] or chunk["source_version"] != item["source_version"]:
                raise ValueError("Evidence ID is not registered in current evidence corpus")
            result = self.catalog.read_fragment(chunk["doc_id"], chunk["pdf_page"], chunk["line_start"], chunk["line_end"] - chunk["line_start"] + 1)
            if hashlib.sha256(result["raw_text"].encode()).hexdigest() != chunk["raw_text_sha256"]:
                raise ValueError("Indexed evidence differs from registered page text")
            original_text = self.original_page(item["doc_id"], result["pdf_page"])
            parsed_text = next(row["text"] for row in self.catalog._pages(item["doc_id"]) if row["pdf_page"] == result["pdf_page"])
            if _line_content(original_text) != _line_content(parsed_text):
                raise ValueError("Indexed parsed page differs from original re-extraction; human repair required")
        return {**result, "evidence_id": identifier, "source_version": item["source_version"]}

    def validate_publication(self, card, validation):
        if not isinstance(validation, dict) or set(validation) - {"source_checks", "semantic_review", "record_ids", "note", "review_mode", "human_review_status"}:
            raise ValueError("Approval requires concrete source checks and explicit human semantic review")
        checks = validation.get("source_checks")
        human = validation.get("semantic_review")
        if (not isinstance(checks, list) or not checks or len(checks) > 30
                or not isinstance(human, dict) or human.get("decision") != "supports"
                or not isinstance(human.get("rationale"), str) or len(human["rationale"].strip()) < 5):
            raise ValueError("A checkbox or passed:true is not publication evidence")
        review_mode = validation.get("review_mode", "human_review")
        if review_mode not in {"human_review", "program_demo"}:
            raise ValueError("Unknown semantic review mode")
        if review_mode == "program_demo" and not card["is_synthetic"]:
            raise ValueError("Program demonstration approval is limited to explicit synthetic knowledge")
        if review_mode == "program_demo" and validation.get("human_review_status") != "pending":
            raise ValueError("Program demo must preserve independent human review as pending")
        if not card["supporting_evidence"] or not card["dependencies"]:
            raise ValueError("Unsupported candidate cannot be published")
        if card["kind"] == "fact" and (not card["conditions"]["companies"] or not card["conditions"]["report_periods"] or not card["conditions"]["metrics"] or not card.get("metric_scope")):
            raise ValueError("Facts require explicit company, report period, metric and metric scope")
        if card["kind"] == "fact" and any(dep.get("dependency_kind") == "illustrative" for dep in card["dependencies"]):
            raise ValueError("A fact cannot evade source correction through an illustrative dependency")
        if card["kind"] != "fact" and (not card["steps"] or not card["exceptions"]):
            raise ValueError("Methods and corrections require steps and explicit exceptions")
        sources = {(dep["doc_id"], dep["source_version"]): self.source(dep["doc_id"], dep["source_version"]) for dep in card["dependencies"]}
        evidence = {item["evidence_id"]: self.evidence(item) for item in card["supporting_evidence"]}
        for item in evidence.values():
            if (item["doc_id"], item["source_version"]) not in sources:
                raise ValueError("Supporting evidence is not included in source dependencies")
            if bool(item.get("is_synthetic")) and not card["is_synthetic"]:
                raise ValueError("Synthetic source must remain explicitly synthetic")
        observations = []
        covered = set()
        for check in checks:
            if not isinstance(check, dict) or set(check) - {"evidence_id", "quote", "assessment"}:
                raise ValueError("Invalid concrete source check")
            item = evidence.get(check.get("evidence_id"))
            quote, assessment = check.get("quote"), check.get("assessment")
            if (not item or not isinstance(quote, str) or not quote.strip() or quote not in item["raw_text"]
                    or not isinstance(assessment, str) or len(assessment.strip()) < 5):
                raise ValueError("Reviewer quote must match actual original evidence")
            covered.add(item["evidence_id"])
            observations.append({**check, "doc_id": item["doc_id"], "source_version": item["source_version"], "pdf_page": item["pdf_page"], "line_start": item["line_start"], "line_end": item["line_end"], "original_position": item.get("original_position"), "raw_text_sha256": hashlib.sha256(item["raw_text"].encode()).hexdigest(), "quote_matches_original": True})
        if covered != set(evidence):
            raise ValueError("Every supporting evidence item requires a concrete source check")
        if card["kind"] == "fact" and card.get("fact"):
            fact = card["fact"]
            if any(fact.get(key) and fact[key] not in card["conditions"][scope] for key, scope in (("company", "companies"), ("report_period", "report_periods"), ("metric", "metrics"))):
                raise ValueError("Structured fact object differs from applicability scope")
            if fact.get("value"):
                quotes = "\n".join(item["quote"] for item in observations).replace(",", "").replace("，", "")
                try:
                    expected = Decimal(fact["value"].replace(",", "").replace("，", ""))
                    if not expected.is_finite():
                        raise ValueError("Fact value must be finite")
                except InvalidOperation as error:
                    raise ValueError("Fact value must be a finite decimal") from error
                values = [Decimal(value) for value in re.findall(r"(?<![\d.])[-+]?\d+(?:\.\d+)?(?![\d.])", quotes)]
                if expected not in values or not fact.get("unit") or fact["unit"] not in quotes:
                    raise ValueError("Numeric fact value and unit must occur in checked original quotes")
        origins = []
        for identifier in list(dict.fromkeys(card["origin_records"] + validation.get("record_ids", []))):
            record = read_saved_candidate(self.root, identifier, runtime_dir=self.origin_runtime_dir)
            origins.append({"record_id": identifier, "status": record.get("status", record.get("review_status")), "payload_sha256": hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True).encode()).hexdigest()})
        tasks = []
        if card["origin_tasks"]:
            path = self.origin_runtime_dir / "audit.sqlite3"
            if not path.exists():
                raise ValueError("Origin task audit is unavailable")
            with readonly_db(path) as db:
                db.row_factory = sqlite3.Row
                for task_id in card["origin_tasks"]:
                    run = db.execute("SELECT task_id,session_id,mode,status FROM runs WHERE task_id=?", (task_id,)).fetchone()
                    if run is None:
                        raise ValueError("Origin task does not exist in saved task audit")
                    tasks.append(dict(run))
        return {"executed": True, "source_hashes_checked": True, "source_checks": observations,
                "review_mode": review_mode, "human_review_status": "pending" if review_mode == "program_demo" else "reviewer_recorded",
                "origin_records_checked": origins, "semantic_review": human,
                "origin_tasks_checked": tasks,
                "boundary": "Original-file integrity and exact parsed evidence quotes are program checks. Meaning, fiscal scope and table interpretation are the named human reviewer's judgment; not model self-proof or full-PDF visual validation."}
