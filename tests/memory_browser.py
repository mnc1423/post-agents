"""Optional UI smoke test. Run with python -m tests.memory_browser and Playwright Chromium."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from memory_dashboard import compare, graph

HTML = Path(__file__).parents[1] / "memory_dashboard.html"
history = [dict(user=f"City: {i}", assistant=f"Reply {i}") for i in range(1, 9)]
calls = []


def respond(route):
    path = route.request.url.split("/")[-1]
    data = route.request.post_data_json
    if not path:
        return route.fulfill(content_type="text/html", body=HTML.read_text())
    if path == "models":
        return route.fulfill(json=["test"])
    if path == "harbor":
        return route.fulfill(json=history)
    if path == "preview":
        return route.fulfill(json=compare(data))
    if path == "graph":
        result = graph(data)
        result["skipped"] = [dict(source="notes.md", record=2, reason="unsupported quote")]
        return route.fulfill(json=result)
    if path == "answer":
        calls.append(data)
        return route.fulfill(json=dict(answer='{"city":"Seoul"}', seconds=0.1))
    if path == "evaluate":
        if data["action"] == "questions":
            return route.fulfill(json=dict(questions=[
                dict(question=f"Question {i}?", expected="Seoul", quote="City: 1") for i in range(4)
            ], dropped=["unsupported quote"]))
        if data["action"] == "answer":
            return route.fulfill(json=dict(answer="Seoul", seconds=0.1))
        return route.fulfill(json=dict(correct=True, reason="Match"))
    route.abort()


def download_json(page, button):
    with page.expect_download() as download:
        page.click(button)
    return json.loads(download.value.path().read_text())


def run(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.goto("http://localhost:8768/")
    page.get_by_role("link", name="Knowledge graph").click()
    page.get_by_role("button", name="Try example").click()
    expect(page.locator("#graphCounts")).to_have_text("3 nodes · 2 relationships")
    expect(page.locator("#graphSkippedCount")).to_have_text("1 skipped relationship")
    expect(page.locator("#graphSkipped")).to_have_text("notes.md, record 2: unsupported quote")
    expect(page.locator("#graphEdges")).to_contain_text("Atlas → depends on → Invoice Matching")
    page.locator("#graphEdges summary").first.click()
    expect(page.get_by_text("example.json, record 1")).to_be_visible()
    page.get_by_role("searchbox", name="Find an entity").fill("Billing")
    expect(page.locator("#graphCounts")).to_have_text("2 nodes · 1 relationship")
    expect(page.locator("#graphEdges")).to_contain_text("Invoice Matching → owned by → Billing")
    expect(page.locator("#graphEdges")).not_to_contain_text("Atlas")
    page.get_by_role("link", name="Compare", exact=True).click()
    expect(page.locator("#run")).to_be_enabled()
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
    compared = []

    def compare_answers(route):
        compared.append(route.request.post_data_json)
        if len(compared) == 1:
            return route.fulfill(status=400, json=dict(error="Original failed"))
        return route.fulfill(json=dict(answer="Seoul", seconds=0.1))

    page.route("**/evaluate", compare_answers)
    page.click("#run")
    expect(page.locator("#status")).to_contain_text("1 of 2 answers received")
    expect(page.locator("#originalAnswer")).to_have_text("Original failed")
    expect(page.locator("#optimizedAnswer")).to_contain_text("0.1 s")
    assert len(calls) == 7
    assert compared == [dict(action="answer", llm=dict(provider="local", model="test"),
                             prompt=page.locator(f"#{side}Text").text_content())
                        for side in ("original", "optimized")]
    page.unroute("**/evaluate", compare_answers)
    page.click("#evalLink")
    page.click("#newTests")
    expect(page.locator("#batchStatus")).to_have_text(
        "4 of 5 questions kept. 1 dropped: unsupported quote. Review the references before testing.")
    generated = json.loads(page.input_value("#testSet"))
    assert len(generated) == 4 and all(item["turn"] == int(page.input_value("#turn")) for item in generated)
    page.fill("#testSet", json.dumps([dict(question=q, expected="Seoul") for q in ("Where?", "Which city?")]))
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    expect(page.locator("#batchScore")).to_contain_text("2 reuses")
    assert len(calls) == 7
    saved = download_json(page, "#saveContext")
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
    saved = download_json(page, "#saveContext")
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
    questions.insert(1, dict(question="Later", expected="Seoul", turn=9))
    page.fill("#testSet", json.dumps(questions))
    answers = []

    def mixed(route):
        data = route.request.post_data_json
        if data["action"] == "grade":
            return route.fulfill(json=dict(correct=data["answer"] == "Seoul", reason="Test"))
        prompt = data["prompt"]
        original = prompt.startswith("Recent conversation:")
        answers.append((prompt[-1], "original" if original else "optimized"))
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
    first = ["original", "optimized", "original", "optimized", "original"]
    assert answers == [(q, side) for q, lead in zip("ABCDE", first)
                       for side in (lead, "optimized" if lead == "original" else "original")]
    report = download_json(page, "#saveReport")
    assert report["settings"] == dict(temperature=0, order="alternating")
    assert [row.get("first") for row in report["rows"]] == [first[0], None, *first[1:]]
    assert "first" not in report["rows"][1]
    assert float(page.inner_text("#tokenDelta").strip("%")) > 0
    for name in ("Preserved", "Regression", "Improvement", "Baseline failure", "Skipped", "Unscored"):
        page.click(f'#outcomeFilters [data-group="{name}"]')
        expect(page.locator("#batchRows details:visible")).to_have_count(1)
        expect(page.locator("#batchRows details:visible summary")).to_contain_text(name)
    page.click('#outcomeFilters [data-group="All"]')
    expect(page.locator("#batchRows details:visible")).to_have_count(6)
    page.click("#compareLink")
    page.select_option("#mode", "dict")
    page.fill("#editor", "Saved notes.")
    page.click("#evalLink")
    page.fill("#testSet", json.dumps([dict(question=q, expected="Seoul") for q in ("X", "Y", "Z")]))
    pending = []
    actions = []

    def partial(route):
        data = route.request.post_data_json
        actions.append(data["action"])
        if data.get("prompt", "").endswith("Y"):
            pending.append(route)
        else:
            respond(route)

    page.route("**/evaluate", partial)
    with page.expect_request(lambda req: req.url.endswith("/evaluate") and
                             req.post_data_json.get("prompt", "").endswith("Y")):
        page.click("#all")
    page.click("#stop")
    route, = pending
    assert route.request.post_data_json["prompt"] == "Saved notes.\n\nY"
    route.fulfill(json=dict(answer="Seoul", seconds=1))
    expect(page.locator("#batchStatus")).to_have_text("Stopped · 2 of 3 questions processed")
    assert actions == ["answer", "grade", "answer", "grade", "answer"]
    report = download_json(page, "#saveReport")
    row = report["rows"][1]
    assert report["stopped"] and row["first"] == "optimized" and row["outcome"] == "Unscored"
    assert "original" not in row and row["optimized"]["answer"] == "Seoul"
    assert "correct" not in row["optimized"]
    saved = download_json(page, "#saveContext")
    entry, = saved["contexts"]
    assert saved["stopped"] and entry["text"] == "Saved notes."
    assert entry["questions"] == [dict(number=1, question="X"), dict(number=2, question="Y")]
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors


def model_routes(page, state):
    page.route("**/*", respond)
    page.route("**/downloads", lambda route: route.fulfill(json=state))
    page.route("**/models", lambda route: route.fulfill(
        json=[state["active"]] if state["active"] else []))


def reload_during_load(page):
    state = dict(files=["test"], enabled=True, active=None, loading="test", context=None)
    model_routes(page, state)
    page.goto("http://localhost:8768/")
    expect(page.locator("#serverStatus")).to_have_text("Loading test…")
    page.reload()
    expect(page.locator("#cancelModel")).to_be_enabled()
    expect(page.locator("#loadModel")).to_be_disabled()
    expect(page.get_by_label("Context size")).to_be_disabled()
    state.update(active="test", loading=None, context=8192)
    expect(page.locator("#model")).to_have_value("test")
    expect(page.locator("#build")).to_be_enabled()


def cancel_from_starting_tab(page):
    state = dict(files=["old", "test"], enabled=True, active="old", loading=None, context=4096)
    model_routes(page, state)
    pending = []

    def unload(route):
        assert state["loading"] == "test"
        state.update(active=None, loading=None)
        pending.pop().fulfill(status=400, json=dict(error="Model startup was cancelled."))
        route.fulfill(json=dict(ok=True))

    page.route("**/load-model", pending.append)
    page.route("**/unload-model", unload)
    page.goto("http://localhost:8768/")
    expect(page.locator("#model")).to_have_value("old")
    page.select_option("#diskModel", "test")
    with page.expect_request("**/load-model"):
        page.click("#loadModel")
    page.click("#cancelModel")
    expect(page.locator("#serverStatus")).to_have_text("Cancelling…")
    state.update(active=None, loading="test", context=None)
    expect(page.locator("#cancelModel")).to_be_hidden()
    expect(page.locator("#model")).to_have_value("")
    expect(page.locator("#model option")).to_have_text("No model running")
    expect(page.locator("#loadModel")).to_be_enabled()


def preserve_edit_during_background_load(page):
    state = dict(files=["old", "test"], enabled=True, active="old", loading=None, context=4096)
    model_routes(page, state)
    page.goto("http://localhost:8768/")
    expect(page.locator("#run")).to_be_enabled()
    field = page.get_by_label("Context size")
    field.fill("16384")
    state.update(active=None, loading="test", context=None)
    page.click("#refresh")
    expect(page.locator("#serverStatus")).to_have_text("Loading test…")
    page.fill("#editor", "Keep this edited context.")
    version = page.input_value("#variant")
    state.update(active="test", loading=None, context=8192)
    expect(page.locator("#model")).to_have_value("test")
    expect(page.locator("#editor")).to_have_value("Keep this edited context.")
    expect(page.locator("#variant")).to_have_value(version)
    expect(page.locator("#variant option:checked")).to_contain_text("Edit")
    expect(field).to_have_value("16384")
    page.click("#refresh")
    expect(field).to_have_value("8192")


def load_model_context(page):
    state = dict(files=["test"], enabled=True, active="test", loading=None, context=2048)
    model_routes(page, state)

    def load(route):
        state["context"] = route.request.post_data_json["context"]
        route.fulfill(json=dict(ok=True))

    page.route("**/load-model", load)
    sent = []
    page.on("request", lambda request: sent.append(request.post_data_json)
            if request.url.endswith("/load-model") else None)
    page.goto("http://localhost:8768/")
    field = page.get_by_label("Context size")
    status = page.locator("#serverStatus")
    expect(field).to_have_value("2048")
    for value in ("", "511", "512.5", "1048577"):
        field.fill(value)
        page.click("#loadModel")
        expect(status).to_contain_text("Context size must be an integer")
        assert not sent, sent
    field.fill("8192")
    with page.expect_request("**/load-model") as request:
        page.click("#loadModel")
    assert request.value.post_data_json == dict(key="test", context=8192)
    expect(status).to_have_text("Ready · 8,192 token context")
    assert sent == [dict(key="test", context=8192)]


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for check in (run, reload_during_load, cancel_from_starting_tab,
                      preserve_edit_during_background_load, load_model_context):
            page = browser.new_page()
            check(page)
            page.close()
        browser.close()
