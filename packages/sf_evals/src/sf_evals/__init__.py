"""Evals: test cases that show whether a prompt or model makes the agents better or worse."""

from sf_evals.cases import Case, Expect, Words, load_cases
from sf_evals.report import Change, Report, compare, pass_rates
from sf_evals.run import CaseResult, Status, run_cases

__all__ = [
    "Case",
    "CaseResult",
    "Change",
    "Expect",
    "Report",
    "Status",
    "Words",
    "compare",
    "load_cases",
    "pass_rates",
    "run_cases",
]
