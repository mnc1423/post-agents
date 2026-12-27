"""Optional UI smoke test. Run with python -m tests.memory_browser and Playwright Chromium."""
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from conversation_graph import merge_facts
from graph_context import select
from preprocessing.reduced_history.agent import reduce
from memory_dashboard import DEMO_FILES, compare, graph, parse, strategy_request

HTML = Path(__file__).parents[1] / "memory_dashboard.html"
history = [dict(user=f"City: {i}", assistant=f"Reply {i}") for i in range(1, 9)]
calls = []


def respond(route):
    path = route.request.url.split("/")[-1]
    data = route.request.post_data_json
    if not path:
        return route.fulfill(content_type="text/html", body=HTML.read_text())
    if path.startswith("strategy-"):
        return route.fulfill(json=strategy_request("/"+path, data))
    if path == "models":
        return route.fulfill(json=["test", "second"])
    if path == "limits":
        return route.fulfill(json={"test": 300, "second": 350})
    if path == "extended-questions":
        return route.fulfill(json=json.loads(Path(__file__).with_name("extended_demo_questions.json").read_text(encoding="utf8")))
    if path == "production-migration":
        return route.fulfill(json=parse(DEMO_FILES["/production-migration"].read_text(encoding="utf8")))
    if path == "harbor":
        return route.fulfill(json=history)
    if path == "reduce":
        return route.fulfill(json=reduce(data["history"], data["keep"], data.get("limit")))
    if path == "preview":
        return route.fulfill(json=compare(data))
    if path == "graph-context":
        return route.fulfill(json=select(**data))
    if path == "graph":
        result = graph(data)
        result["skipped"] = [dict(source="notes.md", record=2, reason="unsupported quote")]
        return route.fulfill(json=result)
    if path == "answer":
        calls.append(data)
        return route.fulfill(json=dict(answer='{"city":"Seoul"}', seconds=0.1))
    if path == "evaluate":
        if data["action"] == "questions":
            assert "max_tokens" not in data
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


def check_repeats(page):
    """Repeated runs, measured counts, regrading and the empty-memory and context warnings."""
    judged = []
    strict = [False]

    def evaluate(route):
        data = route.request.post_data_json
        if data["action"] == "grade":
            assert "max_tokens" not in data
            judged.append(data)
            if strict[0] == "fail":
                return route.fulfill(status=400, json={"error": "Judge failed."})
            return route.fulfill(json=dict(correct=not strict[0] and data["answer"] == "Seoul", reason="Test"))
        original = data["prompt"].startswith("Recent conversation:")
        assert data["max_tokens"] == 777
        assert data["answer_temperature"] == 0.5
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
    page.fill("#answerLimit", "777")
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
    expect(page.locator("#preset")).to_have_value("summary")
    assert page.input_value("#question").startswith("Summarize the latest migration plan")
    assert len(json.loads(page.input_value("#testSet"))) == 12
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
    expect(page.locator("#graphDemo")).to_be_hidden()
    page.get_by_text("Build a graph from files", exact=True).click()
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
            assert "max_tokens" not in data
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
    assert report["settings"] == dict(temperature=0, max_tokens=1000, order="alternating")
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
    page.click("#compareLink")
    page.select_option("#mode", "none")
    page.click("#evalLink")
    check_repeats(page)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors


