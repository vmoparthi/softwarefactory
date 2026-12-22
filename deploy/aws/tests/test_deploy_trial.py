"""The trial command, with prepared agents."""

from typing import Any

import pytest
from sf_core.enums import Stage
from sf_core.gates import Choice
from sf_core.work import StageInput, StageOutput
from sf_deploy_aws import trial


class Agents:
    def __init__(self, question: Choice | None = None) -> None:
        self.asked: list[StageInput] = []
        self._question = question

    def work(self, given: StageInput) -> StageOutput:
        self.asked.append(given)
        return StageOutput(agent=f"{given.stage.value}@1", question=self._question)


def test_it_runs_both_stages_for_one_work_item(capsys: pytest.CaptureFixture[str]) -> None:
    agents: Any = Agents()
    trial.run(agents, "Count words")
    assert [g.stage for g in agents.asked] == [Stage.DEFINE, Stage.DESIGN]
    assert len({g.work_item.id for g in agents.asked}) == 1
    assert agents.asked[0].work_item.id in capsys.readouterr().out


def test_it_stops_at_a_question(capsys: pytest.CaptureFixture[str]) -> None:
    agents: Any = Agents(Choice(question="Which language?"))
    trial.run(agents, "Count words")
    assert [g.stage for g in agents.asked] == [Stage.DEFINE]
    assert "Which language?" in capsys.readouterr().out


def test_a_wrong_arn_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["trial", "arn:aws:s3:::bucket", "Count words"])
    with pytest.raises(SystemExit):
        trial.main()
