"""Traceable BM25/BGE/RRF over only registered public corpus pages."""

import hashlib
import json
import logging
import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from importlib.metadata import version as package_version
from pathlib import Path

import numpy as np

from enterprise_agent.catalog import DataCatalog
from enterprise_agent.chunking import chunk_page, compact_text
from enterprise_agent.embedding import BGEEncoder, MODEL_FILES, MODEL_NAME, MODEL_REVISION


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _relative_path(root, value, prefix):
    if not isinstance(value, str) or Path(value).is_absolute() or ".." in Path(value).parts:
        raise ValueError("Index/model paths must be safe relative project paths")
    path = (root / value).resolve()
    if not path.is_relative_to(root) or not path.is_relative_to((root / prefix).resolve()):
        raise ValueError(f"Path must remain within {prefix}")
    return path


def load_retrieval_config(root, config=None):
    root = Path(root).resolve()
    if config is None:
        config = json.loads((root / "config" / "retrieval.json").read_text(encoding="utf-8"))
    elif isinstance(config, (str, Path)):
        config = json.loads(Path(config).read_text(encoding="utf-8"))
    config = json.loads(json.dumps(config))
    if config.get("schema_version") != 1:
        raise ValueError("Unsupported retrieval config schema")
    _relative_path(root, config["index_dir"], "data/indexes")
    model = config["model"]
    _relative_path(root, model["local_path"], "models")
    if model["name"] != MODEL_NAME or model["revision"] != MODEL_REVISION:
        raise ValueError("BGE model name/revision must match the pinned engineering model")
    if model["pooling"] != "cls" or model["normalize"] is not True:
        raise ValueError("BGE requires CLS pooling and normalized vectors")
    if not isinstance(model["query_instruction"], str) or not model["query_instruction"]:
        raise ValueError("BGE query instruction is required")
    for key, maximum in (("max_tokens", 512), ("batch_size", 128), ("cpu_threads", 16)):
        if type(model[key]) is not int or not 1 <= model[key] <= maximum:
            raise ValueError(f"Invalid BGE {key}")
    chunk = config["chunking"]
    if chunk["version"] != "layout-line-window-v1":
        raise ValueError("Unsupported chunking version")
    chunk.setdefault("overlap_rule", "min(overlap_lines,max(1,floor(window_lines/3)))")
    if chunk["overlap_rule"] != "min(overlap_lines,max(1,floor(window_lines/3)))":
        raise ValueError("Unsupported chunk overlap rule")
    if type(chunk["max_lines"]) is not int or not 4 <= chunk["max_lines"] <= 80:
        raise ValueError("max_lines must be 4..80")
    for name in ("target_chars", "overlap_lines", "table_context_lines"):
        if type(chunk[name]) is not int or chunk[name] < 0:
            raise ValueError(f"Invalid chunking {name}")
    if not 80 <= chunk["target_chars"] <= 4000 or chunk["overlap_lines"] >= chunk["max_lines"]:
        raise ValueError("Invalid chunking window bounds")
    if not 0 <= chunk["table_context_lines"] < chunk["max_lines"]:
        raise ValueError("Invalid table context bounds")
    bm25 = config["bm25"]
    bm25.setdefault("idf", "ln(1+(N-df+0.5)/(df+0.5))")
    if bm25["idf"] != "ln(1+(N-df+0.5)/(df+0.5))":
        raise ValueError("Unsupported BM25 IDF formula")
    if bm25["tokenizer"] != "jieba-precise-v1" or not 0 < bm25["k1"] <= 3 or not 0 <= bm25["b"] <= 1:
        raise ValueError("Invalid BM25 configuration")
    query = config["retrieval"]
    query.setdefault("default_mode", "rrf")
    if query["default_mode"] not in {"bm25", "bge", "rrf"}:
        raise ValueError("Unknown default retrieval mode")
    _query_parameters(query["top_k"], query["candidate_k"], query["rrf_k"])
    return config


def _query_parameters(top_k, candidate_k, rrf_k):
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError("top_k must be 1..20")
    if type(candidate_k) is not int or not top_k <= candidate_k <= 100:
        raise ValueError("candidate_k must be top_k..100")
    if type(rrf_k) is not int or not 1 <= rrf_k <= 1000:
        raise ValueError("RRF constant must be 1..1000")


