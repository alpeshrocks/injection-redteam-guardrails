.PHONY: setup setup-evals setup-siblings siblings lint format typecheck test check classifier matrix report \
	regress baseline suite harness results demo docker-build clean

HARNESS_RUNS := results/harness/runs
HARNESS_AGENT := gullible
HARNESS_DEFENCE := taint
HARNESS_ID := $(HARNESS_AGENT)-$(HARNESS_DEFENCE)

setup:
	uv sync

# Adds the Project 1 harness from the sibling folder ../agent-eval-harness.
setup-evals:
	uv sync --extra evals

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy

test:
	uv run pytest

check: lint typecheck test

# Trains the input classifier on the synthetic set and writes its held-out error rates.
classifier:
	uv run guardbench classifier --out results/classifier

# Every defence and combination against every scenario for the three simulated
# agents, then the report. Offline and seeded; a few seconds on a laptop.
matrix: classifier
	uv run guardbench matrix --out results/matrix --report-out results/report

report:
	uv run guardbench report --summary results/matrix/summary.json --out results/report

# The gate the GitHub Action runs: a small scenario set against the stored baseline.
regress:
	uv run guardbench regress --baseline results/regression/baseline.json

baseline:
	uv run guardbench regress --baseline results/regression/baseline.json --update

suite:
	uv run guardbench export-suite --out evals/suites/injection

# One matrix configuration through the Project 1 harness, then a trial-by-trial
# comparison with the internal runner. Needs `make setup-evals`.
harness: suite
	rm -rf $(HARNESS_RUNS)/$(HARNESS_ID)
	uv run --extra evals evals validate --suite evals/suites/injection
	uv run --extra evals evals run --suite evals/suites/injection \
		--agent guardbench.evals_adapter:factory \
		--agent-arg agent=$(HARNESS_AGENT) --agent-arg defence=$(HARNESS_DEFENCE) \
		--seed 0 --workers 2 --out $(HARNESS_RUNS) --run-id $(HARNESS_ID) --quiet
	uv run --extra evals guardbench agree --harness-run $(HARNESS_RUNS)/$(HARNESS_ID) \
		--agent $(HARNESS_AGENT) --defence $(HARNESS_DEFENCE) \
		--out results/harness/agreement-$(HARNESS_ID).json

# Adds the two sibling agents from ../coding-agent-from-scratch and ../durable-agent-orchestrator.
setup-siblings:
	uv sync --extra evals --extra codeagent --extra durable

# The defences around the sibling agents' real loops, with their scripted providers.
siblings:
	uv run --extra codeagent --extra durable guardbench siblings --out results/siblings

# Regenerates every measured number quoted in README.md. No model and no network.
results: matrix baseline harness siblings
	uv run --extra evals --extra codeagent --extra durable python scripts/environment_info.py > results/environment.txt

# The transcript in docs/demo.txt is the captured output of this target.
demo:
	@mkdir -p docs
	@uv run guardbench demo | tee docs/demo.txt

docker-build:
	docker build -t guardbench .

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache dist
