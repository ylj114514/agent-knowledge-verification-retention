"""Score existing real development runs; never send labels to the Agent."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.retrieval_eval import classify_agent_failure, load_labels

ROOT = Path(__file__).resolve().parents[1]


def main():
    labels = {row["id"]: row for row in load_labels(ROOT, "dev")}
    label = labels["real_haier_2024_fact_query_1"]
    source = ROOT / "artifacts/live_B_demos.json"
    records = json.loads(source.read_text(encoding="utf-8"))["runs"]
    scores = [{"task_id": row["run"]["task_id"], "case": row["id"],
               "annotation_id": label["id"], "split": "dev",
               **classify_agent_failure(label, row)}
              for row in records if row["id"] == "haier_2024_rd_fact"]
    output = {"created_at": datetime.now(timezone.utc).isoformat(),
              "evaluation_only": True, "split": "dev",
              "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "records": scores,
              "boundary": "Repeated attempts at one development fact, not independent test accuracy. "
                          "Automatic numeric/source checks do not replace semantic human review."}
    (ROOT / "artifacts/live_dev_error_analysis.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in scores:
        print(row["task_id"], row["category"],
              "retrieval support:", row.get("retrieval_support_complete"),
              "read support:", row.get("read_support_complete"))


if __name__ == "__main__":
    main()
