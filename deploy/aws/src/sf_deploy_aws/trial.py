"""Gives the deployed agents one idea and shows what they make: requirements, then a design.

This calls real models, which costs money.
"""

import argparse
import sys
import time

from sf_core.artifacts import ArtifactContent
from sf_core.enums import Stage, WorkItemType
from sf_core.work import StageInput, WorkItem
from sf_core_sdk.interfaces import ModelFailed
from sf_providers_agentcore.runtime import RemoteAgents, create_client


def run(agents: RemoteAgents, idea: str) -> None:
    item = WorkItem(
        org_id="trial",
        project_id="trial",
        type=WorkItemType.FEATURE,
        title=idea[:80],
        intent=idea,
        requested_by="trial",
    )
    print(f"Work Item {item.id} (the session id in the traces)")
    made: list[ArtifactContent] = []
    for stage in (Stage.DEFINE, Stage.DESIGN):
        started = time.monotonic()
        output = agents.work(StageInput(work_item=item, stage=stage, attempt=1, upstream=made))
        print(f"\n{stage.value}: {output.agent}, {time.monotonic() - started:.0f} s")
        for artifact in output.artifacts:
            print(artifact.model_dump_json(indent=2))
        if output.question is not None:
            print(f"Stopped with a question: {output.question.model_dump_json(indent=2)}")
            return
        made = [*made, *output.artifacts]


def main() -> None:
    parser = argparse.ArgumentParser(prog="sf_deploy_aws.trial", description=__doc__)
    parser.add_argument("arn", help="AgentsArn, which `cdk deploy` prints at the end")
    parser.add_argument("idea", help="what to build, in a sentence or two")
    given = parser.parse_args()
    parts = given.arn.split(":")
    if len(parts) < 6 or parts[2] != "bedrock-agentcore":
        parser.error("that isn't the ARN of an AgentCore runtime")
    try:
        run(RemoteAgents(given.arn, create_client(parts[3])), given.idea)
    except ModelFailed as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