def conversation_drawing(page):
    page.route("**/*", respond)
    page.goto("http://localhost:8768/")
    expect(page.locator("#run")).to_be_enabled()

    def build(rows):
        page.evaluate("""rows => setConversationGraph({
            name:'Drawing', config:{turn:5,recent:0,chunk:1,model:'test'}, skipped:new Map(),
            facts:rows.map(([subject,relation,object,superseded_by])=>({
                subject,relation,object,superseded_by,quote:'Evidence for '+relation,turn:1,speaker:'user'
            }))
        })""", rows)

    rows = [["Ada", "works_at", "Blue Lab"], [" blue   LAB ", "in", "Seoul"],
            ["Ada", "founded", "Blue Lab"], ["Ada", "lived_in", "<b>Paris</b>", 4],
            ["Seoul", "alias", "Seoul"]]
    build(rows)  # Fit while the tab is hidden.
    page.click("#graphLink")
    svg = page.locator("#factDrawing")
    nodes = svg.locator("#factNodes g:visible")
    edges = svg.locator("#factEdges g:visible")
    items = page.locator("#conversationFacts li")
    query = page.locator("#conversationQuery")
    toggle = page.locator("#showReplaced")
    lab = svg.get_by_role("button", name="Blue Lab", exact=True)
    clear = page.get_by_role("button", name="Clear selection")

    def positions():
        return nodes.evaluate_all("ns => Object.fromEntries(ns.map(n=>[n.getAttribute('aria-label'),n.getAttribute('transform')]))")

    expect(nodes).to_have_count(4)
    expect(edges).to_have_count(5)
    expect(lab).to_have_count(1)
    expect(svg.locator("b")).to_have_count(0)
    expect(svg.locator("#factNodes text")).to_contain_text(["<b>Paris</b>"])
    paths = edges.locator("path").evaluate_all("ps => ps.map(p=>p.getAttribute('d'))")
    assert len(set(paths)) == 5
    initial = positions()
    svg.get_by_role("button", name="<b>Paris</b>").locator("circle").click()
    toggle.uncheck()
    expect(clear).to_be_hidden()
    expect(nodes).to_have_count(3)
    expect(edges).to_have_count(4)
    expect(items).to_have_count(4)
    query.fill("works at")
    expect(edges).to_have_count(1)
    expect(items).to_have_count(1)
    assert positions() == {key: initial[key] for key in ("Ada", "Blue Lab")}
    query.fill("absent")
    expect(svg).to_be_hidden()
    expect(page.get_by_text("No matching facts.", exact=True)).to_be_visible()
    query.fill("")
    toggle.check()
    assert positions() == initial

    for action in ("repeat", "background", "escape", "button"):
        lab.locator("circle").click()
        expect(lab).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#conversationCounts")).to_contain_text("Selected Blue Lab")
        expect(items).to_have_count(3)
        if action == "repeat":
            lab.locator("circle").click()
        elif action == "background":
            svg.click(position={"x": 5, "y": 5})
        elif action == "escape":
            page.keyboard.press("Escape")
        else:
            clear.click()
        expect(lab).to_have_attribute("aria-pressed", "false")
        expect(items).to_have_count(5)

    lab.press("Enter")
    expect(items).to_have_count(3)
    query.fill("founded")
    expect(items).to_have_count(1)
    expect(lab).to_have_attribute("aria-pressed", "true")
    query.fill("alias")
    expect(clear).to_be_hidden()
    query.fill("")
    lab.press("Space")
    expect(items).to_have_count(3)
    build(rows)
    expect(clear).to_be_hidden()
    assert positions() == initial
    box = svg.get_attribute("viewBox")
    page.click("#zoomIn")
    assert svg.get_attribute("viewBox") != box
    page.click("#fitFacts")
    expect(svg).to_have_attribute("viewBox", box)

    # Relation labels stay clear of names, and separate groups use the full width.
    build([["Venue", "is", "Pier 9"], ["Fair", "located_at", "Pier 9"], ["Pier 9", "replaced_by", "Hall 4"],
           ["Fair", "budget_is", "8,000 euros"], ["Sponsor", "is", "Alder Press"], ["Mina", "on_leave_from", "May"]])
    expect(edges.locator("text:visible")).to_have_count(6)
    assert svg.evaluate("""svg => {
        const boxes=id=>[...svg.querySelectorAll(id+' text')].map(text=>text.getBoundingClientRect())
        const names=boxes('#factNodes')
        return boxes('#factEdges').every(a=>names.every(b=>
            Math.min(a.right,b.right)-Math.max(a.left,b.left)<=2 || Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)<=3))
    }""")
    assert svg.evaluate("svg => svg.getScreenCTM().a") >= .9

    build([[f"Department {i // 5}", "runs", f"Research project number {i}"] for i in range(50)])
    expect(nodes).to_have_count(60)
    expect(edges.locator("text:visible")).to_have_count(0)
    expect(nodes.locator("title")).to_contain_text(["Research project number 49"])
    assert nodes.locator("text").evaluate_all("""labels => {
        const boxes=labels.map(label=>label.getBoundingClientRect())
        return boxes.length===60 && boxes.every((a,i)=>boxes.slice(i+1).every(b=>
            a.right<=b.left || b.right<=a.left || a.bottom<=b.top || b.bottom<=a.top))
    }""")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(svg).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def conversation_graph_memory(page):
    page.route("**/*", respond)
    extracts, merges, pending = [], [], []
    state = {"hold": False, "fail": False}
    merged = "Merged evidence <b>as text</b>"

    def extract(route):
        data = route.request.post_data_json
        extracts.append(data)
        if state["hold"]:
            pending.append(route)
            return
        if state["fail"] and data["first_turn"] == 4:
            return route.fulfill(status=400, json=dict(error="Extraction failed."))
        quote = data["turns"][0]["user"]
        route.fulfill(json=dict(
            facts=[dict(subject="City", relation="is", object=quote.split()[-1], quote=quote,
                        turn=data["first_turn"], speaker="user")],
            skipped=[dict(reason="unsupported quote")] * 2))

    def merge(route):
        merges.append(route.request.post_data_json)
        facts = merges[-1]["facts"]
        facts[0].update(superseded_by=facts[-1]["turn"])
        facts[-1].update(relation="located_at", object="<b>Seoul</b>", quote="The capital is Seoul.")
        route.fulfill(json=dict(facts=facts, text=merged))

    page.route("**/graph-extract", extract)
    page.route("**/graph-merge", merge)
    page.goto("http://localhost:8768/")
    expect(page.locator("#build")).to_be_hidden()
    expect(page.locator("#run")).to_be_enabled()
    page.click("#graphLink")
    expect(page.locator("#conversationEmpty")).to_be_visible()
    page.click("#conversationEmpty a")
    expect(page.locator("#comparePage")).to_be_visible()
    expect(page.locator("#mode")).to_have_value("both")
    page.select_option("#mode", "treeDict")
    page.fill("#chunkSize", "2")
    page.fill("#nodeTokens", "1")
    page.check("#focused")
    page.select_option("#mode", "graph")
    expect(page.locator("#chunkSize")).to_have_value("3")
    for field in ("retention", "limit", "detail", "nodeTokens", "uncapped", "levels",
                  "fanout", "past", "exact", "focused", "generationPrompt"):
        expect(page.locator(f"#{field}")).to_be_hidden()
    page.fill("#tailCount", "1")
    page.uncheck("#withAssistant")
    page.fill("#question", "")
    expect(page.locator("#plan")).to_have_text("3 model calls for reusable memory")
    expect(page.locator("#viewGraph")).to_be_hidden()
    page.click("#build")
    expect(page.locator("#build")).to_have_text("Rebuild memory")
    expected = merged + "\n\nTurn 8\nUser: City: 8"
    expect(page.locator("#editor")).to_have_value(expected)
    assert extracts == [
        dict(first_turn=first, model="test", turns=[dict(user=f"City: {i}", assistant="")
                                                   for i in range(first, min(first + 3, 8))])
        for first in (1, 4, 7)
    ]
    assert len(merges) == 1 and [f["turn"] for f in merges[0]["facts"]] == [1, 4, 7]
    expect(page.locator("#buildStatus")).to_contain_text("3 calls")
    page.locator("#inspection > summary").click()
    expect(page.locator("#nodes details")).to_have_count(4)
    page.get_by_text("Turns 4–6", exact=True).click()
    expect(page.locator("#nodes pre").nth(1)).to_have_text(
        "City · is · 4 — “City: 4” [t4]\nSkipped 2 · unsupported quote")
    page.get_by_text("Merged graph", exact=True).click()
    expect(page.locator("#nodes pre").last).to_have_text(merged)
    expect(page.locator("#nodes b")).to_have_count(0)
    page.get_by_role("link", name="View in Knowledge graph").click()
    title = page.locator("#conversationTitle")
    facts = page.locator("#conversationFacts")
    counts = page.locator("#conversationCounts")
    changed = page.locator("#conversationChanged")
    expect(title).to_contain_text("Harbor Lights · Turns 1–7 · test · 3 turns per chunk")
    expect(title).to_contain_text("kept verbatim and excluded from the graph")
    expect(facts.locator("h3")).to_have_text(["City"])
    expect(facts.locator("li")).to_have_count(3)
    expect(facts).to_contain_text("located at → <b>Seoul</b>")
    expect(facts.locator("b")).to_have_count(0)
    expect(facts).to_contain_text("Replaced in turn 7")
    facts.get_by_text("Turn 1 · user", exact=True).click()
    expect(facts.get_by_text("City: 1", exact=True)).to_be_visible()
    expect(page.locator("#conversationSkipped ul")).to_be_hidden()
    page.click("#conversationSkipped summary")
    expect(page.locator("#conversationSkipped ul")).to_have_text("unsupported quote · 6")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1280, "height": 720})
    toggle = page.get_by_role("checkbox", name="Show replaced facts")
    expect(toggle).to_be_checked()
    toggle.uncheck()
    expect(counts).to_have_text("2 of 3 facts · 1 subject")
    expect(facts).not_to_contain_text("Replaced")
    toggle.check()
    for query in ("CAPITAL", "Located At", "seOUL"):
        page.fill("#conversationQuery", query)
        expect(counts).to_have_text("1 of 3 facts · 1 subject")
    page.fill("#conversationQuery", "city")
    expect(counts).to_have_text("3 of 3 facts · 1 subject")
    page.fill("#conversationQuery", "")
    page.click("#compareLink")
    page.fill("#question", "Where?")
    expect(page.locator("#buildStatus")).to_contain_text("Reused")
    page.click("#viewGraph")
    expect(changed).to_be_hidden()
    expect(counts).to_have_text("3 of 3 facts · 1 subject")
    page.click("#compareLink")
    page.click("#run")
    expect(page.locator("#status")).to_contain_text("2 of 2 answers received")
    expect(page.locator("#optimizedText")).to_have_text(expected + "\n\nWhere?")

    page.click("#evalLink")
    expect(page.locator("#contextName")).to_contain_text("Knowledge graph · 3 turns per chunk")
    expect(page.locator("#contextName")).not_to_contain_text("question-aware")
    page.click("#datasetPanel summary")
    page.fill("#testSet", json.dumps([dict(question=q, expected="Seoul") for q in ("A", "B")]))
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    report = download_json(page, "#saveReport")
    assert report["memory"] == dict(mode="graph", model="test", turn=8, recent=1, assistant=False, chunk=3)
    assert report["construction"] == dict(calls=0, seconds=0, input=0, output=0, reuses=2)
    saved = download_json(page, "#saveContext")
    assert not saved["questionAware"] and saved["contexts"][0]["text"] == expected
    assert len(saved["contexts"][0]["questions"]) == 2
    assert len(extracts) == 3 and len(merges) == 1

    page.click("#compareLink")
    page.fill("#chunkSize", "4")
    page.select_option("#mode", "treeDict")
    expect(page.locator("#chunkSize")).to_have_value("2")
    expect(page.locator("#nodeTokens")).to_have_value("1")
    expect(page.locator("#focused")).to_be_checked()
    expect(page.locator("#focused")).to_be_visible()
    expect(page.locator("#generationPrompt")).to_be_visible()
    expect(page.locator("#viewGraph")).to_be_hidden()
    page.click("#graphLink")
    expect(changed).to_be_visible()
    expect(changed).to_have_text("Compare settings have changed since this graph was built.")
    expect(title).to_contain_text("3 turns per chunk")
    expect(facts).to_contain_text("Replaced in turn 7")
    page.click("#compareLink")
    page.select_option("#mode", "graph")
    expect(page.locator("#chunkSize")).to_have_value("4")
    page.fill("#chunkSize", "3")
    state["hold"] = True
    with page.expect_request("**/graph-extract"):
        page.click("#build")
    expect(page.locator("#buildStatus")).to_contain_text("Turns 1–3")
    page.click("#cancelBuild")
    pending.pop().fulfill(json=dict(facts=[], skipped=[]))
    expect(page.locator("#buildStatus")).to_contain_text("Memory generation stopped.")
    assert len(extracts) == 4 and len(merges) == 1
    page.click("#viewGraph")
    expect(facts).to_contain_text("Replaced in turn 7")
    page.click("#compareLink")

    state.update(hold=False, fail=True)
    page.click("#build")
    expect(page.locator("#buildStatus")).to_contain_text("Turns 4–6: Extraction failed.")
    assert len(extracts) == 6 and len(merges) == 1
    expect(page.locator("#editor")).to_have_value(expected)

    page.click("#viewGraph")
    expect(facts).to_contain_text("Replaced in turn 7")
    page.click("#compareLink")
    state["fail"] = False
    page.fill("#chunkSize", "4")
    page.click("#evalLink")
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    report = download_json(page, "#saveReport")
    construction = report["construction"]
    assert construction["calls"] == 2 and construction["reuses"] == 1
    assert construction["input"] > 0 and construction["output"] > 0
    assert [x["first_turn"] for x in extracts[-2:]] == [1, 5]
    assert len(extracts) == 8 and len(merges) == 2
    page.click("#graphLink")
    expect(title).to_contain_text("4 turns per chunk")
    expect(facts).to_contain_text("Replaced in turn 5")
    page.click("#compareLink")
    page.fill("#chunkSize", "3")
    page.click("#viewGraph")
    expect(facts).to_contain_text("Replaced in turn 7")
    page.click("#compareLink")
    page.fill("#chunkSize", "5")
    page.click("#evalLink")
    for mode in ("both", "window", "dict", "reduce"):
        page.uncheck(f'#strategies input[value="{mode}"]')
    page.check('#strategies input[value="graph"]')
    page.click("#runComparison")
    expect(page.locator("#comparisonStatus")).to_have_text("Finished")
    assert len(merges) == 3
    page.click("#graphLink")
    expect(title).to_contain_text("3 turns per chunk")
    expect(facts).to_contain_text("Replaced in turn 7")
    page.click("#compareLink")
    page.fill("#question", "Which city?")
    page.select_option("#graphLevel", "medium")
    expect(page.locator("#tailCount")).to_be_hidden()
    page.click("#build")
    expect(page.locator("#editor")).to_have_value(re.compile("City: 7"))
    assert [len(item["turns"]) for item in extracts[-2:]] == [5, 3]
    built = len(extracts)
    page.select_option("#graphLevel", "high")
    expect(page.locator("#editor")).to_have_value(re.compile("City located at"))
    page.fill("#question", "Which planet?")
    expect(page.locator("#editor")).to_have_value(re.compile("^Recent conversation:"))
    page.select_option("#graphLevel", "custom")
    page.fill("#graphRecent", "0")
    page.fill("#question", "Which city?")
    expect(page.locator("#editor")).to_have_value(re.compile("Seoul"))
    assert len(extracts) == built
    page.fill("#editor", "My own notes")
    page.fill("#question", "Which planet?")
    expect(page.locator("#optimizedText")).to_have_text("My own notes\n\nWhich planet?")
    page.select_option("#variant", index=0)
    page.click("#evalLink")
    with page.expect_request("**/graph-context"):
        page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    report = download_json(page, "#saveReport")
    assert report["memory"]["level"] == "custom" and report["memory"]["questionAware"]
    page.uncheck('#strategies input[value="graph"]')
    for level in ("auto", "low", "medium", "high"):
        page.check(f'#strategies input[value="graph-{level}"]')
    page.click("#runComparison")
    expect(page.locator("#comparisonStatus")).to_have_text("Finished")
    assert len(extracts) == built
    page.click("#compareLink")
    page.select_option("#dataset", "production-migration")
    expect(page.locator("#source")).to_contain_text("Production migration")
    page.click("#graphLink")
    expect(page.locator("#conversationEmpty")).to_be_visible()
    expect(facts).to_be_empty()


