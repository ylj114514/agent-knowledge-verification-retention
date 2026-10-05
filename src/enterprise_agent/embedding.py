"""A pinned local BGE encoder; never fallback to random or mocked embeddings."""

from pathlib import Path

import numpy as np

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
MODEL_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
MODEL_FILES = ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
               "vocab.txt", "special_tokens_map.json")


def download_model(root, config):
    from huggingface_hub import snapshot_download
    target = Path(root) / config["local_path"]
    target.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id=MODEL_NAME, revision=MODEL_REVISION, local_dir=str(target),
                      cache_dir=str(Path(root) / ".cache" / "models"),
                      allow_patterns=list(MODEL_FILES))
    return target


class BGEEncoder:
    def __init__(self, root, config):
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.config = config
        path = Path(root) / config["local_path"]
        if not (path / "model.safetensors").is_file():
            raise ValueError("Pinned BGE model is absent; rebuild with --download-model")
        torch.set_num_threads(config["cpu_threads"])
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        self.model = AutoModel.from_pretrained(str(path), local_files_only=True,
                                              use_safetensors=True).to("cpu")
        self.model.eval()
        self.truncated_count = 0

    def encode(self, texts, is_query=False):
        texts = [self.config["query_instruction"] + text if is_query else text for text in texts]
        vectors = []
        for start in range(0, len(texts), self.config["batch_size"]):
            batch = texts[start:start + self.config["batch_size"]]
            lengths = self.tokenizer(batch, truncation=False, return_length=True)["length"]
            self.truncated_count += sum(length > self.config["max_tokens"] for length in lengths)
            inputs = self.tokenizer(batch, padding=True, truncation=True,
                                    max_length=self.config["max_tokens"], return_tensors="pt")
            with self.torch.inference_mode():
                outputs = self.model(**inputs)
                embeddings = outputs.last_hidden_state[:, 0, :]
                embeddings = self.torch.nn.functional.normalize(embeddings, p=2, dim=1)
            vectors.append(embeddings.cpu().numpy().astype("float32"))
        if not vectors:
            return np.zeros((0, self.model.config.hidden_size), dtype="float32")
        return np.concatenate(vectors, axis=0)
