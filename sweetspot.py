"""Search for a history retention rate using paired question scores."""
import argparse
import hashlib
import inspect
import json
import math
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter, sleep

import evaluation
import llm
import local_models
from preprocessing.reduced_history import agent
from preprocessing.sliding_window.agent import render


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def load(folder):
    from memory_dashboard import DEMO_FILES, parse
    texts = {}
    histories = {}
    questions = {}
    if folder:
        rows = [json.loads(line) for line in (folder / "answers.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    else:
        demos = json.loads(Path(__file__).with_name("tests").joinpath("extended_demo_questions.json").read_text(encoding="utf-8"))
        rows = [dict(id=f"{cid}-{i}", conversation_id=cid, question=q["question"], answer=q["expected"])
                for cid in ("harbor-extended", "production-migration") for i, q in enumerate(demos[cid])]
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Row {i}: expected an object")
        for field in ("id", "conversation_id", "question", "answer"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"Row {i}: missing or invalid {field}")
        key, cid = row["id"], row["conversation_id"]
        if key in questions:
            raise ValueError(f"Duplicate question id: {key}")
        if cid in (".", "..") or any(c in cid for c in "/\\:\0"):
            raise ValueError(f"Invalid conversation_id at row {i}")
        if cid not in texts:
            path = folder / (cid + ".txt") if folder else DEMO_FILES["/" + cid]
            texts[cid] = path.read_text(encoding="utf-8")
            histories[cid] = parse(texts[cid])
        if not folder:
            row["as_of_turn"] = len(histories[cid])
        turn = row.get("as_of_turn")
        if type(turn) is not int or not 1 <= turn <= len(histories[cid]):
            raise ValueError(f"Missing or invalid as_of_turn for {key}")
        questions[key] = row
    if not questions:
        raise ValueError("No questions found")
    return questions, histories, texts


def split(questions):
    groups = defaultdict(list)
    for key, q in questions.items():
        groups[q["conversation_id"]].append(key)
    queues = [sorted(groups[c], key=digest) for c in sorted(groups, key=digest)]
    held, train = [], []
    # Round cumulative quotas so even many tiny conversations give about 30%.
    for queue in queues:
        count = round(.3 * (len(held) + len(train) + len(queue))) - len(held)
        held.extend(queue[:count])
        train.extend(queue[count:])
        del queue[:count]
    sample = [queue[i] for i in range(max(map(len, queues))) for queue in queues if i < len(queue)]
    return sample, held


def match(name):
    keys = sorted(local_models.downloads())
    hits = [name] if name in keys else [key for key in keys if name.casefold() in key.casefold()]
    if len(hits) != 1:
        raise ValueError("Select exactly one local model. Candidates: " + ", ".join(hits or keys or ["none"]))
    return hits[0]


def models(args):
    def options(provider, name):
        if provider == "local" and args.running:
            name = llm.models(dict(provider="local"))[0]
        elif provider == "local":
            name = match(name)
        if not name:
            raise ValueError("Specify a model for " + provider)
        return dict(provider=provider, model=name)
    answer = options(args.provider, args.model)
    provider = args.grader_provider or args.provider
    grader = options(provider, args.grader or (answer["model"] if provider == args.provider else ""))
    return answer, grader


def paired(gained, lost, n):
    total = n + 2
    delta = gained - lost
    width = 1.96 * math.sqrt(gained + lost + 1 - delta**2 / total) / total
    return dict(gained=gained, lost=lost, difference=100 * delta / n,
                interval=[max(-100, 100*(delta/total-width)), min(100, 100*(delta/total+width))])


def choices(rows, margin, worth):
    rates = sorted(rows, reverse=True)
    loss = next((r for r in rates if rows[r]["difference"] < -margin), None)
    clear = next((r for r in rates if rows[r]["interval"][1] < 0), None)
    safe = min(r for r in rates if loss is None or r > loss)
    def score(r):
        return rows[r]["saved"] - worth * max(0, -rows[r]["difference"]), r
    return dict(starts_losing=loss, clear_loss=clear, safe=safe, best=max(rates, key=score))


def bounds(rows, safe, report=print):
    losses = [r for r, row in rows.items() if r < safe and
              (row["interval"][1] < 0 or row["difference"] <= -10)]
    if not losses:
        report("No clear loss was found.")
    return max(losses, default=min(rows)), min(100, safe + 20)


def save(path, data):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        try:
            json.dump(data, file, ensure_ascii=False)
        except BaseException:
            Path(file.name).unlink(missing_ok=True)
            raise
    Path(file.name).replace(path)


class Stopped(Exception):
    pass


class Search:
    def __init__(self, args, server, *, questions=None, histories=None, texts=None, options=None,
                 progress=None, stopped=None, directory=None):
        self.args, self.server = args, server
        self.progress, self.stopped = progress, stopped
        if questions is None:
            questions, histories, texts = load(args.data)
        self.questions, self.histories = questions, histories
        self.options = options or models(args)
        self.warnings = []
        if self.options[0] == self.options[1]:
            self.warnings.append("Warning: a model grading itself is less reliable.")
        fingerprint = digest([questions, texts if texts is not None else histories, inspect.getsource(agent), self.options,
                              args.context, args.running, 1, 1000, inspect.getsource(render),
                              inspect.getsource(evaluation)])
        if directory:
            directory.mkdir(parents=True, exist_ok=True)
            args.output = directory / (fingerprint[:16] + ".json")
        self.data = dict(fingerprint=fingerprint, answers={}, grades={})
        if args.output.exists():
            self.data = json.loads(args.output.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict) or self.data.get("fingerprint") != fingerprint:
                raise ValueError("Fingerprint mismatch. Choose another --output to keep existing results.")
        self.answers, self.grades = self.data["answers"], self.data["grades"]
        self.contexts = {}
        self.active = None
        self.errors = 0
        self.start = perf_counter()
        self.failed = set()

    def check(self):
        if self.stopped and self.stopped():
            raise Stopped()

    def report(self, message):
        if not self.progress:
            print(message)

    def caution(self, message):
        self.cautions.append(message)
        self.report(message)

    def activate(self, options):
        if options["provider"] == "local" and self.server and self.active != options["model"]:
            self.check()
            self.server.change(options["model"], context=self.args.context)
            for _ in range(60):
                self.check()
                try:
                    self.active = options["model"]
                    return dict(options, model=llm.models(dict(provider="local"))[0])
                except (ValueError, OSError, IndexError):
                    sleep(.5)
            raise ValueError("Local model did not become ready")
        return options

    def request(self, payload, options, cache, key):
        self.check()
        start = perf_counter()
        try:
            result = evaluation.evaluate(payload, options)
        except Exception as exc:
            if payload["action"] == "answer" and "truncated its response" in str(exc):
                self.errors = 0
                result = dict(truncated=True)
            else:
                self.errors += 1
                problem = exc
                self.failed.add((payload["action"], key))
                result = None
        else:
            self.errors = 0
        if result is not None:
            if payload["action"] == "answer":
                result["bytes"] = len(payload["prompt"].encode())
            result["elapsed"] = perf_counter() - start
            cache[key] = result
            save(self.args.output, self.data)
        if self.errors >= 3:
            raise ValueError(f"Three consecutive request errors. Rerun to resume once fixed. Last error: {problem}")

    def stage(self, ids, rates, stage, cached_only=False):
        jobs = [(key, rate, digest([key, rate])) for rate in rates for key in ids]
        verdicts = {}
        for phase, action in enumerate(("answer", "grade")):
            options = None
            for i, (key, rate, slot) in enumerate(jobs, 1):
                self.check()
                q = self.questions[key]
                answer = self.answers.get(slot)
                if phase:
                    if not answer or answer.get("truncated"):
                        continue
                    normalized = " ".join(answer["answer"].split()).casefold()
                    code = digest([key, normalized])
                    cache = self.grades
                    payload = dict(action=action, question=q["question"], expected=q["answer"], answer=answer["answer"])
                else:
                    if answer:
                        continue
                    code, cache = slot, self.answers
                    cid, turn = q["conversation_id"], q["as_of_turn"]
                    index = cid, turn, rate
                    if index not in self.contexts:
                        history = self.histories[cid][:turn]
                        self.contexts[index] = ("\n\n".join(map(render, history)) if rate == 100
                                                else agent.reduce(history, rate)["text"])
                    prompt = "Recent conversation:\n" + self.contexts[index] + "\n\n" + q["question"]
                    payload = dict(action=action, prompt=prompt, seed=1)
                if code not in cache and (action, code) not in self.failed:
                    if cached_only:
                        return None
                    if self.progress:
                        self.progress(dict(stage=stage, action=action, rate=rate, done=i-1, total=len(jobs)))
                    if options is None:
                        options = self.activate(self.options[phase])
                        if not phase and options["provider"] == "local":
                            options = dict(options, max_tokens=1000)
                    self.request(payload, options, cache, code)
                    self.check()
                    if self.progress:
                        self.progress(dict(stage=stage, action=action, rate=rate, done=i, total=len(jobs)))
                    else:
                        print(f"{action} {rate}% {i}/{len(jobs)} {perf_counter()-self.start:.1f}s", flush=True)
                if phase and code in cache:
                    verdicts[slot] = cache[code]["correct"]
        valid = [k for k in ids if all(slot in verdicts or self.answers.get(slot, {}).get("truncated")
                                      for slot in (digest([k, r]) for r in rates))]
        self.exclusions[stage] = len(ids)-len(valid)
        self.report(f"Excluded {len(ids)-len(valid)} questions due to request or grading errors.")
        if not valid:
            raise ValueError("No complete paired questions")
        rows = {}
        self.report("kept  tokens saved          accuracy  change   95% interval  lost/gained  % saved per lost point")
        for rate in rates:
            gained = lost = estimates = 0
            savings, scores = [], []
            for key in valid:
                full, slot = digest([key, 100]), digest([key, rate])
                base, score = verdicts.get(full, False), verdicts.get(slot, False)
                scores.append(score)
                gained += score and not base
                lost += base and not score
                a, b = self.answers[full], self.answers[slot]
                field = "inputTokens" if a.get("inputTokens") and b.get("inputTokens") else "bytes"
                estimates += field == "bytes"
                savings.append(100 * (1 - b[field]/a[field]))
            label = "server" if not estimates else "bytes estimate" if estimates == len(valid) else "mixed bytes/server"
            row = paired(gained, lost, len(valid))
            if rate == 100:
                row["interval"] = [0, 0]
            diff = row["difference"]
            ratio = "no loss" if diff >= 0 else round(mean(savings)/-diff, 2)
            row.update(saved=mean(savings), source=label, accuracy=100*mean(scores), per_point=ratio)
            rows[rate] = row
            low, high = row["interval"]
            self.report(f"{rate:3}% {mean(savings):6.1f}% {label:15} {row['accuracy']:5.1f}% {diff:+6.1f} "
                  f"[{low:+5.1f}, {high:+5.1f}] {lost}/{gained}   {ratio}")
        if len(valid) < 100:
            self.caution(f"Caution: fewer than 100 questions ({len(valid)}).")
        return rows

    def coarse(self):
        self.cautions = self.warnings.copy()
        self.exclusions = {}
        args = self.args
        train, _ = split(self.questions)
        coarse = self.stage(train[:args.sample], [100, 80, 60, 40, 20], "coarse")
        safe = choices(coarse, args.margin, args.point_worth)["safe"]
        low, high = bounds(coarse, safe, self.caution)
        self.report(f"First look: down to {safe}% kept stays within {args.margin:g} points. "
              "The search starts one level higher because a small sample can be lucky.")
        rates = [100] + list(range(min(high, 95), low-1, -5))
        missing = sum(digest([k, r]) not in self.answers for k in train for r in rates)
        seconds = sum(mean(item["elapsed"] for item in cache.values()) for cache in
                      (self.answers, self.grades) if cache)
        self.report(f"Search range {low}–{high}%. Estimated stage 2: {seconds*missing/60:.1f} minutes "
              f"({missing} uncached search answers, plus held-out check afterwards).")
        return dict(rows=coarse, safe=safe, range=[low, high], minutes=seconds*missing/60,
                    missing=missing, exclusions=self.exclusions, cautions=self.cautions)

    def detailed(self, first, previous=None, cached_only=False):
        args = self.args
        train, held = split(self.questions)
        coarse = first["rows"]
        low, high = first["range"]
        rates = [100] + list(range(min(high, 95), low-1, -5))
        self.cautions = self.warnings.copy()
        self.exclusions = {}
        if previous:
            self.exclusions["detailed"] = previous["exclusions"]["detailed"]
            self.cautions.extend(previous["search_cautions"])
        self.report("Detailed search")
        rows = previous["rows"] if previous else self.stage(train, rates, "detailed")
        search_cautions = self.cautions[len(self.warnings):]
        result = choices(rows, args.margin, args.point_worth)
        def name(rate):
            return "none tested" if rate is None else "full text" if rate == 100 else f"{rate}% kept"
        self.report(f"Starts losing more than {args.margin:g} points: {name(result['starts_losing'])}\n"
              f"Loss beyond chance: {name(result['clear_loss'])}\n"
              f"Lowest rate within {args.margin:g} points: {name(result['safe'])}\n"
              f"Best value: {name(result['best'])}")
        selected = sorted({100, result["safe"], result["best"]}, reverse=True)
        check = {}
        if len(selected) == 1:
            self.caution("No reduced rate was chosen, so there is nothing to check.")
        elif not held:
            self.caution("Too few questions for a held-out check.")
        else:
            self.report("Held-out check on questions not used above")
            check = self.stage(held, selected, "held", cached_only)
            if check is None:
                return dict(result, rows=rows, search_cautions=search_cautions, needs_check=True,
                            held_out={}, cautions=self.cautions, exclusions=self.exclusions)
        for r in selected[1:]:
            for table in (rows, check):
                if table and table[r]["interval"][0] < -args.margin:
                    where = "search" if table is rows else "held-out check"
                    self.caution(f"Caution: {r}% interval still allows a drop beyond margin in {where}")
            if check:
                within = check[r]["difference"] >= -args.margin
                check[r]["within_margin"] = within
                self.report(f"{r}% held-out: " + ("within margin" if within else "outside margin"))
                if within != (rows[r]["difference"] >= -args.margin):
                    self.caution("Caution: the held-out check disagrees.")
        self.data["summary"] = dict(result, coarse=coarse, search=rows, held_out=check,
                                    margin=args.margin, point_worth=args.point_worth, range=[low, high])
        save(args.output, self.data)

        return dict(result, rows=rows, held_out=check, exclusions=self.exclusions,
                    search_cautions=search_cautions, cautions=self.cautions, needs_check=False)

    def run(self):
        for warning in self.warnings:
            print(warning)
        args = self.args
        first = self.coarse()
        if not args.proceed:
            if not sys.stdin.isatty():
                print("Rerun the same command with --continue.")
                return
            if input("Continue with the detailed search? [y/N] ").strip().lower() not in ("y", "yes"):
                return
        self.detailed(first)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    add = parser.add_argument
    add("--data", type=Path, help="Directory with answers.jsonl and conversation files (default extended demos)")
    providers = ("local", "api", "gemini", "claude")
    add("--provider", choices=providers, default="local", help="Answer provider")
    add("--model", default="", help="Answer model ID or unique local filename substring")
    add("--grader-provider", choices=providers, help="Grading provider (defaults to answer provider)")
    add("--grader", help="Grading model (defaults to answer model)")
    add("--running", action="store_true", help="Use the running local model for both roles")
    add("--context", type=int, default=20480, help="Local context size")
    add("--margin", type=float, default=3, help="Allowed accuracy loss in points")
    add("--point-worth", type=float, default=5, help="Savings points required per accuracy point lost")
    add("--sample", type=int, default=40, help="First-stage question count")
    add("--continue", dest="proceed", action="store_true", help="Run detailed search without prompting")
    add("--output", type=Path, default=Path("sweetspot-results.json"), help="Resumable results file")
    args = parser.parse_args(argv)
    if args.sample < 1 or not 0 <= args.margin <= 100 or not 0 <= args.point_worth < math.inf:
        parser.error("Use a positive sample, margin 0–100 and finite nonnegative point worth.")
    server = None
    try:
        if not args.running and "local" in (args.provider, args.grader_provider or args.provider):
            server = local_models.LocalServer()
        Search(args, server).run()
    except KeyboardInterrupt:
        print("Interrupted. Rerunning the same command resumes.")
        return 130
    except (ValueError, OSError, IndexError, EOFError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1
    finally:
        if server:
            server.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
