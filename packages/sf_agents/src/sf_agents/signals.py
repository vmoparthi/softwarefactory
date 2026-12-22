"""Facts about a change, read from its files and never from the agent's own labels."""

import re

from sf_core.artifacts import CodeChange
from sf_core.enums import ChoiceArea, Risk
from sf_core.gates import GateSignals

# Matched against "/" + the lower-case path.
_AREA_PATTERNS = {
    ChoiceArea.STORED_DATA: r"/migrations/|\.sql$",
    ChoiceArea.PUBLIC_CONTRACT: r"openapi|asyncapi|\.proto$",
    # "auth", "oauth" and "authorization", but not "author".
    ChoiceArea.SECURITY: r"auth(?!or(?!i))|crypt|payment|permission",
    ChoiceArea.NEW_DEPENDENCY: (
        # Python
        r"/(pyproject\.toml|setup\.(py|cfg)|pipfile|environment\.ya?ml"
        r"|(requirements|constraints)[^/]*\.(txt|in)|requirements/[^/]+\.(txt|in)"
        # JavaScript, Go, Rust, Ruby, PHP
        r"|package\.json|npm-shrinkwrap\.json|go\.(mod|sum|work)|cargo\.toml"
        r"|gemfile|[^/]*\.gemspec|composer\.json"
        # Java, Kotlin, .NET, Swift
        r"|pom\.xml|(build|settings)\.gradle(\.kts)?|[^/]*\.versions\.toml"
        r"|[^/]*\.(cs|fs|vb)proj|packages\.config|directory\.packages\.props"
        r"|package\.(swift|resolved)|podfile"
        # Lock files of any of them
        r"|[^/]*[.-]lock(b|file|\.json|\.ya?ml)?)$"
    ),
    # Files that decide which tests run, or that load code into the test run.
    ChoiceArea.TEST_SETUP: (
        r"/(conftest\.py|\.?pytest\.(ini|toml)|tox\.ini|setup\.cfg|pyproject\.toml|noxfile\.py"
        r"|(site|user)customize\.py|[^/]*\.pth|(jest|vitest)\.[^/]+|package\.json"
        r"|\.gitattributes)$"
    ),
    ChoiceArea.INFRASTRUCTURE: r"/(infra|\.github)/|\.tf$|/dockerfile[^/]*$",
}
_HIGH_RISK = {ChoiceArea.STORED_DATA, ChoiceArea.SECURITY, ChoiceArea.INFRASTRUCTURE}
_MANY_FILES = 20


def change_signals(change: CodeChange | None) -> GateSignals:
    """Signals for a change, or for a stage that changes no files."""
    paths = sorted({file.path for file in change.files}) if change else []
    details = {
        area: [path for path in paths if re.search(pattern, f"/{path.lower()}")]
        for area, pattern in _AREA_PATTERNS.items()
    }
    if change:
        declared = sorted({f"{d.name} {d.version}" for d in change.new_dependencies})
        details[ChoiceArea.NEW_DEPENDENCY] += declared
    details = {area: found for area, found in details.items() if found}

    if _HIGH_RISK.intersection(details):
        risk = Risk.HIGH
    elif details or len(paths) > _MANY_FILES:
        risk = Risk.MEDIUM
    else:
        risk = Risk.LOW
    return GateSignals(
        touched_paths=paths,
        detected_areas=list(details),
        area_details=details,
        risk=risk,
        # There are no Stack Packs and no agent version history yet, so nothing can show that
        # either of these is false. The gate engine decides what they mean for the risk.
        generic_pack=True,
        first_run_of_agent_version=True,
    )
