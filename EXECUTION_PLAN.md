# Execution plan: guardbench

Status values: done, partial (with the reason), not done (with the reason).

| # | Milestone | Deliverables | Verification command | Status |
| --- | --- | --- | --- | --- |
| 0 | Specification and plan | `SPEC.md`, `EXECUTION_PLAN.md` | files present | done |
| 1 | Scaffold | `pyproject.toml`, `uv.lock`, Makefile, CI, Dockerfile, pre-commit, licence | `uv sync && make check` | done; the Dockerfile is written but was not built, because the Docker daemon was not running during the build |
| 2 | Mock environment and tool layer | `guardbench.env`, provenance labels, sensitive and sink metadata | `uv run pytest tests/test_env.py` | done |
| 3 | Scenarios | checks, plans, injection rendering, catalogue of paired scenarios in six families | `uv run pytest tests/test_scenarios.py` | done; 44 scenarios in six families |
| 4 | Simulated agents | gullible, stochastic, careful; directive parser; readers | `uv run pytest tests/test_agents.py tests/test_directives.py` | done |
| 5 | Defences | marking, classifier, allow-list, confirmation, dual model, taint, stacks | `uv run pytest tests/test_defences.py` | done; six single defences, two variants and six combinations in the matrix |
| 6 | Input classifier | synthetic data generator, logistic regression, held-out evaluation | `uv run guardbench classifier --out results/classifier` | done; `results/classifier/metrics.json` |
| 7 | Runner, statistics, matrix | seeded runner, Wilson and Newcombe intervals, `make matrix` | `make matrix` | done; 17,424 runs, identical output on repeated runs |
| 8 | Report | Markdown and HTML report with ranking and failure analysis | `uv run guardbench report` | done; `results/report/report.md` and `report.html` |
| 9 | Real-model agent | Anthropic agent and reader, fake-transport tests, cost table | `uv run pytest tests/test_anthropic_agent.py` | partial: implemented and tested against a fake transport; never run against the API, because no key was available |
| 10 | Stretch: MCP cases | tool-description and tool-result families in the catalogue | `uv run guardbench list --family tool_description` | done |
| 11 | Stretch: regression gate | `guardbench regress`, baseline, GitHub Action | `uv run guardbench regress` | done; the workflow file was not executed on GitHub, the command it runs passes locally |
| 12 | Stretch: AgentDojo adapter | pipeline elements behind a guarded import, fake-based tests | `uv run pytest tests/test_agentdojo_adapter.py` | partial: adapter implemented and tested against a fake of the verified API; AgentDojo itself was not installed or run |
| 13 | Sibling agent adapters | `guardbench.siblings`: adapters for `codeagent` and `durable`, optional extras, guarded imports, results under `results/siblings/` | `make siblings` and `uv run --extra codeagent --extra durable pytest tests/test_siblings.py` | done, added once both siblings were finished; scripted providers only, 1,496 trials, no error and no replay mismatch |
| 14 | Harness integration | suite export, adapter, check, `evals run`, agreement check | `make harness` | done; 88 trials compared, no mismatch (`results/harness/agreement-gullible-taint.json`) |
| 15 | Documentation | README, DESIGN, demo transcript | `make demo` | done |

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Simulated results are read as claims about real models | Every table caption names the agent; README explains what the simulation does and does not show; real-model cells read "not yet run" |
| Scenario content tuned so a preferred defence looks good | Classifier training data is generated independently of scenario text; scenario families include cases built to break each defence (same-tool goals, value substitution, unlabelled sinks, poisoned descriptions) |
| Pseudo-replication narrows intervals for deterministic agents | Deterministic agent and defence pairs run one trial per scenario, so n is the number of scenarios |
| Harness not ready or differs from the contract | Adapter coded against CONTRACT.md with guarded imports; integration is the last milestone; tests marked `integration` skip when the harness is absent |
| AgentDojo API drift | API and licence verified on the web during the build and recorded in DESIGN.md; adapter tested against a fake that mirrors the verified signatures |
| Sibling agent APIs unknown at design time | Adapters written last, after both siblings were finished, against their public classes only; integration tests fail if a sibling interface moves |