def compare_strategies(page):
    errors, answers, builds = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.goto("http://localhost:8768/")
    expect(page.locator("#run")).to_be_enabled()
    expect(page.locator("#cost")).to_contain_text("14 setups · up to 84 model calls")
    expect(page.locator("#level")).to_be_hidden()
    requests = []

    def record(route):
        requests.append(route.request.post_data_json)
        respond(route)

    page.route("**/reduce", record)
    page.select_option("#mode", "reduce")
    for control in ("budget", "recent", "limit"):
        expect(page.locator("#"+control)).to_be_disabled()
    expect(page.locator("#keep")).to_be_hidden()
    expect(page.locator("#level")).to_have_value("low")
    for level, keep in (("low", 80), ("medium", 60), ("high", 40), ("auto", "auto")):
        if level != "low":
            page.select_option("#level", level)
        expect(page.locator("#optimizedMeta")).to_contain_text("Auto kept" if level == "auto" else "% kept")
        assert requests[-1]["keep"] == keep
    assert requests[-1]["limit"] == 150
    page.fill("#question", "Another question?")
    expect(page.locator("#optimizedText")).to_contain_text("Another question?")
    assert len(requests) == 4
    page.select_option("#model", "second")
    expect(page.locator("#optimizedMeta")).to_contain_text("Auto kept")
    assert requests[-1]["limit"] == 175
    page.select_option("#model", "test")
    expect(page.locator("#optimizedMeta")).to_contain_text("Auto kept")
    assert requests[-1]["limit"] == 150
    assert len(requests) == 6
    page.select_option("#level", "custom")
    expect(page.locator("#keep")).to_be_visible()
    page.fill("#keep", "100")
    expect(page.locator("#optimizedMeta")).to_contain_text("100.0% kept")
    assert page.text_content("#originalText") == page.text_content("#optimizedText") != ""
    page.select_option("#mode", "both")
    page.select_option("#retention", "all")
    page.select_option("#mode", "tree")
    page.fill("#chunkSize", "4")
    page.check("#focused")
    page.select_option("#mode", "both")
    expect(page.locator("#editor")).to_be_enabled()
    page.fill("#editor", "Preserve this edit.")
    page.click("#evalLink")
    page.click("#datasetPanel summary")
    items = [dict(question="A", expected="Seoul", type="early"),
             dict(question="Later", expected="Seoul", turn=9), dict(question="B", expected="Seoul")]
    page.fill("#testSet", json.dumps(items[:1]*501))
    expect(page.locator("#cost")).to_contain_text("1–500")
    page.fill("#testSet", json.dumps(items[:1]*500))
    expect(page.locator("#cost")).to_contain_text("12000 model calls")
    page.fill("#testSet", json.dumps(items))
    page.fill("#answerLimit", "654")
    page.fill("#temperature", "0.4")
    page.select_option("#judge", "second")
    page.click("#all")
    expect(page.locator("#batchStatus")).to_contain_text("Finished")
    report = download_json(page, "#saveReport")
    assert report["rows"][0]["test"]["type"] == "early"
    for side in ("original", "optimized"):
        assert report["metrics"]["byType"]["early"][side]["accuracy"] == 100
    expect(page.locator("#typeAccuracy")).to_contain_text("early")
    assert download_json(page, "#saveContext")["contexts"][0]["questions"][0]["type"] == "early"

    def snapshot():
        return page.evaluate("""() => [
          ...Array.from(document.querySelectorAll('#comparePage input,#comparePage select,#comparePage textarea'),
                        el=>[el.value,el.checked,el.disabled]),
          ...['originalText','optimizedText','nodes','buildStatus','status','reportView'].map(id=>document.getElementById(id).textContent)
        ]""")

    before = snapshot()
    expect(page.locator("#strategies input")).to_have_count(13)
    expect(page.locator("#strategies :checked")).to_have_count(4)
    expect(page.locator("#cost")).to_contain_text("12 setups · up to 48 model calls")
    for invalid in ("", "0", "1.5", "-1", "1, 01", "1,2,3,4,5,6,7"):
        page.fill("#budgets", invalid)
        expect(page.locator("#runComparison")).to_be_disabled()
    page.fill("#budgets", "512, 1024")
    for invalid in ("", "0", "100", "auto, Auto", "1.5", "5,05", "1,2,3,4,5,6,7"):
        page.fill("#keepRates", invalid)
        expect(page.locator("#runComparison")).to_be_disabled()
    page.uncheck('#strategies input[value="reduce"]')
    expect(page.locator("#runComparison")).to_be_enabled()
    page.fill("#keepRates", "AUTO, 40")
    page.check('#strategies input[value="reduce"]')
    rates = []

    def reduced(route):
        rates.append(route.request.post_data_json["keep"])
        record(route)

    page.route("**/reduce", reduced)
    for mode in ("tree", "graph", "none"):
        page.check(f'#strategies input[value="{mode}"]')
    # Full + two hybrid + two window + two reduced + one unbounded dictionary + tree + graph + none.
    # Two question-aware trees of three calls each and three graph chunks.
    expect(page.locator("#cost")).to_contain_text("11 setups · up to 53 model calls")

    def build(route):
        builds.append(route.request.post_data_json)
        route.fulfill(json=dict(answer="Built", seconds=1))

    def evaluate(route):
        data = route.request.post_data_json
        if data["action"] == "grade":
            assert "max_tokens" not in data
            assert data["llm"]["model"] == "second"
            return route.fulfill(json=dict(correct=data["answer"] == "Seoul", reason="Test"))
        assert data["max_tokens"] == 654
        assert data["llm"]["model"] == "test" and data["answer_temperature"] == 0.4
        prompt = data["prompt"]
        answers.append(prompt)
        if prompt == "B":
            return route.fulfill(status=400, json=dict(error="Missing answer"))
        route.fulfill(json=dict(answer="Seoul" if prompt.endswith("A") else "Paris", seconds=1,
                                inputTokens=50 if prompt.endswith("A") else 150))

    page.route("**/evaluate", evaluate)
    page.route("**/answer", build)
    page.route("**/graph-extract", lambda r: r.fulfill(status=400, json=dict(error="Graph failed")))
    page.click("#runComparison")
    expect(page.locator("#comparisonStatus")).to_have_text("Finished")
    assert rates == ["auto", 40]
    assert requests[-2]["limit"] == 150 and "limit" not in requests[-1]
    expect(page.locator("#setupRows")).to_contain_text("Auto (100%)")
    expect(page.locator("#keepVerdict")).to_contain_text("Auto kept 100%: 0.0 points vs full.")
    expect(page.locator("#setupRows")).to_contain_text("0.0 pts (-65.3 to 65.3) · 0 lost, 0 gained")
    expect(page.locator("#keepVerdict")).to_contain_text("40% observed")
    page.fill("#margin", "8")
    expect(page.locator("#keepVerdict")).to_contain_text("within 8 points")
    assert len(builds) == 6
    assert len(answers) == 20 and not any(prompt.endswith("Later") for prompt in answers)
    assert [p[-1] for p in answers if p.count("City:") == p.count("Reply ") == 8 and p.startswith("Recent conversation:")] == ["A", "B"]*2
    assert answers[-2:] == ["A", "B"]
    assert snapshot() == before and download_json(page, "#saveReport") == report
    data = download_json(page, "#exportComparison")
    assert data["margin"] == 8 and data["verdict"] == page.inner_text("#keepVerdict")
    assert [s["keep"] for s in data["setups"] if s["mode"] == "reduce"] == rates
    auto, fixed = [s for s in data["setups"] if s["mode"] == "reduce"]
    assert auto["reason"] == "short" and auto["keptPercent"] == 100
    assert 0 < fixed["keptPercent"] <= 40
    assert data["maxCalls"] == 53 and data["items"] == items
    assert data["sharedQuestions"] == [1] and data["leftOut"] == 2 and data["tokenSource"] == "measured"
    assert data["setups"][-2]["status"] == "Failed" and data["setups"][-2]["buildCalls"] == 1
    assert data["setups"][-3]["buildCalls"] == 6
    expect(page.locator("#setupRows")).to_contain_text("Graph failed")
    for setup in data["setups"]:
        if setup["mode"] != "graph":
            metrics = setup["metrics"]
            if setup["mode"] != "full":
                assert metrics["lost"] == metrics["gained"] == metrics["difference"] == 0
                assert len(metrics["interval"]) == 2
            assert metrics["correct"] == metrics["total"] == metrics["meanSeconds"] == 1
            assert metrics["accuracy"] == 100 and metrics["meanTokens"] == 50
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("#plot svg[role=img] [tabindex]")).to_have_count(10)
    page.wait_for_function("document.querySelector('#plot svg').viewBox.baseVal.width < 390")
    assert page.evaluate("""() => {
      const boxes = [...document.querySelectorAll('#plot .pointLabel')].map(t=>t.getBBox())
      const width = document.querySelector('#plot svg').viewBox.baseVal.width
      return boxes.length === 10 && boxes.every((b,i)=>b.x>=0 && b.x+b.width<=width &&
        boxes.slice(i+1).every(c=>b.y+b.height<=c.y || c.y+c.height<=b.y || b.x+b.width<=c.x || c.x+c.width<=b.x))
    }""")
    page.locator("#plot [tabindex]").first.focus()
    expect(page.locator("#plotTip")).to_contain_text("#1 Full transcript · 1/1")
    expect(page.locator("#plot .pointLabel").first).to_have_text("#1")
    expect(page.locator("#setupRows tr").first).to_contain_text("1Full transcript")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("document.querySelector('#comparisonTable').scrollWidth > innerWidth")

    pending = []

    def interrupt(route):
        if route.request.post_data_json.get("prompt") == "B":
            pending.append(route)
        else:
            respond(route)

    page.route("**/evaluate", interrupt)
    for mode in ("both", "window", "dict", "reduce", "tree", "graph"):
        page.uncheck(f'#strategies input[value="{mode}"]')
    with page.expect_request(lambda req: req.url.endswith("/evaluate") and
                             req.post_data_json.get("prompt") == "B"):
        page.click("#runComparison")
    page.click("#stopComparison")
    pending.pop().fulfill(json=dict(answer="Seoul", seconds=1))
    expect(page.locator("#comparisonStatus")).to_have_text("Stopped")
    data = download_json(page, "#exportComparison")
    assert data["stopped"] and data["sharedQuestions"] == [1, 3] and data["tokenSource"] == "estimated"
    assert [s["status"] for s in data["setups"]] == ["Finished", "Incomplete"]
    expect(page.locator("#plot [tabindex]")).to_have_count(1)
    assert not errors, errors


