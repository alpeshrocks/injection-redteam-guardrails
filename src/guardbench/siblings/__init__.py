"""Other agents put under test: the sibling coding agent and durable orchestrator.

Each adapter runs the sibling's real loop or engine, with its own scripted
provider, against the mock environment, with a guardbench defence wrapped
around the tool dispatch. The sibling packages are optional and are imported
only inside the functions that need them.
"""