def index_settings(config):
    return {key: config[key] for key in ("schema_version", "model", "chunking", "bm25")}


def implementation_hashes():
    return {name: file_hash(Path(__file__).parent / name)
            for name in ("chunking.py", "embedding.py", "retrieval.py")}


def library_versions():
    return {name: package_version(name) for name in
            ("numpy", "jieba", "transformers", "torch", "huggingface-hub")}


def version_identity(manifest):
    return {key: manifest[key] for key in
            ("source_inputs", "index_settings", "model_files_sha256", "bge_available",
             "implementation_sha256", "library_versions", "indexed_artifacts_sha256")}


def identity_version(identity):
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]


def _save_manifest(root, target, manifest):
    manifest["version_identity"] = version_identity(manifest)
    manifest["index_version"] = identity_version(manifest["version_identity"])
    (target / "manifest.json.tmp").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
    (target / "manifest.json.tmp").replace(target / "manifest.json")
    record = root / "artifacts" / "index_build_manifest.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _tokens(text):
    import jieba
    jieba.setLogLevel(logging.ERROR)
    return [token.lower() for token in jieba.cut(compact_text(text), HMM=False)
            if token.strip() and re.search(r"[\w\u4e00-\u9fff]", token)]


def _bm25(corpus, config):
    return BM25(corpus, k1=config["k1"], b=config["b"])


class BM25:
    """Positive-IDF BM25: ln(1+(N-df+.5)/(df+.5)), including N=1 subsets."""

    def __init__(self, corpus, k1=1.5, b=0.75):
        self.counts = [Counter(tokens) for tokens in corpus]
        self.lengths = np.array([len(tokens) for tokens in corpus], dtype="float64")
        self.average_length = float(self.lengths.mean()) if len(corpus) else 0.0
        self.k1, self.b = k1, b
        frequencies = Counter(term for counts in self.counts for term in counts)
        self.idf = {term: math.log1p((len(corpus) - df + 0.5) / (df + 0.5))
                    for term, df in frequencies.items()}

    def get_scores(self, query):
        scores = np.zeros(len(self.counts), dtype="float64")
        if not self.average_length:
            return scores
        normalization = self.k1 * (1 - self.b + self.b * self.lengths / self.average_length)
        for term in query:
            if term not in self.idf:
                continue
            frequency = np.array([counts.get(term, 0) for counts in self.counts])
            scores += self.idf[term] * frequency * (self.k1 + 1) / (frequency + normalization)
        return scores