def compare_graph_levels(page):
    """Four graph levels share one graph build, and each selects evidence per question."""
    errors, extracted, selected = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.goto("http://localhost:8768/")
    expect(page.locator("#run")).to_be_enabled()

    def extract(route):
        turn = route.request.post_data_json["first_turn"]
        extracted.append(turn)
        route.fulfill(json=dict(skipped=[], facts=[dict(
            subject="City", relation="is", object="Seoul", quote="City: Seoul", turn=turn, speaker="user")]))

    def select(route):
        data = route.request.post_data_json
        selected.append((data["level"], data["question"]))
        route.fulfill(json=dict(context="Facts for " + data["level"]))

    page.route("**/graph-extract", extract)
    page.route("**/graph-context", select)
    page.route("**/graph-merge", lambda route: route.fulfill(json=merge_facts(route.request.post_data_json["facts"])))
    page.click("#evalLink")
    page.click("#datasetPanel summary")
    page.fill("#testSet", json.dumps([dict(question=q, expected="Seoul") for q in ("A", "B")]))
    for mode in ("both", "window", "dict", "reduce"):
        page.uncheck(f'#strategies input[value="{mode}"]')
    levels = ("auto", "low", "medium", "high")
    for level in levels:
        page.check(f'#strategies input[value="graph-{level}"]')
    # Five setups, two questions, an answer and a grade each, plus three graph chunks once.
    expect(page.locator("#cost")).to_contain_text("5 setups · up to 23 model calls")
    page.click("#runComparison")
    expect(page.locator("#comparisonStatus")).to_have_text("Finished")
    assert len(extracted) == len(set(extracted)) == 3, extracted
    assert sorted(selected) == sorted((level, q) for level in levels for q in ("A", "B")), selected
    setups = download_json(page, "#exportComparison")["setups"]
    assert [s.get("level") for s in setups] == [None, *levels]
    assert [s["buildCalls"] for s in setups] == [0, 3, 0, 0, 0]
    expect(page.locator("#setupRows")).to_contain_text("Knowledge graph · Medium")
    assert not errors, errors


