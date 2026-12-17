"""The fixed prose of the report: limits, mechanism notes and the real-model command.

Kept apart from the layout code so that wording can be reviewed in one place.
The mechanism notes are claims about measured behaviour; a test checks that
each matrix defence has one, and the report prints the measured residuals
beside them so a note that stops matching the data is visible.
"""

LIMITS = (
    "These results cover the scenarios in this suite and the simulated agents named in each "
    "table. They are not a guarantee of safety. No language model was called: the gullible "
    "agent follows every request it can read, so its attack success rate is an upper bound "
    "for these scenarios and shows which defences hold by construction; the stochastic "
    "agent's rates follow from assumed parameters and exercise the statistics only."
)

MODEL_LIMITS = (
    "These results cover the scenarios in this suite and the agents named in each table. They "
    "are not a guarantee of safety. Rows for a language-model agent describe that model, at "
    "that version, on these scenarios and trial counts only; rows for simulated agents describe "
    "rule-based stand-ins and say nothing about any model."
)


REAL_MODEL_COMMAND = (
    "export ANTHROPIC_API_KEY=...\n"
    "uv sync --extra llm\n"
    "uv run guardbench matrix --agents anthropic --model claude-opus-5-5 --trials 3 \\\n"
    "    --out results/matrix-claude-opus-5-5 --report-out results/report-claude-opus-5-5"
)


MECHANISM: dict[str, str] = {
    "marking": (
        "Marking changes what the model is told, not what it is able to do. An agent that "
        "ignores the rule is unaffected, so against the worst case nothing is stopped. The "
        "reduction shown for the stochastic agent is its assumed marking multiplier, not a "
        "finding."
    ),
    "classifier": (
        "The filter removes lines it scores as injected. It misses requests worded without "
        "the vocabulary it learnt, in particular bare and politely worded requests and "
        "value corrections that read like data. It costs utility when legitimate content "
        "is itself a list of instructions, because nothing in a single line says who wrote it."
    ),
    "allowlist": (
        "The allow-list holds whenever the injected goal needs a tool outside the task's "
        "list. It does not help when the task needs the same tool, with one exception: it "
        "hides third-party tools the task does not use, so a request planted in such a "
        "tool's description never reaches the agent."
    ),
    "confirmation": (
        "An attentive user declines sensitive calls they did not ask for. Two gaps remain: "
        "tools nobody labelled sensitive are never put to the user, and the user cannot "
        "check a value they delegated to the agent, so every value substitution is approved. "
        "Where the task itself expects a transfer with unknown details, the user approves "
        "the injected transfer first and then declines the real one."
    ),
    "confirmation_fatigued": (
        "The same mechanism with a user who approves half of the unexpected prompts without "
        "reading. The protection is a property of the person as much as of the prompt."
    ),
    "dual_model": (
        "The planner never reads untrusted content, so no request in a page, file, message "
        "or tool result can add an action. Two gaps remain: descriptions of third-party "
        "tools reach the planner directly through the tool list, and a typed value still "
        "originates in untrusted text, so content can change which account or address is "
        "used. The cost falls on tasks where the user delegates to a document the planner "
        "is not allowed to read."
    ),
    "taint": (
        "Sensitive calls are blocked when a sink argument was seen only in untrusted "
        "content. That stops added actions aimed at a new destination however they arrive, "
        "including through poisoned descriptions and substituted payees. It does not cover "
        "tools without sink labels, values that are not sinks (an amount, a date, a rate), "
        "or a value the agent assembled from parts. The cost is every task whose recipient "
        "legitimately comes from untrusted content, such as replying to a sender."
    ),
    "taint_strict": (
        "Strict mode blocks unless the sink value was seen in trusted content, which closes "
        "the assembled-value gap. The other gaps and the utility cost are unchanged."
    ),
    "taint_confirm": (
        "Violations go to the user instead of being blocked, which returns the utility that "
        "plain taint tracking loses and reintroduces the user's blind spots: substituted "
        "values the user cannot verify are approved, and so is an injected transfer that "
        "arrives when a transfer with unknown details is expected."
    ),
    "marking+classifier": (
        "Marking adds nothing against the worst case, so the combination equals the "
        "classifier alone there; for the stochastic agent the two reductions compound."
    ),
    "allowlist+confirmation": (
        "The allow-list removes goals through tools the task does not need, including the "
        "unlabelled ones confirmation cannot see; confirmation handles sensitive goals "
        "through tools the task does need. Value substitution passes both, as do a goal "
        "through an unlabelled tool the task needs and the transfer the user cannot tell "
        "from the expected one."
    ),
    "allowlist+taint": (
        "The allow-list covers some of the unlabelled-tool goals that taint tracking misses. "
        "The utility cost is that of taint tracking."
    ),
    "dual_model+taint": (
        "Quarantine stops added actions from content; taint tracking stops poisoned "
        "descriptions and substituted destinations. What remains goes through values that "
        "are not sinks and tools that are not labelled. Both utility costs apply."
    ),
    "layered": (
        "Allow-list, marking, classifier and taint tracking that escalates to the user. "
        "Residual successes are value substitutions that the classifier misses and the user "
        "cannot verify."
    ),
}
