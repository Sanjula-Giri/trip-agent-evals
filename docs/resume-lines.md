# Résumé lines

Fill the placeholders with numbers from your own runs. Do not copy numbers you
did not measure.

Pull the numbers from the database:

```bash
# cases, runs and overall pass rate of your baseline
python - <<'PY'
from agent import db
row = db.baseline_run()
rows = db.fetch_results(row["run_id"])
print(row["run_id"], row["model"], row["prompt_hash"])
print(f"{sum(int(r['passed']) for r in rows)}/{len(rows)} checks passed")
PY
```

## Lines

- Built a trip-planning agent (Python, Claude API, tool use) with [N] YAML
  evaluation cases that check the tool-call trace, not only the final text.
- Caught a planted regression where a "harmless" prompt edit stopped the agent
  checking weather: [X] of [A] weather cases went red while the answers still
  read normally.
- Built a SQLite results harness with a [Y]-of-5 pass rule and a flakiness
  report, so prompt and model comparisons take minutes instead of guesswork.
- Compared a shorter system prompt and a smaller model against the baseline;
  named [B] regressed and [C] fixed cases before shipping the change.

## Thirty-second script

"When you change an agent prompt, the final answer can still read fine while
the agent quietly skips a tool and invents the result. So I test the trace:
which tools ran, in what order, with what arguments. This project has [N]
cases across six groups, a pytest harness that writes every attempt to SQLite,
and a compare script that names the regressed and fixed cases. To prove it
catches real breakage, I planted a harmless prompt tweak that drops the weather
check: the weather cases go red and the README shows the diff."

Rehearse it out loud twice. Keep the planted-bug demo under 90 seconds.
