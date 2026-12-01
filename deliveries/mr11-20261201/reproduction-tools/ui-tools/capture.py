"""Capture actual results only; never prepares model responses or study scores."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

WORK = Path(__file__).resolve().parents[1]
ROOT = Path("D:/大四上实验课")
OUT = ROOT / "artifacts/memory_research/mr-v11/20261201-factored-check-v1"
sys.path.insert(0, str(WORK.parent / "frontend-refresh-20261117/browser-tools"))
from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8591)
    parser.add_argument("--out", type=Path, default=OUT / "ui-capture")
    args = parser.parse_args()
    destination = args.out.resolve()
    if not (destination.is_relative_to(OUT.resolve()) or destination.is_relative_to(WORK.resolve())):
        raise SystemExit("Capture path outside assigned workspace")
    source = OUT / "formation-reviewed.public.json"
    if not source.exists():
        source = OUT / "formation.public.json"
    if not source.is_file():
        raise SystemExit("No real saved result: capture not run")
    value = json.loads(source.read_text(encoding="utf-8"))
    if not value.get("actual_model_requests") or not value.get("records"):
        raise SystemExit("No actual recorded requests: no fabricated success screenshots")
    destination.mkdir(parents=True, exist_ok=False)
    watched = [p for p in (source, OUT / "seed-context.public.json", OUT / "comparison.public.json") if p.is_file()]
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    before = {str(p): digest(p) for p in watched}
    report = {"kind": "actual_integrated_component_real_result_static_replay", "model_calls": 0,
              "live_result_status": value["status"], "actual_saved_requests": value["actual_model_requests"],
              "viewport_desktop": [1440, 1100], "pages": [], "errors": []}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                headless=True, args=["--no-proxy-server", "--disable-background-networking"])
            context = browser.new_context(viewport={"width": 1440, "height": 1100}, service_workers="block")

            def allowed(url):
                parsed = urlsplit(url)
                return parsed.hostname == "127.0.0.1" and parsed.port == args.port

            context.route("**/*", lambda r: r.continue_() if allowed(r.request.url) else r.abort())
            context.route_web_socket("**/*", lambda r: r.connect_to_server() if allowed(r.url) else r.close())
            page = context.new_page()
            page.on("pageerror", lambda error: report["errors"].append(str(error)))
            def focus(locator):
                locator.evaluate("node => node.scrollIntoView({block: 'start'})")
                page.get_by_test_id("stMain").evaluate("node => { node.scrollTop = Math.max(0, node.scrollTop - 90); }")
            def wait_rendered_tables():
                page.get_by_test_id("stDataFrame").first.locator("canvas").first.wait_for(state="visible")
                page.wait_for_function("""() => [...document.querySelectorAll('[data-testid="stDataFrame"] canvas')]
                    .filter(node => node.getBoundingClientRect().width > 800).length >= 2""")
                page.evaluate("async () => { await document.fonts.ready; await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }")
            page.goto(f"http://127.0.0.1:{args.port}", wait_until="domcontentloaded")
            heading = page.get_by_role("heading", name="知识沉淀机制研究 · 独立逐问核查", exact=True)
            heading.wait_for()
            page.get_by_test_id("stMetricValue").filter(has_text=str(value["actual_model_requests"])).first.wait_for()
            page.get_by_test_id("stStatusWidget").wait_for(state="hidden")
            expect(page.get_by_text(re.compile(r"真实槽：.*-DRAFT；"))).to_be_visible(timeout=60000)
            wait_rendered_tables()
            assert not page.get_by_test_id("stException").count()
            page.screenshot(path=str(destination / "overall.png"))
            for group in ("DRAFT", "BLIND"):
                picker = page.get_by_role("combobox", name="问题回答组", exact=True)
                if picker.input_value() != group:
                    picker.click()
                    picker.fill(group)
                    page.get_by_role("option", name=group, exact=True).click()
                    page.get_by_test_id("stStatusWidget").wait_for(state="hidden")
                expect(page.get_by_text(re.compile(r"真实槽：.*-" + group + "；"))).to_be_visible(timeout=60000)
                rows = [r for r in value["records"] if r["group"] == group]
                # Select a fixed source if present, regardless of outcome; no success filtering.
                index = next((i for i, r in enumerate(rows) if r["source_id"] == "t000061" and r["repeat"] == 1), 0)
                slot = page.get_by_role("combobox", name="本组实际记录", exact=True)
                slot.click()
                slot.fill(f"记录 {index + 1}")
                page.get_by_role("option", name=f"记录 {index + 1}", exact=True).click()
                page.get_by_test_id("stStatusWidget").wait_for(state="hidden")
                expected_slot = rows[index]["slot_id"]
                actual_identity = page.get_by_text(re.compile("真实槽：" + re.escape(expected_slot) + "；"))
                expect(actual_identity).to_be_visible(timeout=60000)
                page.get_by_text("共同问题与逐问回答", exact=True).wait_for()
                wait_rendered_tables()
                assert not page.get_by_test_id("stException").count()
                heading.scroll_into_view_if_needed()
                page.screenshot(path=str(destination / f"{group}-summary.png"))
                focus(page.get_by_text("共同问题与逐问回答", exact=True))
                page.screenshot(path=str(destination / f"{group}-questions.png"))
                evidence = page.get_by_text("逐问证据原文与真实位置", exact=True)
                details = evidence.locator("xpath=ancestor::details")
                if not details.evaluate("node => node.open"):
                    evidence.click()
                visible_quote = next((q for item in rows[index]["qa"] if item["answer"] is not None
                                      for q in item["answer"]["evidence"]), None)
                if visible_quote is not None:
                    focus(page.get_by_text(visible_quote["quote"], exact=True).first)
                else:
                    focus(evidence)
                page.screenshot(path=str(destination / f"{group}-evidence.png"))
                focus(page.get_by_text("未知项修订前后", exact=True))
                page.screenshot(path=str(destination / f"{group}-revision.png"))
                width = page.evaluate("document.documentElement.scrollWidth")
                assert width <= 1440
                report["pages"].append({"group": group, "slot_id": expected_slot,
                    "actual_identity_caption": actual_identity.inner_text(), "document_width": width})
            page.set_viewport_size({"width": 390, "height": 844})
            heading.scroll_into_view_if_needed()
            width = page.evaluate("document.documentElement.scrollWidth")
            assert width <= 390
            page.screenshot(path=str(destination / "mobile.png"))
            report["mobile_document_width"] = width
            browser.close()
        assert before == {str(p): digest(p) for p in watched}
        assert not report["errors"]
        report.update(passed=True, source_unchanged=True, source_hashes=before)
    except Exception as error:
        report.update(passed=False, error=str(error))
        raise
    finally:
        (destination / "acceptance.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
