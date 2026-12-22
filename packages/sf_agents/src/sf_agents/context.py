"""Builds the user prompt. Everything variable goes in as escaped JSON (threat T1)."""

import json
from collections.abc import Sequence

from pydantic import ValidationError
from sf_core.artifacts import ArtifactContent
from sf_core.work import StageInput, StageOutput


def data_block(name: str, value: object) -> str:
    """JSON between tags. Escaping < and > means the content can't close or open a block."""
    text = json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<{name}>\n{text}\n</{name}>"


def work_prompt(given: StageInput, made: Sequence[ArtifactContent]) -> str:
    """Context for a working agent. `made` holds results of earlier steps in this stage."""
    blocks = _shared_blocks(given)
    blocks += [data_block("artifact", a.model_dump(mode="json")) for a in made]
    if given.previous:
        previous = [a.model_dump(mode="json") for a in given.previous]
        blocks.append(data_block("previous_try", previous))
    if given.findings:
        blocks.append(data_block("findings", [f.model_dump(mode="json") for f in given.findings]))
    return "\n\n".join([*blocks, "Do your task now."])


def review_prompt(given: StageInput, output: StageOutput) -> str:
    """Context for the reviewer: the work, and the agent's choices marked as claims."""
    work = data_block("under_review", [a.model_dump(mode="json") for a in output.artifacts])
    choices = data_block("claimed_choices", [c.model_dump(mode="json") for c in output.choices])
    return "\n\n".join([*_shared_blocks(given), work, choices, "Review it now."])


def repair_prompt(prompt: str, reply: dict[str, object], error: ValidationError) -> str:
    """The same prompt again, plus the bad reply and what was wrong with it."""
    return "\n\n".join(
        [
            prompt,
            data_block("invalid_reply", reply),
            data_block("validation_errors", describe(error)),
            "Your last reply was invalid. Send the whole reply again with these errors fixed.",
        ]
    )


def describe(error: ValidationError) -> list[str]:
    """One line per problem, without the rejected values, so it is safe to log."""
    return [
        f"{'.'.join(str(part) for part in e['loc']) or 'reply'}: {e['msg']}"
        for e in error.errors(include_url=False, include_input=False, include_context=False)
    ]


def _shared_blocks(given: StageInput) -> list[str]:
    """Parts that stay the same between tries come first, which helps prompt caching."""
    item = given.work_item.model_dump(mode="json", include={"type", "title", "intent"})
    blocks = [data_block("work_item", item)]
    blocks += [data_block("artifact", a.model_dump(mode="json")) for a in given.upstream]
    if given.decisions:
        # No decided_by: the model doesn't need to know who the person is.
        fields = {"question", "chosen", "alternatives", "by_person"}
        rules = [d.model_dump(mode="json", include=fields) for d in given.decisions]
        blocks.append(data_block("decisions", rules))
    return blocks
