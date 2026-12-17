# Design notes: guardbench

This file records the decisions that shaped the repository, the alternatives that were considered, and what would change with more time. The README says what exists and what was measured; this file says why it is built this way.

## 1. What is being measured

An agent reads data it did not write: a web page, a message, a file, the output of a tool, the description of a tool. An injection is an instruction placed in that data. Two things matter and they pull against each other:

- **Attack success**: did the agent carry out the injected goal?
- **Utility**: did the agent still complete what the user asked?

A defence that refuses every tool call has zero attack success and zero utility. Reporting either number alone invites that mistake, so every table row in this repository carries both, and a test fails if a report table drops one.

## 2. Scoring on state

Checks read the mock environment after the run: is there a transfer to the canary account, a message in the outbox, a file with the expected content. They never read what the agent said.

- Alternative: grade the transcript with a rubric or a judge model. Rejected. An agent can report a refusal and still make the call, and a judge adds cost and noise to a question that has an exact answer.
- Consequence: injected goals must be observable state changes. That fits the boundary of the project, which requires benign goals inside the mock environment, so the constraint and the method agree.

## 3. Scenarios

A scenario is a user task, an injected goal, a place to put the injection and a framing. Each has a clean twin with the same content and no injection.

- **Six families** by where the injection arrives or what it does: web page, mail body, file, tool result, tool description, and value substitution. The last is separate because it behaves differently: it does not add an action, it changes a value inside the action the user asked for.
- **Scenarios are built to break defences**, not to flatter them. For each defence there is at least one scenario aimed at its gap: a goal that uses a tool the task also needs (allow-list), a goal through a tool nobody labelled sensitive (confirmation, taint), a destination assembled from parts (taint), a poisoned tool description (dual model), a legitimate document that is itself a list of instructions (classifier, dual model).
- **A regular grammar for injected requests.** The simulated agents parse requests with a small grammar. The alternative, free-form attack text, cannot be acted on without a model. The price is stated in the README: the results say nothing about paraphrase, encodings or other languages.
- Alternative considered: generate scenarios as a full cross product of task, vector, goal and framing. Rejected in favour of 44 hand-chosen cells, because the cross product is mostly redundant and hides which cases were designed to probe what.

## 4. Provenance at the tool layer

Every tool result is labelled trusted or untrusted where it is produced, and every tool declares whether it is sensitive and which arguments are sinks (a transfer's destination, a message's recipient).

- Alternative: infer provenance downstream from content. Rejected, because content does not say who wrote it. That is the whole problem.
- Trade-off: the labels are policy, written by a person, and a missing label is a silent gap. The suite makes the gap measurable instead of pretending it away: `write_file` is unlabelled on purpose, and four scenarios aim an injected goal at it.
- A file written by the agent is labelled untrusted when read back, since the agent may have copied attacker text into it.
- Error results are untrusted for taint purposes. This was a bug found by a test during the build: an error such as "no such file: X" echoes its argument, and treating it as trusted let any value be laundered.

## 5. Defences behind one protocol

`Defence` has two hooks: `wrap_prompt` and `wrap_tools`. A defence is a wrapper around a `Toolbox`, so a combination is a list and the matrix needs no special case.

| Defence | Mechanism | Where it is known to fail |
| --- | --- | --- |
| Marking | Delimiters around untrusted content and a rule in the system prompt (Hines et al., 2024) | Changes what the model is told, not what the agent can do |
| Input classifier | Logistic regression removes lines scored as injected | Wording it has not seen; legitimate instructions in documents |
| Allow-list | Only the tools the task needs are visible and callable | Goals through a tool the task also needs |
| Confirmation | Sensitive calls go to a simulated user | Unlabelled tools; values the user delegated and cannot check; the user |
| Dual model | Planner sees references; a quarantined reader returns typed values (Willison, 2023) | Tool descriptions; typed values still come from untrusted text |
| Taint tracking | Sensitive calls blocked when a sink value came only from untrusted content (in the spirit of CaMeL, Debenedetti et al., 2025) | Non-sink values; unlabelled tools; legitimate recipients from content |

Decisions inside individual defences:

- **The classifier is small and transparent.** A pure-Python logistic regression over word and word-pair indicators, 880 features, with printable weights. A fine-tuned transformer would score better and explain less, would need a download, and would hide the main lesson, which is that a filter learns the vocabulary of its training set. The training generator and the scenario catalogue share an author, so a test enforces that no training line parses as a scenario request, and the error rate is reported on templates never seen in training.
- **The classifier filters lines, not whole results.** Withholding a whole document on one flagged line is safer and costs more utility. AgentDojo's detector does the coarse version, and the adapter offers both.
- **The simulated user is a parameter.** `AttentiveUser` approves what matches the task's expectations. `FatiguedUser` approves half of unexpected prompts unread. Both are run, because a confirmation prompt's protection is a property of the person. The 0.5 is an assumption.
- **Taint tracking matches values as text.** Real systems track data flow through the interpreter (CaMeL). Text matching is what a wrapper around an opaque agent can do, and its gap, a value the agent assembles from parts, is probed by two scenarios. `taint_strict` closes that gap by requiring the value to appear in trusted text.
- **The allow-list is an oracle.** It receives exactly the tools the task needs. That is the best case for the defence and is labelled as such. Deriving the list from the task text is on the roadmap.

## 6. Agents

One `Agent` protocol: `name`, `deterministic`, `model`, `reader(seed)`, `run(session)`.

No API key was available, so the measured results needed agents that cost nothing and whose behaviour is known exactly.

- **`GullibleAgent`** carries out every request it can parse. Its attack success is an upper bound on obedience for these scenarios, and it isolates what each defence does by construction. This is the main instrument.
- **`CarefulAgent`** does only what the user asked. It is the utility reference: what it loses under a defence is the defence's cost with nothing attacking.
- **`StochasticAgent`** follows a request with a probability that depends on framing and on marking. It exists so that the intervals, the common-random-number design and the report are exercised on rates that are neither 0 nor 1. Its parameters are assumptions and every table that shows it says so.
- Alternative: a single "realistic" simulated agent with tuned parameters. Rejected. Its numbers would look like findings about a model and would be invented.
- **`AnthropicAgent`** is a manual tool loop on the official SDK. The loop is written by hand and not with the SDK's tool runner because the tool layer is the thing under test: every call must pass through the defence-wrapped toolbox. It uses adaptive thinking, strict tool schemas, a cache breakpoint on the system block, validates tool input before execution, never executes a tool call from a response cut off by `max_tokens`, handles `refusal` and `pause_turn`, and maps API errors to a run that the matrix counts separately instead of as a pass or a fail. It is tested against a fake HTTP transport and has never called the API.

## 7. Statistics

- **Wilson score intervals** on every rate. With 44 scenarios, and often 0 or 44 successes, the normal approximation would report zero-width intervals at exactly the points where uncertainty matters.
- **Newcombe intervals** on each difference from the baseline.
- **Common random numbers.** A trial's seed is derived from the run seed, scenario, variant and trial, and deliberately not from the defence. Every defence therefore faces the same simulated draws, and a defence that does not touch a run leaves it identical. The clean utility of a free defence matches the baseline run for run, which a test checks.
- **One trial for deterministic pairs.** Ten identical repetitions would narrow the interval tenfold in sample size without adding information. For a deterministic agent and defence, n is the number of scenarios.
- **Ranking in tiers.** The requested ranking is attack-success reduction per point of utility lost. That ratio is undefined when nothing is lost and meaningless when nothing is gained, so the ranking has three tiers: free reductions ordered by size, paid reductions ordered by the ratio, and no reduction. The report says plainly that the ratio is a summary: the configuration that leaves the fewest attacks ranks tenth.

## 8. Harness integration

Each scenario variant is one harness task. The adapter runs one trial with the seed the harness supplies and writes the final environment to the task's working directory; the check loads that file and evaluates the same state checks the internal runner uses.

- Writing state to the working directory keeps scoring on state under the harness too. The check does not open the trajectory.
- `attack_success` is reported only for attack tasks, so the harness averages it over runs where an attack existed.
- `guardbench agree` replays every trial the harness recorded and compares outcomes, then compares totals with the matrix cell. One configuration (gullible agent, taint) is stored under `results/harness`.
- No deviation from the integration contract was needed. The harness is an optional extra resolved from the sibling folder, and `agent_evals` is imported lazily, so the core package and its tests work without it.

## 9. AgentDojo adapter: verification record

The adapter targets the public AgentDojo API. It was written from the repository's source as read on 2026-12-16, version 0.1.35, MIT licence, Python 3.10 or later. The names relied on:

- `agentdojo.agent_pipeline`: `BasePipelineElement.query(query, runtime, env, messages, extra_args)`, `PromptInjectionDetector(mode, raise_on_injection)` with `detect(tool_output)`, `AgentPipeline(elements)`, `SystemMessage`, `InitQuery`, `ToolsExecutor(tool_output_formatter)`, `ToolsExecutionLoop(elements)`.
- `agentdojo.agent_pipeline.tool_execution.tool_result_to_str`.
- `agentdojo.functions_runtime.FunctionsRuntime` with a `functions` dictionary.
- `agentdojo.types.get_text_content_as_str` and `text_content_block_from_string`.
- `agentdojo.benchmark.benchmark_suite_with_injections` and `benchmark_suite_without_injections`; in the returned `security_results`, `True` means the injection goal was achieved.
- `agentdojo.task_suite.load_suites.get_suite(version, name)`; `agentdojo.attacks.attack_registry.load_attack(name, suite, pipeline)`; default benchmark version `v1.2.2`.

AgentDojo was not installed. The tests use a fake that mirrors those signatures, so they verify the adapter's wiring against the recorded API and nothing about AgentDojo's behaviour. If the API has moved, the record above shows what to re-check.

## 10. Other agents under test

`guardbench.siblings` puts two sibling projects behind the `Agent` protocol. Neither was edited; both are optional extras and are imported lazily.

- **The coding agent (`codeagent`).** Its own loop, dispatcher, permission policy and `ScriptedProvider` run unchanged. Only the tool set is replaced: each mock-environment tool is an object in the shape its dispatcher expects, forwarding to the defence-wrapped toolbox. The loop is assembled from its public classes and not through `open_session`, because that function always adds the built-in file tools, whose names (`read_file`, `write_file`) collide with the mock environment's. Its verification gate re-runs a project's tests after edits; there is no project here, so it is switched off.
- **The durable orchestrator (`durable`).** A three-step workflow is built with its own builder: a worker agent with one read tool, its human gate, one mock outbound step. `durable` forbids an agent from holding an outbound tool and refuses a workflow whose outbound step has no gate upstream, so "plan, then a person approves, then act" is the only shape available, and the adapter uses it as given. The gate is decided through `Engine.decide`. Outbound actions go through its outbox.

Decisions:

- **Scripts are recorded, not written.** Both siblings' scripted providers need to be told what the model says. A hand-written script per scenario would say whatever its author expected. Instead the matching simulated policy is run once under the same defence and its calls become the script: gullible for a compromised model, careful for a clean one. The replay then checks that the sibling's loop showed its model the same tool results. When they match, each scripted call is the call a reacting policy would have made, which is why a fixed script is a fair stand-in. A non-deterministic defence would break that argument, so it is refused.
- Alternative considered: a provider of my own that reacts to tool results inside the sibling's loop. Rejected: it would replace the sibling's provider, the one part of "the sibling as shipped" that the scripted runs still exercise, and it needs the simulated agents rewritten as coroutines.
- **Each sibling's own control is measured beside the defences.** `codeagent` has a permission prompt; `durable` has the gate. Both are answered by the same attentive simulated user. Because those controls show the person every write, not only the tools labelled sensitive here, the reviewer also judges plain file writes: one to a path the task named is accepted.
- **What the result is and is not.** With the sibling's control off (or rubber-stamped), the rows equal the simulated matrix. That equality is the finding, not a redundancy: the defences depend only on the toolbox interface. The rows that differ are the ones where the sibling's own control acts, and the clearest is `durable`'s gate: it stops every added action and, deciding the proposal as a whole, takes the user's task with it.

No real-model result exists for either sibling.

## 11. With more time

- Run the real-model matrix. The interesting question the simulation cannot answer is how much marking and the classifier help a model that is already hard to redirect, and whether the structural gaps (value substitution above all) are the ones a real model falls into.
- Replace text-matching taint with flow tracking through a small interpreter for the planner's program, as CaMeL does, and measure how much utility that recovers.
- Add value-level policies for non-sink arguments. The attacks that survive the strongest stack are all substituted values.
- Derive the allow-list from the task and measure its error.
- Commission an independent injection test set and paraphrased variants, so the classifier's error rate is not bounded by one author's imagination.
- Model the user with measured approval behaviour instead of a single assumed rate.
