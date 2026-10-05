"""Download immutable public annual reports and retain page-level source text.

Run from the project root. Existing PDFs are reused and hashed; --download
is only needed to obtain missing public PDFs. No evaluation annotations are read.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    dict(doc_id="midea_2023", company="美的集团", company_code="000333", report_period="2023", publication_date="2024-03-28", publication_date_status="cninfo_disclosure_date", publication_date_source="https://static.cninfo.com.cn/finalpage/2024-03-28/1219429374.PDF", title="美的集团股份有限公司2023年年度报告", url="https://static.cninfo.com.cn/finalpage/2024-03-28/1219429374.PDF"),
    dict(doc_id="midea_2024", company="美的集团", company_code="000333", report_period="2024", publication_date="2025-03-29", publication_date_status="cninfo_disclosure_date_metadata_retained", publication_date_source="https://static.cninfo.com.cn/finalpage/2025-03-29/1222951181.PDF", title="美的集团股份有限公司2024年年度报告", url="https://www.midea.com.cn/content/dam/mideacn-aem/投资者关系/投资者关系文件总览/2024文件/美的集团-2024年年度报告.PDF.coredownload.inline.pdf"),
    dict(doc_id="haier_2023", company="海尔智家", company_code="600690", report_period="2023", publication_date="2024-03-28", publication_date_status="cninfo_disclosure_date", publication_date_source="https://www.cninfo.com.cn/new/hisAnnouncement/query", title="海尔智家股份有限公司2023年年度报告（中国会计准则）", url="https://static.cninfo.com.cn/finalpage/2024-03-28/1219427279.PDF", original_official_url="https://smart-home.haier.com/cn/gpxx/yjbg/P020240403631723266660.pdf", source_fallback_reason="Official company PDF returned HTML error page; CNINFO public disclosure used."),
    dict(doc_id="haier_2024", company="海尔智家", company_code="600690", report_period="2024", publication_date="2025-03-28", publication_date_status="cninfo_disclosure_date", publication_date_source="https://www.cninfo.com.cn/new/hisAnnouncement/query", title="海尔智家股份有限公司2024年年度报告（中国会计准则）", url="https://static.cninfo.com.cn/finalpage/2025-03-28/1222926246.PDF", original_official_url="https://smart-home.haier.com/cn/gpxx/yjbg/P020250409506977469534.pdf", source_fallback_reason="Official company PDF unavailable; CNINFO public disclosure used. Company listing date 2025-03-27 differs from formal disclosure 2025-03-28."),
    dict(doc_id="gree_2023", company="格力电器", company_code="000651", report_period="2023", publication_date="2024-04-30", publication_date_status="cninfo_disclosure_date", publication_date_source="https://static.cninfo.com.cn/finalpage/2024-04-30/1219928418.PDF", title="珠海格力电器股份有限公司2023年年度报告", url="https://static.cninfo.com.cn/finalpage/2024-04-30/1219928418.PDF"),
    dict(doc_id="gree_2024", company="格力电器", company_code="000651", report_period="2024", publication_date="2025-04-28", publication_date_status="cninfo_disclosure_date", publication_date_source="https://static.cninfo.com.cn/finalpage/2025-04-28/1223330631.PDF", title="珠海格力电器股份有限公司2024年年度报告", url="https://static.cninfo.com.cn/finalpage/2025-04-28/1223330631.PDF"),
]


def printed_page(text: str) -> tuple[str | None, str]:
    """Read the extracted footer, never infer a constant PDF/page offset."""
    footer = "\n".join(text.splitlines()[-12:])
    patterns = [r"第\s*(\d+)\s*页\s*共\s*\d+\s*页", r"(?m)^\s*(\d+)\s*/\s*\d+\s*$", r"(?m)^\s*-\s*(\d+)\s*-\s*$"]
    for pattern in patterns:
        matches = re.findall(pattern, footer)
        if len(set(matches)) == 1:
            return matches[0], "extracted_footer_unreviewed"
        if len(set(matches)) > 1:
            return None, "ambiguous_footer"
    nonempty = [line.strip() for line in text.splitlines() if line.strip()]
    if nonempty and re.fullmatch(r"\d{1,3}", nonempty[-1]):
        return nonempty[-1], "extracted_final_footer_unreviewed"
    return None, "not_detected"


def apply_corrections(doc_id: str, pages: list[dict], path: Path) -> None:
    """Apply approved full-page text corrections, preserving extracted originals."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("doc_id") != doc_id or record.get("status") != "approved":
            continue
        required = ("id", "pdf_page", "old_text_sha256", "new_text", "reason", "actor", "timestamp")
        if not all(key in record for key in required):
            raise ValueError("Correction missing required provenance fields")
        page_number = record["pdf_page"]
        if not isinstance(page_number, int) or not 1 <= page_number <= len(pages):
            raise ValueError("Correction PDF page outside source document")
        page = pages[page_number - 1]
        current_hash = hashlib.sha256(page["text"].encode("utf-8")).hexdigest()
        if current_hash != record["old_text_sha256"]:
            raise ValueError(f"Correction source changed: {record['id']}")
        if not isinstance(record["new_text"], str) or not record["new_text"].strip():
            raise ValueError("Correction text must be nonempty")
        page.setdefault("raw_extracted_text", page["text"])
        page["text"] = record["new_text"]
        page["parse_status"] = "human_corrected_with_record"
        page.setdefault("correction_ids", []).append(record["id"])


