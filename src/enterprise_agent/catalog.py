"""Read a bounded, explicitly selected document corpus, never evaluation labels."""

import json
from pathlib import Path

PUBLIC_FIELDS = {
    "doc_id", "company", "company_code", "report_period", "publication_date", "title", "url",
    "sha256", "is_synthetic", "parse_status", "page_count", "source_kind", "publication_date_note",
    "printed_page_mapping_status", "navigation", "supersedes", "effective_date", "report_scope",
    "publication_date_status", "publication_date_basis", "reuse_notice", "date_discrepancy",
}


class DataCatalog:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.corpus_path = self.root / "data" / "corpus"
        path = self.corpus_path / "catalog.json"
        raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(raw, list):
            raise ValueError("catalog must be a document list")
        self._documents = {doc["doc_id"]: doc for doc in raw}
        if len(self._documents) != len(raw):
            raise ValueError("Duplicate document id")
        self.documents = self.list_documents()
        self._cache = {}

    def list_documents(self, allowed_doc_ids=None):
        ids = list(self._documents) if allowed_doc_ids is None else list(allowed_doc_ids)
        result = []
        for doc_id in ids:
            if doc_id not in self._documents:
                raise ValueError("Unknown document id")
            doc = self._documents[doc_id]
            result.append({key: value for key, value in doc.items() if key in PUBLIC_FIELDS})
        return result

    def _pages(self, doc_id):
        if doc_id not in self._documents:
            raise ValueError("Unknown document id")
        if doc_id not in self._cache:
            relative = self._documents[doc_id]["pages_path"]
            path = (self.root / relative).resolve()
            if not path.is_relative_to(self.corpus_path.resolve()) or path.suffix != ".json":
                raise ValueError("Page path must stay within the corpus")
            pages = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(pages, list):
                raise ValueError("Pages must be a list")
            self._cache[doc_id] = pages
        return self._cache[doc_id]

    def read_fragment(self, doc_id, pdf_page, start_line=1, max_lines=80):
        if any(type(value) is not int for value in (pdf_page, start_line, max_lines)):
            raise ValueError("Page and line parameters must be integers")
        if pdf_page < 1 or start_line < 1 or not 1 <= max_lines <= 80:
            raise ValueError("PDF page/line are 1-based; max_lines must be 1..80")
        page = next((p for p in self._pages(doc_id) if p["pdf_page"] == pdf_page), None)
        if page is None:
            raise ValueError("PDF page not found")
        lines = page.get("text", "").splitlines()
        if start_line > len(lines) and lines:
            raise ValueError("Line not found")
        selected = []
        size = 0
        truncated = False
        for line in lines[start_line - 1:start_line - 1 + max_lines]:
            if size + len(line) > 12000:
                truncated = True
                break
            selected.append(line)
            size += len(line)
        end_line = start_line + len(selected) - 1
        doc = self.list_documents([doc_id])[0]
        evidence_id = f"{doc_id}:p{pdf_page}:L{start_line}-{end_line}"
        return {
            "ok": True, "evidence_id": evidence_id, "doc_id": doc_id,
            "document": doc, "company": doc.get("company"),
            "report_period": doc.get("report_period"), "url": doc.get("url"),
            "sha256": doc.get("sha256"), "pdf_page": pdf_page,
            "printed_page": page.get("printed_page"), "line_start": start_line,
            "line_end": end_line, "parse_status": page.get("parse_status", "unknown"),
            "text": "\n".join(f"L{start_line + i}: {line}" for i, line in enumerate(selected)),
            "raw_text": "\n".join(selected), "truncated": truncated,
            "is_synthetic": bool(doc.get("is_synthetic")),
        }

    def find_pages(self, doc_id, keyword, max_results=5):
        if not isinstance(keyword, str) or not 1 <= len(keyword.strip()) <= 80:
            raise ValueError("keyword must be 1..80 characters")
        if type(max_results) is not int or not 1 <= max_results <= 10:
            raise ValueError("max_results must be 1..10")
        keyword = keyword.strip()
        matches = []
        for page in self._pages(doc_id):
            for index, line in enumerate(page.get("text", "").splitlines(), 1):
                if keyword in line or "".join(keyword.split()) in "".join(line.split()):
                    matches.append({"pdf_page": page["pdf_page"],
                                    "printed_page": page.get("printed_page"),
                                    "line": index, "snippet": line[:300]})
                    break
            if len(matches) >= max_results:
                break
        return {"ok": True, "doc_id": doc_id, "keyword": keyword, "matches": matches,
                "notice": "仅页内定位。作数值结论前用 read_document_fragment 读取完整表头上下文。"}
