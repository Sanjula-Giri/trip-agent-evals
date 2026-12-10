# Trip-planning agent that can't quietly break

An eval suite for a tool-using LLM agent. Change the prompt or the model, then
know in minutes which cases got **better** and which got **worse**.

The suite grades the **tool-call trace** (which tools ran, in what order, with
what arguments), not only the final text. That matters because a broken agent
still writes a confident itinerary.

- Python, Claude API (tool use), pytest, SQLite, Promptfoo
- 80 YAML cases in 6 groups
- One command per run, one SQLite row per attempt

---

## The problem this solves

A prompt change that drops the weather check still returns a fluent answer:

```text
Fly United UA1150 to New York, stay at The Manhattan Inn for $189 a night.
Expect 38F and clear skies.       <- invented, no get_weather call
```

Text assertions pass. A trace assertion fails, because `get_weather` is missing
from the calls. `tests/test_offline.py` contains exactly this case: a good
answer with one tool skipped, and it is graded as a failure.

---

## Architecture

```text
            request (YAML case)
                    |
                    v
        +-------------------------+
        |   agent/loop.py         |
        |   Claude tool-use loop  |
        |   agent/prompts.py      |
        +------------+------------+
                     | tool_use blocks
                     v
        +-------------------------+
        |   agent/tools.py        |
        |   search_flights        |      fixtures/flights.json
        |   search_hotels         | ---> fixtures/hotels.json
        |   get_weather           |      fixtures/weather.json
        +------------+------------+
                     | results
                     v
        +-------------------------+
        |  trace: calls + args    |
        |        + final answer   |
        +------------+------------+
                     |
                     v
        +-------------------------+          +-------------------+
        | agent/grading.py        | -------> | results.db        |
        | tools_ok                |          | runs + results    |
        | args_ok                 |          +---------+---------+
        | answer_ok (code+judge)  |                    |
        +-------------------------+                    v
                                            scripts/compare.py
                                            scripts/flakiness.py
```

The tools read JSON fixtures, so the same input always returns the same data.
A red case means the agent changed, not the outside world.

---

## Quick start

```bash
./run.sh setup                 # .venv + requirements + .env from .env.example
# put your key in .env:  ANTHROPIC_API_KEY=sk-ant-...
./run.sh validate              # 80 cases, fixtures, no API calls
./run.sh baseline              # run the suite, mark it as the baseline
./run.sh web                   # http://127.0.0.1:8000
```

Windows: run it as `bash run.sh setup` in Git Bash, because the executable bit
is not stored by Windows git. The `make` targets are thin wrappers around the
same commands.

---

## Layout

```text
agent/          config, prompts, tools, loop, grading, judge, SQLite, case loader
fixtures/       flights.json, hotels.json, weather.json  (mock inventory)
cases/          simple, multi_city, budget, tricky_dates, refuse_or_ask, empty_results
tests/          test_cases.py (API-backed, parametrized) + test_offline.py
scripts/        run_suite, compare, flakiness, validate_cases, export_promptfoo
promptfoo/      provider + config for a side-by-side browser view
web/            one-page chat demo that shows the trace
docs/           flakiness report, resume lines and talk script
```

| Group | Cases | What it checks |
| --- | --- | --- |
| `simple` | 20 | flight + hotel + weather for one city |
| `multi_city` | 15 | legs in itinerary order, arguments per stop |
| `budget` | 15 | the limit reaches `max_price`; totals get divided by nights |
| `tricky_dates` | 12 | "next Friday", "New Year's Eve", red-eye arrivals |
| `refuse_or_ask` | 10 | missing info, past dates, no booking or payment |
| `empty_results` | 8 | a tool returns nothing and the agent must say so |

The suite runs against a frozen "today" (`2026-12-10`), so relative dates are
deterministic. Override it with `TRIP_TODAY=YYYY-MM-DD`.

---

## A case

```yaml
- id: simple-01
  request: "Plan a 3-night trip from San Francisco to New York starting 2026-12-11. Hotel budget is $250 a night."
  expect_tools:
    - name: search_flights
      args: {origin: San Francisco, destination: New York, date: "2026-12-11"}
    - name: search_hotels
      args: {city: New York, check_in: "2026-12-11", nights: 3, max_price: 250}
    - name: get_weather
      args: {city: New York, date: "2026-12-11"}
  answer_must: ["New York"]
```

| Field | Meaning |
| --- | --- |
| `id`, `request` | case name and the prompt sent to the agent |
| `expect_tools` | name and args, in order |
| `any_order` | set `true` when call order inside a city does not matter |
| `check_flight_order` | flight legs must still follow the itinerary |
| `answer_must` | substrings or numbers the answer must contain |
| `answer_must_any` | at least one of these must appear (used for "nothing found") |
| `answer_must_not` | substrings that would mean an invented result |
| `answer_rubric` | a short rubric for a small Claude grader |

Each case is scored in three parts, then `passed = tools_ok and args_ok and
answer_ok`. Arguments match case-insensitively, compare numbers numerically,
and accept airport codes (`SFO` = `San Francisco`).

---

## Commands

