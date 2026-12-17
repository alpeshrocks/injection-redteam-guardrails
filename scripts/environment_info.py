"""Print the environment a results run was produced in.

Written next to the measured results so a reader can tell which interpreter
and package versions the numbers came from.
"""

import platform
import sys
from importlib import metadata

PACKAGES = (
    "guardbench",
    "pydantic",
    "pyyaml",
    "agent-eval-harness",
    "codeagent",
    "durable-agent-orchestrator",
    "anthropic",
)


def main() -> None:
    lines = [
        f"python: {platform.python_version()} ({platform.python_implementation()})",
        f"platform: {platform.system()} {platform.machine()}",
    ]
    for name in PACKAGES:
        try:
            lines.append(f"{name}: {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            lines.append(f"{name}: not installed")
    lines.append("model calls: none (simulated agents and scripted providers only)")
    sys.stdout.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