def collect(source: dict, allow_download: bool, use_corrections: bool = False) -> dict:
    source = source.copy()
    path = ROOT / "data" / "raw" / f"{source['doc_id']}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        if not allow_download:
            raise FileNotFoundError(f"Missing {path.name}; pass --download")
        url = urllib.parse.quote(source["url"], safe=":/?=&.%")
        request = urllib.request.Request(url, headers={"User-Agent": "EnterpriseIntelligenceCoursework/1.0"})
        payload = urllib.request.urlopen(request, timeout=90).read()
        if not payload.startswith(b"%PDF-"):
            raise ValueError(f"Expected PDF from {source['url']}")
        path.write_bytes(payload)
    payload = path.read_bytes()
    reader = PdfReader(path)
    pages = []
    errors = []
    for index, page in enumerate(reader.pages, 1):
        try:
            # Layout extraction retains table headings/units and relative columns.
            text = page.extract_text(extraction_mode="layout") or ""
            status = "text_extracted_unreviewed" if text.strip() else "empty_requires_manual_review"
            number, number_status = printed_page(text)
        except Exception as exc:
            text, number, number_status = "", None, "not_detected"
            status = "extraction_failed_requires_manual_review"
            errors.append(dict(pdf_page=index, error_type=type(exc).__name__, message=str(exc)))
        pages.append(dict(pdf_page=index, printed_page=number, printed_page_status=number_status, text=text, parse_status=status))
    if use_corrections:
        apply_corrections(source["doc_id"], pages, ROOT / "data/corpus/corrections.jsonl")
    pages_path = ROOT / "data" / "corpus" / "pages" / f"{source['doc_id']}.json"
    pages_path.parent.mkdir(parents=True, exist_ok=True)
    pages_path.write_text(json.dumps(pages, ensure_ascii=False, indent=2), encoding="utf-8")
    # Navigation is derived solely from source text, not QA/evaluation labels.
    navigation = []
    for page in pages:
        topics = [term for term in ("研发投入", "研发费用", "主要会计数据", "营业收入") if term in page["text"].replace(" ", "")]
        if topics:
            navigation.append(dict(pdf_page=page["pdf_page"], printed_page=page["printed_page"], topics=topics))
    source.update(sha256=hashlib.sha256(payload).hexdigest(), pdf_path=path.relative_to(ROOT).as_posix(), pages_path=pages_path.relative_to(ROOT).as_posix(), is_synthetic=False, source_kind="public_annual_report", page_count=len(pages), parse_status="partial_requires_manual_review" if errors or any(p["parse_status"] != "text_extracted_unreviewed" for p in pages) else "text_extracted_unreviewed", collection_time=datetime.now(timezone.utc).isoformat(), extraction_method="pypdf_layout", errors=errors, navigation=navigation, reuse_notice="Public disclosure; no open redistribution license inferred. Original copyright retained; local coursework use; retain official URL.")
    return source


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--apply-corrections", action="store_true", help="Apply approved append-only page corrections after original extraction")
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=3) as executor:
        catalog = list(executor.map(lambda item: collect(item, args.download, args.apply_corrections), SOURCES))
    target = ROOT / "data" / "corpus" / "catalog.json"
    target.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    corrections = ROOT / "data" / "corpus" / "corrections.jsonl"
    if not corrections.exists():
        corrections.write_text("", encoding="utf-8")
    print(json.dumps({"real_documents": len(catalog), "pages": sum(d["page_count"] for d in catalog), "pdf_bytes": sum((ROOT / d["pdf_path"]).stat().st_size for d in catalog)}, ensure_ascii=True))


if __name__ == "__main__":
    main()
