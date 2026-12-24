"""Optional UI smoke test. Run with python -m tests.memory_browser and Playwright Chromium."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from memory_dashboard import DEMO_FILES, compare, graph, parse

HTML = Path(__file__).parents[1] / "memory_dashboard.html"
history = [dict(user=f"City: {i}", assistant=f"Reply {i}") for i in range(1, 9)]
calls = []


def respond(route):
    path = route.request.url.split("/")[-1]
    data = route.request.post_data_json
    if not path:
        return route.fulfill(content_type="text/html", body=HTML.read_text())
    if path == "models":
        return route.fulfill(json=["test", "second"])
    if path == "limits":
        return route.fulfill(json={"test": 300, "second": 350})
    if path == "production-migration":
        return route.fulfill(json=parse(DEMO_FILES["/production-migration"].read_text(encoding="utf8")))
    if path == "harbor":
        return route.fulfill(json=history)
    if path == "preview":
        return route.fulfill(json=compare(data))
    if path == "graph":
        return route.fulfill(json=graph(data))
    if path == "answer":
        calls.append(data)
        return route.fulfill(json=dict(answer='{"city":"Seoul"}', seconds=0.1))
    if path == "evaluate":
        if data["action"] == "answer":
            return route.fulfill(json=dict(answer="Seoul", seconds=0.1))
        return route.fulfill(json=dict(correct=True, reason="Match"))
    route.abort()


def download_context(page):
    with page.expect_download() as download:
        page.click("#saveContext")
    return json.loads(download.value.path().read_text())


def check_repeats(page):
    """Repeated runs, measured counts, regrading and the empty-memory and context warnings."""
    judged = []
    strict = [False]

    def evaluate(route):
        data = route.request.post_data_json
        if data["action"] == "grade":
            judged.append(data)
            if strict[0] == "fail":
                return route.fulfill(status=400, json={"error": "Judge failed."})
            return route.fulfill(json=dict(correct=not strict[0] and data["answer"] == "Seoul", reason="Test"))
        original = data["prompt"].startswith("Recent conversation:")
        assert data["temperature"] == 0.5
        route.fulfill(json=dict(answer="Seoul" if original or data["seed"] == 1 else "Paris", seconds=1,
                                inputTokens=200 if original else 50))

    page.route("**/evaluate", evaluate)
    page.fill("#testSet", json.dumps([dict(question=q, expected="Seoul") for q in ("A", "B")]))
    page.evaluate("""() => {
      window.progress = []
      const status = document.querySelector('#batchStatus')
      new MutationObserver(records => {
        for(const r of records) for(const node of r.addedNodes)
          if(node.textContent.startsWith('Testing ')) progress.push(node.textContent)
      }).observe(status,{childList:true})
    }""")
    page.fill("#runs", "2")
    expect(page.locator("#runsHint")).to_contain_text("identical")
    page.fill("#temperature", "0.5")
    expect(page.locator("#runsHint")).to_be_empty()
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("4 of 4 question runs")
    expect(page.locator("#runSpread")).to_contain_text("Optimized 0.0 to 100.0% · Change -100.0 to 0.0 pp")
    progress = page.evaluate("window.progress")
    assert any(line.startswith("Testing 4 of 4") for line in progress)
    assert all(" of 4 " in line for line in progress)
    expect(page.locator("#memoryWarning")).to_be_empty()
    expect(page.locator("#tokenMeans")).to_have_text("200 → 50 tokens")
    expect(page.locator("#tokenDelta")).to_have_text("75.0%")
    strict[0] = "fail"
    page.click("#regrade")
    expect(page.locator("#batchStatus")).to_contain_text("Previous grades kept")
    expect(page.locator("#originalRate")).to_have_text("100.0%")
    strict[0] = True
    page.click("#regrade")
    expect(page.locator("#batchStatus")).to_contain_text("Regraded 8 answers")
    expect(page.locator("#originalRate")).to_have_text("0.0%")
    expect(page.locator('#outcomeFilters [data-group="Baseline failure"]')).to_contain_text("4")
    assert len(judged) == 8 + 1 + 8

    strict[0] = False
    page.fill("#testSet", json.dumps([dict(question="Same", expected="Seoul")] * 2))
    attempts = []

    def partial(route):
        data = route.request.post_data_json
        if data["action"] == "answer" and data["prompt"] == "Same":
            attempts.append(data["seed"])
            if len(attempts) in (2, 6, 7):
                return route.fulfill(status=400, json={"error": "Truncated"})
            if len(attempts) == 1:
                return route.fulfill(json=dict(answer="Paris", seconds=1))
        evaluate(route)

    page.route("**/evaluate", partial)
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    expect(page.locator("#runSpread")).to_contain_text("1 shared question")
    expect(page.locator("#runSpread")).to_contain_text("Optimized 0.0 to 100.0%")
    with page.expect_download() as download:
        page.click("#saveReport")
    assert json.loads(download.value.path().read_text())["metrics"]["rangeQuestions"] == 1
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    expect(page.locator("#runSpread")).to_be_hidden()
    page.unroute("**/evaluate", partial)

    page.click("#compareLink")
    page.select_option("#dataset", "production-migration")
    page.select_option("#mode", "dict")
    expect(page.locator("#optimizedMeta")).to_contain_text("No memory kept")
    expect(page.locator("#fit")).to_contain_text("300-token context")
    page.select_option("#mode", "both")
    expect(page.locator("#optimizedMeta")).to_contain_text("Newest turn, shortened")
    page.select_option("#mode", "dict")
    page.click("#evalLink")
    page.fill("#testSet", json.dumps([dict(question="A", expected="Seoul")]))
    page.click("#all")
    expect(page.locator("#memoryWarning")).to_contain_text("2 of 2 optimized prompts contained no memory")
    page.click("#compareLink")
    page.select_option("#mode", "both")
    expect(page.locator("#optimizedMeta")).to_contain_text("Newest turn, shortened")
    page.fill("#editor", "   ")
    expect(page.locator("#optimizedMeta")).to_contain_text("No memory kept")
    page.click("#evalLink")
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    expect(page.locator("#memoryWarning")).to_contain_text("2 of 2 optimized prompts contained no memory")


def run(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.goto("http://localhost:8768/")
    page.get_by_role("link", name="Knowledge graph").click()
    page.get_by_role("button", name="Try example").click()
    expect(page.locator("#graphCounts")).to_have_text("3 nodes · 2 relationships")
    expect(page.locator("#graphEdges")).to_contain_text("Atlas → depends on → Invoice Matching")
    page.locator("#graphEdges summary").first.click()
    expect(page.get_by_text("example.json, record 1")).to_be_visible()
    page.get_by_role("searchbox", name="Find an entity").fill("Billing")
    expect(page.locator("#graphCounts")).to_have_text("2 nodes · 1 relationship")
    expect(page.locator("#graphEdges")).to_contain_text("Invoice Matching → owned by → Billing")
    expect(page.locator("#graphEdges")).not_to_contain_text("Atlas")
    page.get_by_role("link", name="Compare", exact=True).click()
    expect(page.locator("#run")).to_be_enabled()
    page.select_option("#model", "second")
    page.route("**/models", lambda route: route.fulfill(json=["test", "second", "third"]))
    page.click("#refresh")
    expect(page.locator("#model option")).to_have_count(3)
    expect(page.locator("#model")).to_have_value("second")
    page.fill("#question", "Q")
    page.click("#evalLink")
    page.click("#datasetPanel summary")
    page.fill("#testSet", "{")
    expect(page.locator("#batchFit")).to_be_empty()
    page.fill("#testSet", json.dumps([dict(question="Q", expected="A")]))
    expect(page.locator("#batchFit")).to_contain_text("350-token context")
    page.click("#compareLink")
    page.fill("#turn", "1")
    expect(page.locator("#run")).to_be_enabled()
    page.select_option("#model", "test")
    expect(page.locator("#batchFit")).to_contain_text("300-token context")
    page.select_option("#model", "second")
    expect(page.locator("#batchFit")).to_be_empty()
    page.click("#evalLink")
    page.fill("#testSet", json.dumps([dict(question=q, expected="A") for q in ("Q", "x" * 500)]))
    expect(page.locator("#batchFit")).to_contain_text("350-token context")
    expect(page.locator("#fit")).to_be_empty()
    page.click("#compareLink")
    page.fill("#turn", "8")
    page.select_option("#model", "test")
    page.click("#evalLink")
    page.click("#datasetPanel summary")
    page.click("#compareLink")
    page.select_option("#mode", "treeDict")
    expect(page.locator("#originalText")).to_contain_text("City: 8")
    expect(page.locator("#optimizedAnswer")).to_contain_text("Build memory")
    page.fill("#chunkSize", "2")
    page.fill("#tailCount", "1")
    page.uncheck("#withAssistant")
    page.click("#build")
    expect(page.locator("#build")).to_have_text("Rebuild memory")
    expect(page.locator("#optimizedText")).to_be_visible()
    expect(page.locator("#optimizedText")).to_contain_text("Seoul")
    assert len(calls) == 7
    assert all("Reply" not in x["prompt"] and "City: 8" not in x["prompt"] for x in calls)
    assert all(x["max_tokens"] == 512 for x in calls)
    assert "City: 8" in page.input_value("#editor")
    expect(page.locator("#nodes details")).to_have_count(7)
    page.fill("#question", "Where?")
    expect(page.locator("#buildStatus")).to_contain_text("Reused")
    page.click("#evalLink")
    page.click("#datasetPanel summary")
    page.fill("#testSet", json.dumps([dict(question=q, expected="Seoul") for q in ("Where?", "Which city?")]))
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    expect(page.locator("#batchScore")).to_contain_text("2 reuses")
    assert len(calls) == 7
    saved = download_context(page)
    entry, = saved["contexts"]
    assert entry["text"] == page.input_value("#editor").rstrip()
    assert len(entry["questions"]) == 2 and not saved["questionAware"]
    page.click("#compareLink")
    page.select_option("#mode", "extract")
    page.check("#focused")
    page.check("#uncapped")
    page.click("#evalLink")
    page.click("#all")
    expect(page.locator("#batchScore")).to_contain_text("2 calls")
    saved = download_context(page)
    assert saved["questionAware"] and len(saved["contexts"]) == 2
    assert all(len(item["questions"]) == 1 for item in saved["contexts"])
    assert len(calls) == 9 and calls[-1]["max_tokens"] is None
    assert "Which city?" in calls[-1]["prompt"]
    page.click("#compareLink")
    page.select_option("#mode", "tree")
    page.fill("#levels", "1")
    page.click("#build")
    expect(page.locator("#buildStatus")).to_contain_text("4 calls")
    assert len(calls) == 13 and "prose notes" in calls[-1]["prompt"]
    page.select_option("#mode", "extract")
    page.uncheck("#focused")
    page.route("**/answer", lambda route: route.fulfill(status=400, json={"error": "Model truncated its response."}))
    page.click("#build")
    expect(page.locator("#optimizedAnswer")).to_contain_text("truncated")
    expect(page.locator("#run")).to_be_disabled()
    page.select_option("#mode", "none")
    page.click("#evalLink")
    questions = [dict(question=q, expected="Seoul") for q in ("A", "B", "C", "D", "E")]
    questions.append(dict(question="Later", expected="Seoul", turn=9))
    page.fill("#testSet", json.dumps(questions))

    def mixed(route):
        data = route.request.post_data_json
        if data["action"] == "grade":
            return route.fulfill(json=dict(correct=data["answer"] == "Seoul", reason="Test"))
        prompt = data["prompt"]
        original = prompt.startswith("Recent conversation:")
        if not original and prompt == "E":
            return route.fulfill(status=400, json={"error": "Test failure"})
        right = prompt[-1] in ("AB" if original else "AC")
        route.fulfill(json=dict(answer="Seoul" if right else "Paris", seconds=2 if original else 1))

    page.route("**/evaluate", mixed)
    page.click("#all")
    expect(page.locator("#progressLabel")).to_have_text("6 / 6 processed")
    expect(page.locator("#saveContext")).to_be_hidden()
    expect(page.locator("#originalRate")).to_have_text("40.0%")
    expect(page.locator("#optimizedRate")).to_have_text("50.0%")
    expect(page.locator("#optimizedTotals")).to_have_text("2 correct · 2 wrong · 2 unscored")
    expect(page.locator("#accuracyDelta")).to_have_text("0.0 pp")
    expect(page.locator("#timeMeans")).to_have_text("2.00 → 1.00 s")
    expect(page.locator("#pairCount")).to_have_text("4 scored pairs")
    assert float(page.inner_text("#tokenDelta").strip("%")) > 0
    for name in ("Preserved", "Regression", "Improvement", "Baseline failure", "Skipped", "Unscored"):
        page.click(f'#outcomeFilters [data-group="{name}"]')
        expect(page.locator("#batchRows details:visible")).to_have_count(1)
        expect(page.locator("#batchRows details:visible summary")).to_contain_text(name)
    page.click('#outcomeFilters [data-group="All"]')
    expect(page.locator("#batchRows details:visible")).to_have_count(6)
    check_repeats(page)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        run(browser.new_page())
        browser.close()
