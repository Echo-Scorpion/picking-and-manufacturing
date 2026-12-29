"""Exercise real planner controls in a single local Chromium process.

Usage: python -m tools.check_browser [--screenshots work/ui]
Use BROWSER_PATH for an existing Chromium binary or Playwright's managed install.
"""

import argparse
import json
import os
from pathlib import Path
from threading import Thread
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from warehouse_sim.server import create_server
from warehouse_sim.study import replay
from warehouse_sim.trials import template


def width_check(page):
    actual = page.evaluate("document.documentElement.scrollWidth")
    screen = page.viewport_size["width"]
    assert actual <= screen, (actual, screen)


def snapshot(page, target, name):
    width_check(page)
    if target:
        target.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=target / (name + ".png"), full_page=True, animations="disabled")


def check(page, folder):
    def el(name):
        return page.locator("#" + name)

    def text(name, value):
        expect(el(name)).to_contain_text(str(value))

    def sample(name):
        el("sample").select_option(name)
        expect(el("main")).to_have_attribute("aria-busy", "false")
        expect(el("sample")).to_have_value(name)
        expect(el("error")).to_be_hidden()

    def select(name, value):
        el(name).select_option(value)
        expect(el("main")).to_have_attribute("aria-busy", "false")
        expect(el(name)).to_have_value(value)

    def tab(name):
        page.locator('[data-page="' + name + '"]').click()
        expect(el(name)).to_be_visible()

    expect(page.locator("html")).to_have_attribute("data-ready", "true")
    text("metrics", "152")
    text("metrics", "176")
    text("explanation", "70–74")
    text("route", "J3, J4")
    snapshot(page, folder, "comparison")
    el("inspect").click()
    text("detailBody", "Final check")
    text("detailBody", "74 s")
    page.keyboard.press("Escape")
    expect(el("detail")).to_be_hidden()
    el("timeline").locator(".bar-work.active").first.focus()
    page.keyboard.press("ArrowRight")
    text("explanation", "J4")
    page.locator('[data-map="0"]').click()
    text("route", "Trip 4")
    page.locator('[data-step="-1"]').click()
    text("route", "Trip 3")
    el("play").click()
    text("play", "Stop")
    el("play").click()
    text("play", "Replay")
    el("find").fill("J8")
    text("jobCount", "1 / 8")
    el("find").fill("unknown")
    text("jobs", "No jobs match")
    el("find").clear()
    text("jobCount", "8")

    with TemporaryDirectory() as temp, page.expect_download() as pending:
        el("export").click()
        output = Path(temp, "study.json")
        download = pending.value
        download.save_as(output)
        study = json.loads(output.read_text(encoding="utf-8"))
        assert replay(study) == study["result"]
        sample("slow")
        text("metrics", "196")
        select("policy1", "individual")
        text("metrics", "176")
        el("sourceFile").set_input_files(output)
        expect(el("sample")).to_have_value("custom")
        text("metrics", "152")

    el("edit").click()
    el("jsonTab").click()
    original = el("json").input_value()
    el("json").fill('{"scenario":{}, "scenario":{}}')
    el("apply").click()
    text("editError", "Duplicate JSON key")
    text("metrics", "152")
    scenario = json.loads(original)
    del scenario["scenario"]["centers"]
    el("json").fill(json.dumps(scenario))
    el("apply").click()
    expect(el("editor")).to_be_hidden()
    text("comparisonMessage", "Starvation unknown")
    text("metrics", "Unknown")
    sample("eight")
    el("edit").click()
    page.get_by_text("Dispatch & disruption", exact=True).click()
    width = page.get_by_label("Group limit", exact=True)
    expect(width).to_have_value("2")
    width.clear()
    el("apply").click()
    expect(el("editor")).to_be_hidden()
    expect(el("policy1")).to_have_value("2 singles, then full cart")
    text("metrics", "136")
    el("edit").click()
    el("jsonTab").click()
    edited = json.loads(el("json").input_value())
    assert edited["plans"][1]["policy"]["max_orders"] is None
    edited["plans"][1]["policy"] = "protected"
    el("json").fill(json.dumps(edited))
    el("apply").click()
    expect(el("editor")).to_be_hidden()
    expect(el("policy1")).to_have_value("protected")
    text("metrics", "152")
    sample("eight")
    el("edit").click()
    page.get_by_text("Proposal layout", exact=True).click()
    el("duplicate").click()
    page.get_by_label("J1.2", exact=True).fill("8")
    el("apply").click()
    expect(el("editor")).to_be_hidden()
    expect(el("layout1")).to_have_value("Near slot copy")
    text("metrics", "156")
    expect(el("layout0")).to_have_value("Current")
    sample("eight")
    tab("stress")
    el("runStress").click()
    text("stressResult", "154 s labor")
    text("stressResult", "0 late")
    el("runSearch").click()
    text("searchResult", "5 of 108")
    text("searchResult", "1 / 1 / 2 / 2 / 2")
    el("runSweep").click()
    text("sweepResult", "Least labor")
    snapshot(page, folder, "stress")
    el("applyGroups").click()
    expect(el("compare")).to_be_visible()
    text("metrics", "152")
    select("policy1", "pairs")
    text("metrics", "148")
    tab("stress")
    el("runStress").click()
    text("stressResult", "J1")
    page.locator('[data-disruption="1"]').click()
    expect(el("compare")).to_be_visible()
    text("metrics", "150")
    text("jobs", "Late")
    text("plans", "Trip 1 +2 s")
    el("inspect").click()
    text("detailBody", "Travel ended28 s")
    text("detailBody", "Ready for bench30 s")
    page.keyboard.press("Escape")
    remove = page.get_by_role("button", name="Remove delay from Proposal trip 1, plus 2 seconds")
    remove.focus()
    page.keyboard.press("Enter")
    expect(page.locator("[data-reset]")).to_have_count(0)
    text("metrics", "148")
    sample("rush")
    text("jobs", "Rush")
    tab("stress")
    el("runSequence").click()
    text("sequenceResult", "Final completion")
    tab("compare")
    for key in ["crossing", "shared", "storage", "refill", "recovery", "stock"]:
        sample(key)
        if key == "recovery":
            text("metrics", "344")
            text("explanation", "Rechecked at 344 s")
            el("inspect").click()
            text("detailBody", "Repick")
            text("detailBody", "correction")
            snapshot(page, folder, "recovery")
            page.keyboard.press("Escape")
        if key == "crossing":
            text("route", "D → X → A → B → A → X → D")
            expect(page.locator(".route-edge")).to_have_count(6)
            text("metrics", "28")
            text("metrics", "48")
            snapshot(page, folder, "network")
        if key == "stock":
            text("metrics", "330")
            text("material", "Clip")
            el("inspect").click()
            text("detailBody", "15 of 16 eligible at release")
            text("detailBody", "Cleared on hand")
            text("detailBody", "Usable at machine start")
            quantities = el("detailBody").locator(".flow")
            expect(quantities).to_contain_text("Received24")
            expect(quantities).to_contain_text("Cleared on hand18")
            expect(quantities).to_contain_text("Reserved elsewhere3")
            expect(quantities).to_contain_text("Delivered16")
            quantities.scroll_into_view_if_needed()
            snapshot(page, folder, "availability")
            page.keyboard.press("Escape")
    tab("evidence")
    el("tryProof").click()
    text("proofResult", "1 of 1")
    text("proofResult", "Clip · A × 16")
    text("proofResult", "328 s")
    with page.expect_download() as requested:
        page.get_by_text("Download fictional handoff").click()
    original = json.loads(requested.value.path().read_text(encoding="utf-8"))
    original["confirmations"][0]["revision"] = "expired"
    el("proofFile").set_input_files(
        {
            "name": "stale.json",
            "mimeType": "application/json",
            "buffer": json.dumps(original).encode(),
        }
    )
    text("proofResult", "0 of 1")
    text("proofResult", "Order revision mismatch")
    el("tryProof").click()
    text("proofResult", "1 of 1")
    csv = template() + (
        "first,current,1,run,8,22,176,176,176,0,0,128,1,0,6,0,0\n"
        "first,candidate,2,run,8,18,152,152,152,0,0,80,0,0,4,0,0\n"
    )
    el("trialFile").set_input_files(
        {"name": "fictional.csv", "mimeType": "text/csv", "buffer": csv.encode()}
    )
    text("trialResult", "1 matched block")
    text("trialResult", "-24")
    snapshot(page, folder, "reports")
    tab("compare")
    sample("eight")
    el("edit").click()
    page.get_by_text("Proposal layout", exact=True).click()
    page.get_by_label("J1.2", exact=True).fill("10")
    el("apply").click()
    text("editError", "vacant")
    text("metrics", "152")
    page.get_by_label("J1.2", exact=True).fill("6")
    el("apply").click()
    expect(el("editor")).to_be_hidden()
    text("metrics", "152")
    sample("eight")
    for width in [1100, 840, 768, 430, 360, 320, 390]:
        page.set_viewport_size({"width": width, "height": 844})
        width_check(page)
    snapshot(page, folder, "phone")
    el("edit").click()
    expect(el("fields")).to_be_visible()
    page.keyboard.press("Escape")
    tab("stress")
    width_check(page)
    tab("evidence")
    width_check(page)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    expect.set_options(timeout=30000)
    with create_server() as server, sync_playwright() as pw:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        browser = None
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            browser = pw.chromium.launch(
                executable_path=os.getenv("BROWSER_PATH"),
                args=["--disable-gpu", "--renderer-process-limit=1"],
                timeout=90000,
            )
            page = browser.new_page(viewport={"width": 1440, "height": 1024})
            page.set_default_timeout(30000)
            failures = []
            page.on("pageerror", lambda error: failures.append(str(error)))
            page.on(
                "request",
                lambda req: failures.append(req.url) if not req.url.startswith(url) else None,
            )
            page.goto(url, wait_until="domcontentloaded")
            check(page, args.screenshots)
            assert not failures, failures
            print(
                "Browser checks passed. Replayed a study, changed layouts, explained delays, "
                "recovered from bad input and reviewed trial and handoff evidence offline."
            )
        finally:
            if browser:
                browser.close()
            server.shutdown()
            worker.join(5)


if __name__ == "__main__":
    main()