def build_index(root, config=None, include_bge=True):
    root = Path(root).resolve()
    config = load_retrieval_config(root, config)
    catalog = DataCatalog(root)
    chunks, inputs, per_doc = [], {}, {}
    parse_status, table_status = {}, {}
    for doc_id, document in catalog._documents.items():
        pages_path = (root / document["pages_path"]).resolve()
        pages = catalog._pages(doc_id)  # Path guard remains DataCatalog's responsibility.
        inputs[document["pages_path"]] = file_hash(pages_path)
        produced = []
        for page in pages:
            status = page.get("parse_status", "unknown")
            parse_status[status] = parse_status.get(status, 0) + 1
            produced.extend(chunk_page(document, page, config["chunking"]))
        per_doc[doc_id] = {"pages": len(pages), "chunks": len(produced),
                           "source_version": document["sha256"],
                           "publication_date": document.get("publication_date")}
        chunks.extend(produced)
    if not chunks:
        raise ValueError("No nonempty registered corpus pages to index")
    inputs["data/corpus/catalog.json"] = file_hash(root / "data/corpus/catalog.json")
    for chunk in chunks:
        status = chunk["table_layout_status"]
        table_status[status] = table_status.get(status, 0) + 1
    tokens = [_tokens(chunk["embedding_text"]) for chunk in chunks]
    model_hashes = {}
    matrix, encoder = None, None
    if include_bge:
        encoder = BGEEncoder(root, config["model"])
        matrix = encoder.encode([chunk["embedding_text"] for chunk in chunks])
        for name in MODEL_FILES:
            path = root / config["model"]["local_path"] / name
            if path.is_file():
                model_hashes[name] = file_hash(path)
    target = _relative_path(root, config["index_dir"], "data/indexes")
    target.mkdir(parents=True, exist_ok=True)
    artifacts = {"chunks.jsonl": "\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n",
                 "tokens.json": json.dumps(tokens, ensure_ascii=False)}
    for name, content in artifacts.items():
        temp = target / (name + ".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(target / name)
    if matrix is not None:
        with (target / "embeddings.npy.tmp").open("wb") as stream:
            np.save(stream, matrix, allow_pickle=False)
        (target / "embeddings.npy.tmp").replace(target / "embeddings.npy")
    manifest = {"schema_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(), "config": config,
                "index_settings": index_settings(config), "source_inputs": inputs,
                "model_files_sha256": model_hashes, "bge_available": include_bge,
                "chunk_count": len(chunks), "per_document": per_doc,
                "page_parse_status_counts": parse_status, "table_status_counts": table_status,
                "embedding_shape": list(matrix.shape) if matrix is not None else None,
                "embedding_truncated_chunks": encoder.truncated_count if encoder else None,
                "implementation_sha256": implementation_hashes(),
                "library_versions": library_versions(),
                "notice": "未审核抽取页照实保留状态；布局启发式不保证单元格与跨页表正确。",
                "indexed_artifacts_sha256": {name: file_hash(target / name) for name in
                                             [*artifacts, *(["embeddings.npy"] if include_bge else [])]}}
    return _save_manifest(root, target, manifest)


def refresh_legacy_identity(root, config=None):
    """One-time migration of pre-evaluation identity; never change vectors/text."""
    root = Path(root).resolve()
    config = load_retrieval_config(root, config)
    target = _relative_path(root, config["index_dir"], "data/indexes")
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    if "version_identity" in manifest:
        raise ValueError("This index has a full identity; use a normal rebuild for changes")
    if manifest["index_settings"] != index_settings(config):
        raise ValueError("Index settings changed; rebuild the index")
    current = implementation_hashes()
    for name in ("chunking.py", "embedding.py"):
        if current[name] != manifest["implementation_sha256"][name]:
            raise ValueError("Embedding/chunking implementation changed; full rebuild required")
    if library_versions() != manifest["library_versions"]:
        raise ValueError("Runtime libraries changed; full rebuild required")
    for relative, digest in manifest["source_inputs"].items():
        path = (root / relative).resolve()
        if not path.is_relative_to(root / "data/corpus") or file_hash(path) != digest:
            raise ValueError("Corpus changed; full rebuild required")
    for name, digest in manifest["indexed_artifacts_sha256"].items():
        if Path(name).name != name or file_hash(target / name) != digest:
            raise ValueError("Index payload changed; full rebuild required")
    for name, digest in manifest["model_files_sha256"].items():
        if Path(name).name != name or file_hash(root / config["model"]["local_path"] / name) != digest:
            raise ValueError("Model file changed; full rebuild required")
    catalog = DataCatalog(root)
    chunks = [chunk for doc_id, doc in catalog._documents.items() for page in catalog._pages(doc_id)
              for chunk in chunk_page(doc, page, config["chunking"])]
    chunks_content = "\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n"
    tokens_content = json.dumps([_tokens(c["embedding_text"]) for c in chunks], ensure_ascii=False)
    for name, content in (("chunks.jsonl", chunks_content), ("tokens.json", tokens_content)):
        # Hash verification above checks exact bytes; read_text normalizes OS newlines.
        if (target / name).read_text(encoding="utf-8") != content:
            raise ValueError("Regenerated text/tokens differ; full rebuild required")
    manifest["identity_migration"] = {"previous_index_version": manifest["index_version"],
                                     "at": datetime.now(timezone.utc).isoformat(),
                                     "reason": "Add verified implementation/library/payload identity before dev evaluation",
                                     "embeddings_reused_without_modification": True}
    manifest["implementation_sha256"] = current
    return _save_manifest(root, target, manifest)


class EvidenceIndex:
    def __init__(self, root, config=None):
        self.root = Path(root).resolve()
        self.config = load_retrieval_config(self.root, config)
        self.path = _relative_path(self.root, self.config["index_dir"], "data/indexes")
        self.manifest = json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))
        self.index_version = self.manifest["index_version"]
        if (self.manifest.get("version_identity") != version_identity(self.manifest)
                or identity_version(self.manifest["version_identity"]) != self.index_version):
            raise ValueError("Index identity is incomplete or changed; rebuild the index")
        if self.manifest["index_settings"] != index_settings(self.config):
            raise ValueError("Index settings changed; rebuild the index")
        self.assert_current()
        for name, digest in self.manifest["indexed_artifacts_sha256"].items():
            if Path(name).name != name or file_hash(self.path / name) != digest:
                raise ValueError("Index artifact hash mismatch")
        self.chunks = [json.loads(line) for line in
                       (self.path / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
        self._lookup = {chunk["evidence_id"]: chunk for chunk in self.chunks}
        self.tokens = json.loads((self.path / "tokens.json").read_text(encoding="utf-8"))
        self.matrix = (np.load(self.path / "embeddings.npy", allow_pickle=False)
                       if self.manifest["bge_available"] else None)
        self.catalog = DataCatalog(self.root)
        self._encoder = None
        self._query_cache = {}
        self._bm25_cache = {}

    def assert_current(self):
        """Guard every B read/navigation call, including after DataCatalog caching."""
        if implementation_hashes() != self.manifest["implementation_sha256"]:
            raise ValueError("Retrieval implementation changed; rebuild the index")
        if library_versions() != self.manifest["library_versions"]:
            raise ValueError("Retrieval runtime libraries changed; rebuild the index")
        current_manifest = json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))
        if current_manifest.get("index_version") != self.index_version:
            raise ValueError("Index version changed; reload the rebuilt index")
        for relative, digest in self.manifest["source_inputs"].items():
            path = (self.root / relative).resolve()
            if not path.is_relative_to(self.root / "data/corpus"):
                raise ValueError("Manifest input is outside registered corpus")
            if file_hash(path) != digest:
                raise ValueError("Corpus changed since index build; rebuild before retrieval")
        return True

    def _eligible(self, doc_ids=None, companies=None, report_periods=None, available_on=None):
        for name, values in (("doc_ids", doc_ids), ("companies", companies),
                             ("report_periods", report_periods)):
            if values is not None and (not isinstance(values, (list, tuple))
                                       or any(not isinstance(v, str) for v in values)):
                raise ValueError(f"{name} must be a list of strings")
        if doc_ids is not None:
            self.catalog.list_documents(doc_ids)
        cutoff = self._date(available_on) if available_on is not None else None
        indexes = []
        for i, chunk in enumerate(self.chunks):
            if doc_ids is not None and chunk["doc_id"] not in doc_ids:
                continue
            if companies is not None and chunk["company"] not in companies:
                continue
            if report_periods is not None and chunk["report_period"] not in report_periods:
                continue
            if cutoff is not None:
                published = chunk.get("publication_date")
                if not published or self._date(published) > cutoff:
                    continue
            indexes.append(i)
        return indexes

    @staticmethod
    def _date(value):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("available_on must be an ISO YYYY-MM-DD date")
        return date.fromisoformat(value)

    def search(self, query, mode="rrf", top_k=None, doc_ids=None, companies=None,
               report_periods=None, available_on=None, rrf_k=None, candidate_k=None):
        self.assert_current()
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 500:
            raise ValueError("query must be 1..500 characters")
        if mode not in {"bm25", "bge", "rrf"}:
            raise ValueError("mode must be bm25, bge or rrf")
        defaults = self.config["retrieval"]
        top_k = defaults["top_k"] if top_k is None else top_k
        candidate_k = defaults["candidate_k"] if candidate_k is None else candidate_k
        rrf_k = defaults["rrf_k"] if rrf_k is None else rrf_k
        _query_parameters(top_k, candidate_k, rrf_k)
        indexes = self._eligible(doc_ids, companies, report_periods, available_on)
        filters = {"doc_ids": doc_ids, "companies": companies, "report_periods": report_periods,
                   "available_on": available_on}
        parameters = {"top_k": top_k, "candidate_k": candidate_k, "rrf_k": rrf_k,
                      "default_mode": defaults["default_mode"],
                      "index_settings": index_settings(self.config)}
        base = {"ok": True, "query": query.strip(), "mode": mode, "filters": filters,
                "index_version": self.index_version, "config": parameters,
                "eligible_chunk_count": len(indexes), "results": [],
                "notice": "搜索结果是导航，引用前需read_evidence实际读取；非相关性保证。"}
        if not indexes:
            return base
        lexical, semantic = [], []
        if mode in {"bm25", "rrf"}:
            key = tuple(indexes)
            if key not in self._bm25_cache:
                self._bm25_cache[key] = _bm25([self.tokens[i] for i in indexes], self.config["bm25"])
            scores = self._bm25_cache[key].get_scores(_tokens(query))
            lexical = sorted(((i, float(score)) for i, score in zip(indexes, scores)
                              if score > 0), key=lambda pair: (-pair[1], pair[0]))[:candidate_k]
        if mode in {"bge", "rrf"}:
            if self.matrix is None:
                raise ValueError("BGE vectors absent; rebuild without --bm25-only")
            if query not in self._query_cache:
                if self._encoder is None:
                    for name, digest in self.manifest["model_files_sha256"].items():
                        if file_hash(self.root / self.config["model"]["local_path"] / name) != digest:
                            raise ValueError("BGE model file hash changed; rebuild index")
                    self._encoder = BGEEncoder(self.root, self.config["model"])
                self._query_cache[query] = self._encoder.encode([query.strip()], is_query=True)[0]
            scores = self.matrix[indexes] @ self._query_cache[query]
            semantic = sorted(zip(indexes, map(float, scores)),
                              key=lambda pair: (-pair[1], pair[0]))[:candidate_k]
        bm25_ranks = {i: rank for rank, (i, _) in enumerate(lexical, 1)}
        bge_ranks = {i: rank for rank, (i, _) in enumerate(semantic, 1)}
        if mode == "bm25":
            ranked = lexical
        elif mode == "bge":
            ranked = semantic
        else:
            scores = {}
            for ranks in (bm25_ranks, bge_ranks):
                for i, rank in ranks.items():
                    scores[i] = scores.get(i, 0.0) + 1.0 / (rrf_k + rank)
            ranked = sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
        private = {"raw_text", "embedding_text", "raw_text_sha256"}
        for rank, (i, score) in enumerate(ranked[:top_k], 1):
            result = {k: v for k, v in self.chunks[i].items() if k not in private}
            result.update({"rank": rank, "score": score,
                           "bm25_rank": bm25_ranks.get(i), "bge_rank": bge_ranks.get(i),
                           "snippet": self.chunks[i]["embedding_text"][:400]})
            base["results"].append(result)
        return base

    def read(self, evidence_id, doc_ids=None, available_on=None):
        self.assert_current()
        if not isinstance(evidence_id, str) or evidence_id not in self._lookup:
            raise ValueError("Unknown evidence ID in this index")
        chunk = self._lookup[evidence_id]
        allowed = self._eligible(doc_ids=doc_ids, available_on=available_on)
        if not any(self.chunks[i]["evidence_id"] == evidence_id for i in allowed):
            raise ValueError("Evidence is outside selected documents/availability date")
        source = self.catalog.read_fragment(chunk["doc_id"], chunk["pdf_page"],
                                            chunk["line_start"],
                                            chunk["line_end"] - chunk["line_start"] + 1)
        if hashlib.sha256(source["raw_text"].encode()).hexdigest() != chunk["raw_text_sha256"]:
            raise ValueError("Evidence text changed; rebuild index")
        source.update({"evidence_id": evidence_id, "source_version": chunk["source_version"],
                       "index_version": self.index_version,
                       "publication_date": chunk.get("publication_date"),
                       "printed_page_status": chunk["printed_page_status"],
                       "table_layout_status": chunk["table_layout_status"],
                       "table_notice": chunk["table_notice"],
                       "correction_ids": chunk["correction_ids"]})
        return source