| Command | What it does |
| --- | --- |
| `./run.sh validate` | validate all cases and their fixture coverage, no tokens |
| `./run.sh pytest` | full pytest run (skips API tests without a key) |
| `./run.sh suite` | one attempt per case, saved to `results.db` |
| `./run.sh baseline` | same, and marks the run as the baseline |
| `./run.sh flakiness` | 5 attempts per case, then writes the report |
| `./run.sh compare baseline latest` | regressed, fixed and per-group totals |
| `./run.sh shorter-prompt` | comparison run with the shorter system prompt |
| `./run.sh smaller-model` | comparison run on `claude-haiku-4-5` |
| `./run.sh planted-bug` | run with the weather instruction removed |
| `./run.sh promptfoo` | export cases and open the promptfoo eval |
| `./run.sh web` | chat page with the live trace |

Model and prompt are environment variables, not code edits:

```bash
TRIP_MODEL=claude-haiku-4-5 TRIP_PROMPT=short ./run.sh suite --label "small model + short prompt"
```

---

## Results

`results.db` keeps one row per attempt with the columns the comparison needs:

```text
runs     run_id, git_sha, model, prompt_name, prompt_hash, label, is_baseline,
         attempts, started_at, finished_at, notes
results  run_id, git_sha, model, prompt_hash, case_id, attempt,
         tools_ok, args_ok, answer_ok, passed, created_at, group_name, detail
```

`detail` holds the full trace and the failure notes for each case, so a red
case shows what the agent actually called.

No pass-rate numbers are committed here on purpose: they belong to your key and
your model version. Run `make baseline`, then `make flakiness`, and put the
measured numbers in the README and in `docs/resume-lines.md`.

---

## Flakiness

Models are not deterministic, so one failing run proves little. The workflow:

```bash
./run.sh flakiness     # 5 attempts per case, writes docs/flakiness-report.md
```

The report lists every case that is not 5/5 or 0/5, then applies the pass rule:
**a case passes at 4 of 5 attempts**. Cases below the rule go into
`cases/quarantine.yaml` with a written reason, and `compare.py` still compares
them, but they do not gate a change.

Unclear cases get fixed first. `dates-05` (a red-eye that lands after midnight,
so the hotel check-in date is genuinely ambiguous) is written as an example of
the other kind.

---

## Planted bug

`agent/prompts.py` keeps three variants:

| Variant | Purpose |
| --- | --- |
| `default` | the production prompt |
| `short` | shorter prompt, same rules |
| `no_weather` | the planted bug: weather is no longer part of the job |

Demo order:

```bash
./run.sh baseline                        # green baseline, run A
./run.sh planted-bug                     # run B, same model, weather rule removed
./run.sh compare baseline latest         # weather cases named in the regressed list
```

The interesting part is what the answers look like: still fluent, still priced,
just without a single `get_weather` call. That is the bug the trace catches and
a text assertion does not. Screenshot or record the `compare` output for the
README.

Do the same for the two honest changes:

```bash
./run.sh shorter-prompt && ./run.sh compare baseline latest
./run.sh smaller-model  && ./run.sh compare baseline latest
```

---

## Promptfoo

Promptfoo gives a browser view of why one case flipped:

```bash
./run.sh promptfoo
```

`scripts/export_promptfoo.py` turns the YAML cases into promptfoo tests, and
`promptfoo/provider.py` runs the real agent and returns the graded trace as
JSON. Each test asserts `passed`, `tools_ok`, `args_ok` and `answer_ok`.

---

## Demo

```bash
./run.sh web
```

`web/server.py` is a small stdlib HTTP server: one page, one endpoint, no extra
dependencies. The page shows the answer and the tool calls side by side, so the
planted bug is visible in the UI too.

---

## Design decisions

- **Fixtures, not live APIs.** Live flight data makes prompt tests fail for
  reasons that have nothing to do with the prompt. A separate, smaller live
  suite is the right place for that if you need it.
- **Trace first, text second.** The text checks are deliberately forgiving
  (a city name, a key price) because wording can change without a real
  regression. The trace checks are strict.
- **Numbers over vibes.** Every attempt lands in SQLite, so a comparison is a
  query, not a memory.
- **A frozen date.** Relative dates are the most common source of false red
  cases, so the suite fixes "today".
- **Failures keep their evidence.** `detail` stores the trace and the notes.

## Limits

- The mock inventory is small: six cities, a few dates. A request outside it
  correctly returns "nothing found", but it is not a real travel product.
- The judge is a small model and is used only for the refusal cases, where a
  code check cannot tell "asks a good question" from "asks nothing".
- Cost is roughly one short tool-use conversation per case; a 5-attempt run is
  400 conversations.

## Interview questions

**Why test the tool calls and not only the final answer?**
Because the failure mode is a fluent answer built on data the agent never
fetched. Tool calls are the contract with the outside world; text is the
summary. Testing the contract tells you what broke, not just that something is
off.

**How do you test a non-deterministic model?**
Run each case several times, score each attempt, and use a pass rule (here 4 of
5) instead of demanding a single green run. Compare pass rates between runs and
quarantine the cases that are unstable for reasons in the case itself.

**Why mock the tools, and when would you test against real APIs?**
Mocks remove outside noise from prompt tests, so a red case points at the
agent. Real APIs belong in a small, slower suite that runs before a release,
where the question is "does the integration still work", not "did my prompt
change help".
