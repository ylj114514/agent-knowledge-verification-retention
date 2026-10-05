"""Deterministic page/line chunks from registered corpus; no evaluation inputs."""

import hashlib
import re


def compact_text(text):
    """Embedding/tokenizer text only. Stored evidence keeps every original space."""
    return "\n".join(re.sub(r"\s+", " ", line).strip() for line in text.splitlines()
                     if line.strip())


def _table_row(line):
    value = line.strip()
    return bool(value and (
        re.search(r"单位\s*[:：]", value)
        or (re.search(r"\S\s{2,}\S", line) and re.search(r"\d", value))
    ))


def _table_ranges(lines, context):
    """Layout heuristics, not a claim of validated cells or cross-page tables."""
    spans = []
    i = 0
    while i < len(lines):
        if not _table_row(lines[i]):
            i += 1
            continue
        start, end, count = i, i, 1
        j = i + 1
        while j < len(lines):
            if _table_row(lines[j]):
                end, count = j, count + 1
            elif lines[j].strip():
                break
            j += 1
        if count >= 2 or "单位" in lines[start]:
            spans.append((max(0, start - context), end + 1))
        i = max(i + 1, j)
    return spans


def chunk_page(document, page, config):
    """Produce raw contiguous spans. Short detected tables cannot be split midway."""
    lines = page.get("text", "").splitlines()
    if not any(line.strip() for line in lines):
        return []
    max_lines, target = config["max_lines"], config["target_chars"]
    overlap, context = config["overlap_lines"], config["table_context_lines"]
    tables = _table_ranges(lines, context)
    result, seen, cursor = [], set(), 0
    while cursor < len(lines):
        start = cursor
        for left, right in tables:
            if left < start < right and right - left <= max_lines:
                start = left
                break
        end, size = start, 0
        while end < len(lines) and end - start < max_lines:
            size += len(compact_text(lines[end]))
            end += 1
            if size >= target:
                break
        for left, right in tables:
            if left < end < right and right - start <= max_lines:
                end = right
        if end <= cursor:
            start, end = cursor, min(cursor + max_lines, len(lines))
        raw = "\n".join(lines[start:end])
        span = (start, end)
        if raw.strip() and span not in seen:
            seen.add(span)
            raw_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            source = document["sha256"]
            key = (f"{document['doc_id']}|{source}|{page['pdf_page']}|"
                   f"{start+1}|{end}|{raw_hash}")
            chunk_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]
            oversized = any(right - left > max_lines and left < end and right > start
                            for left, right in tables)
            result.append({
                "evidence_id": f"ev:{document['doc_id']}:p{page['pdf_page']}:"
                               f"L{start+1}-{end}:{chunk_hash}",
                "doc_id": document["doc_id"], "company": document.get("company"),
                "report_period": str(document.get("report_period", "")),
                "publication_date": document.get("publication_date"),
                "url": document.get("url"), "sha256": source, "source_version": source,
                "pdf_page": page["pdf_page"], "printed_page": page.get("printed_page"),
                "printed_page_status": page.get("printed_page_status", "unknown"),
                "line_start": start + 1, "line_end": end, "raw_text": raw,
                "raw_text_sha256": raw_hash,
                "embedding_text": compact_text(raw),
                "parse_status": page.get("parse_status", "unknown"),
                "is_synthetic": bool(document.get("is_synthetic")),
                "correction_ids": page.get("correction_ids", []),
                "table_layout_status": ("oversized_table_may_be_split" if oversized
                                        else "original_layout_heuristic_context"),
                "table_notice": "保留原文空白与行列位置；未做可靠单元格恢复；跨页表需另读相邻页。",
            })
        if end >= len(lines):
            break
        effective_overlap = min(overlap, max(1, (end - start) // 3))
        cursor = max(cursor + 1, end - effective_overlap)
    return result
