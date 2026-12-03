"""Capture actual scope-study summary only when a real public receipt exists."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

WORK = Path(__file__).resolve().parents[1]
ROOT = Path("D:/大四上实验课")
OUT = ROOT / "artifacts/memory_research/mr-v11/20261203-scope-fields-v1"
sys.path[:0] = [str(ROOT / "src"), str(WORK.parent / "frontend-refresh-20261117/browser-tools")]
from enterprise_agent.workflow_scope_ui import PUBLIC, _read_public
from playwright.sync_api import sync_playwright


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8593)
    parser.add_argument("--out", type=Path, default=OUT / "ui-capture")
    args = parser.parse_args()
    destination = args.out.resolve()
    if not (destination.is_relative_to(OUT.resolve()) or destination.is_relative_to(WORK.resolve())):
        raise SystemExit("Capture outside assigned workspace")
    value = _read_public(ROOT)
    if value is None or not any(g["actual_requests"] for g in value["groups"]):
        raise SystemExit("Real request receipts not yet present; no placeholder capture")
    paths = [p for p in [ROOT / PUBLIC, *sorted(OUT.glob("ui-summary-checkpoint-*.public.json"))] if p.is_file()]
    before = {p.name: digest(p) for p in paths}
    destination.mkdir(parents=True, exist_ok=False)
    report = {"kind": "actual_app_component_historical_development_replay", "capture_model_calls": 0,
              "record_count": len(value["records"]), "archived_status": value["status"],
              "source_hashes_before": before, "errors": []}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                headless=True, args=["--no-proxy-server", "--disable-background-networking"])
            context = browser.new_context(viewport={"width": 1440, "height": 1000}, service_workers="block")
            def allowed(url):
                parsed = urlsplit(url)
                return parsed.hostname == "127.0.0.1" and parsed.port == args.port
            context.route("**/*", lambda route: route.continue_() if allowed(route.request.url) else route.abort())
            context.route_web_socket("**/*", lambda route: route.connect_to_server() if allowed(route.url) else route.close())
            page = context.new_page()
            page.on("pageerror", lambda error: report["errors"].append(str(error)))
            page.goto(f"http://127.0.0.1:{args.port}", wait_until="domcontentloaded")
            heading = page.get_by_role("heading", name="知识沉淀机制研究 · 已知与未知分栏对照", exact=True)
            heading.wait_for()
            page.get_by_text("字段存在、草稿保存或运行completed都不证明经验有效。本轮新增发布0、完整Agent任务0；准确率和跨任务采用效果没有由这张工程/执行表证明。", exact=True).wait_for()
            page.get_by_test_id("stDataFrame").first.locator("canvas").first.wait_for(state="visible")
            page.evaluate("async () => { await document.fonts.ready; await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }")
            assert not page.get_by_test_id("stException").count()
            assert not page.get_by_role("button", name="发布", exact=True).count()
            page.screenshot(path=str(destination / "overall.png"))
            detail = page.get_by_text("逐槽实际记录 · 无原文或评分标签", exact=True)
            detail.click()
            page.get_by_test_id("stDataFrame").nth(1).locator("canvas").first.wait_for(state="visible")
            page.get_by_test_id("stDataFrame").nth(1).scroll_into_view_if_needed()
            page.screenshot(path=str(destination / "records.png"))
            report["desktop_width"] = page.evaluate("document.documentElement.scrollWidth")
            assert report["desktop_width"] <= 1440
            page.set_viewport_size({"width": 390, "height": 844})
            heading.scroll_into_view_if_needed()
            report["mobile_width"] = page.evaluate("document.documentElement.scrollWidth")
            assert report["mobile_width"] <= 390
            page.screenshot(path=str(destination / "mobile.png"))
            browser.close()
        assert before == {p.name: digest(p) for p in paths}
        assert not report["errors"]
        report.update(passed=True, source_unchanged=True)
    except Exception as error:
        report.update(passed=False, error=str(error))
        raise
    finally:
        with (destination / "acceptance.json").open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
