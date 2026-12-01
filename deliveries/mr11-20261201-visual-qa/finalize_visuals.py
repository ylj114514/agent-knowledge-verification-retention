"""Record completed visual inspection separately from automated browser checks."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

OUT = Path("D:/大四上实验课/artifacts/memory_research/mr-v11/20261201-factored-check-v1")
CAPTURE = OUT / "ui-capture-v2"
CHART = OUT / "charts"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_once(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    acceptance_path = CAPTURE / "acceptance.json"
    acceptance = json.loads(acceptance_path.read_text(encoding="utf-8"))
    assert acceptance["passed"] and acceptance["source_unchanged"]
    assert not acceptance["errors"] and acceptance["mobile_document_width"] == 390
    assert {row["group"] for row in acceptance["pages"]} == {"DRAFT", "BLIND"}
    for path, digest in acceptance["source_hashes"].items():
        assert sha(Path(path)) == digest
    image_paths = sorted(CAPTURE.glob("*.png"))
    assert len(image_paths) == 10
    now = datetime.now(timezone.utc).isoformat()
    write_once(CAPTURE / "visual-review.json", {
        "review_type": "development_assistant_visual_inspection",
        "at": now,
        "reviewed_images": ["overall.png", "BLIND-summary.png", "BLIND-evidence.png", "DRAFT-revision.png", "mobile.png"],
        "passed_for_display": True,
        "checks": ["Overall tables fully rendered", "Selected group matches actual slot caption", "Actual source excerpts and locators visible", "Desktop and mobile have no whole-page horizontal overflow", "Before and after candidates kept separate"],
        "limitations": ["Long table cell content requires local horizontal scrolling or cell expansion; screenshots do not show all text", "Not a semantic correctness audit", "Read-only replay of archived real requests; zero model requests during capture"],
        "automated_acceptance_sha256": sha(acceptance_path),
        "files": [{"name": p.name, "sha256": sha(p)} for p in image_paths],
        "excluded_intermediate_capture": "../ui-capture: overall table skeleton, retained with correction receipt",
    })
    chart_files = [CHART / ("comparison-20261201-v1" + suffix) for suffix in (".png", ".svg", ".json")]
    chart_receipt = json.loads(chart_files[2].read_text(encoding="utf-8"))
    assert sha(Path(chart_receipt["source"])) == chart_receipt["source_sha256"]
    write_once(CHART / "visual-review-20261201-v1.json", {
        "review_type": "development_assistant_visual_inspection",
        "at": now,
        "passed_for_display": True,
        "reviewed_image": chart_files[0].name,
        "checks": ["No clipping or overlaps", "Repair coverage explicitly DRAFT5/6 and BLIND6/6", "Eight common completed pairs shown separately", "Known cost and unknown usage distinguished", "No full-Agent accuracy or causal improvement claim"],
        "files": [{"name": p.name, "sha256": sha(p)} for p in chart_files],
        "source_sha256": chart_receipt["source_sha256"],
        "model_calls": 0,
    })
    print(json.dumps({"ui_acceptance": str(acceptance_path), "ui_visual_review": str(CAPTURE / "visual-review.json"), "chart_visual_review": str(CHART / "visual-review-20261201-v1.json"), "chart_sha256": sha(chart_files[0])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
