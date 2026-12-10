.PHONY: help setup validate test suite baseline flakiness compare shorter-prompt smaller-model planted-bug promptfoo web clean

help:
	@echo "make setup          create .venv and install requirements"
	@echo "make validate       check every case and its fixtures (no API calls)"
	@echo "make test           offline checks only"
	@echo "make suite          run all 80 cases once, store the run"
	@echo "make baseline       run all 80 cases and mark the run as the baseline"
	@echo "make flakiness      run 5 attempts, then write docs/flakiness-report.md"
	@echo "make compare BASE=run-x NEW=run-y"
	@echo "make shorter-prompt | shorter-model | planted-bug   comparison runs"
	@echo "make promptfoo      export cases and run the promptfoo eval"
	@echo "make web            chat page on http://127.0.0.1:8000"

setup:           ; ./run.sh setup
validate:        ; ./run.sh validate
test:            ; ./run.sh pytest -q tests/test_offline.py
suite:           ; ./run.sh suite
baseline:        ; ./run.sh baseline
flakiness:       ; ./run.sh flakiness

compare:
	@./run.sh compare $(BASE) $(NEW)

shorter-prompt:  ; ./run.sh shorter-prompt
smaller-model:   ; ./run.sh smaller-model
planted-bug:     ; ./run.sh planted-bug
promptfoo:       ; ./run.sh promptfoo
web:             ; ./run.sh web

clean:
	rm -rf .pytest_cache __pycache__ agent/__pycache__ tests/__pycache__ scripts/__pycache__