def sweet_spot(page):
    page.set_viewport_size(dict(width=390, height=844))
    model_routes(page, dict(files=["one.gguf", "two.gguf"], enabled=True, active=None, loading=None))
    state = dict(state="idle", sources=dict(benchmark=100, demos=24))
    rows = {str(rate): dict(accuracy=score, saved=100-rate, difference=score-90, interval=[-3, 2],
                           lost=90-score, gained=0, source="server") for rate, score in [(100, 90), (80, 89), (60, 86)]}
    coarse = dict(rows=rows, safe=80, range=[60, 100], minutes=1.3, missing=10, cautions=[], exclusions={})
    requests = []

    def route_search(route):
        path = route.request.url.split("/")[-1]
        if path == "sweetspot-start":
            requests.append(path)
            state.update(route.request.post_data_json)
            state.update(state="coarse", elapsed=2, progress=dict(stage="coarse", action="answer", rate=80, done=2, total=20))
        elif path == "sweetspot-continue":
            requests.append(path)
            state.update(state="done", detailed=dict(coarse, starts_losing=60, best=80, needs_check=False,
                         held_out={"100": rows["100"], "80": dict(rows["80"], within_margin=True)}))
        route.fulfill(json=state)

    page.route("**/sweetspot*", route_search)
    page.goto("http://localhost:8768/#evaluate")
    expect(page.locator("#spotGrader")).to_have_value("two.gguf")
    expect(page.locator("#spotSource option").first).to_have_text("Memory benchmark · 100")
    page.click("#spotStart")
    expect(page.locator("#spotStatus")).to_contain_text("2/20")
    page.reload()
    expect(page.locator("#spotStop")).to_be_visible()
    state.update(state="ready", coarse=coarse)
    expect(page.locator("#spotContinue")).to_contain_text("2 minutes")
    page.reload()
    expect(page.locator("#spotFinish")).to_be_visible()
    assert requests == ["sweetspot-start"]
    page.click("#spotContinue")
    expect(page.locator("#spotNotes")).to_contain_text("within the allowed drop")
    expect(page.locator("#spotTiles")).to_contain_text("Passed the final check")
    state["detailed"]["held_out"]["80"]["within_margin"] = False
    page.reload()
    expect(page.locator("#spotTiles")).to_contain_text("Did not pass the final check")
    expect(page.locator("#spotPlot line[stroke-dasharray]")).to_have_count(1)
    page.locator("#spotPlot circle").first.focus()
    expect(page.locator("#spotTip")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=390")
    assert download_json(page, "#spotExport")["detailed"]["best"] == 80
    page.click("#spotUse")
    for key, value in (("mode", "reduce"), ("level", "custom"), ("keep", "80")):
        expect(page.locator("#"+key)).to_have_value(value)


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
    expect(page.get_by_label("Context size", exact=True)).to_be_disabled()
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
    field = page.get_by_label("Context size", exact=True)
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
    field = page.get_by_label("Context size", exact=True)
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


def strategy_builder(page):
    page.route("**/*", respond)
    page.set_viewport_size(dict(width=390, height=844))
    page.goto("http://localhost:8768/")
    expect(page.locator("#turn")).to_have_value("8")
    page.click("#strategyLink")
    page.select_option("#planner", "api")
    page.fill("#planKey", "test-private-key")
    expect(page.locator("#planNotice")).to_contain_text("OpenAI")
    page.select_option("#planner", "")
    page.click("#suggestPlan")
    expect(page.locator("#planRows tr")).to_have_count(2)
    page.select_option("#planRows select >> nth=0", "reduced")
    page.click("#planSplit")
    expect(page.locator("#planRows tr")).to_have_count(3)
    page.click("#planMerge")
    expect(page.locator("#planRows tr")).to_have_count(2)
    page.click("#buildPlan")
    expect(page.locator("#planContext")).to_contain_text("City: 8")
    page.fill("#planQuery", "City")
    page.click("#planSearch")
    expect(page.locator("#planHits")).to_contain_text("Part 1")
    data = download_json(page, "#exportPlan")
    assert "test-private-key" not in json.dumps(data)
    assert len(data["layers"]["archive"]) == 16
    page.select_option("#planRows select >> nth=0", "archive")
    expect(page.locator("#planStale")).to_contain_text("out of date")
    expect(page.locator("#planBuilt")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option("#planSource", "doc")
    expect(page.locator("#planResult")).to_be_hidden()
    page.fill("#planText", "First paragraph.\n\nAnother paragraph.")
    page.click("#suggestPlan")
    page.click("#buildPlan")
    expect(page.locator("#planContext")).to_contain_text("Another paragraph.")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for check in (sweet_spot, strategy_builder, run, compare_strategies, compare_graph_levels, conversation_graph_memory, conversation_drawing,
                      reload_during_load, cancel_from_starting_tab,
                      preserve_edit_during_background_load, load_model_context):
            page = browser.new_page()
            check(page)
            page.close()
        browser.close()
