"""What `cdk` runs. It only writes a template; `cdk deploy` creates things in AWS."""

import os
import sys

from aws_cdk import App, Environment
from sf_providers_agentcore.settings import load_settings

from sf_deploy_aws.agents import REPO, AgentsStack


def main() -> None:
    try:
        settings = load_settings(REPO / "models.yaml")
    except ValueError as error:
        sys.exit(str(error))
    if settings.region is None:
        sys.exit("Set `region` in models.yaml: the agents are deployed there")
    app = App()
    AgentsStack(
        app,
        "SoftwareFactoryAgents",
        settings,
        env=Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=settings.region),
        description="Software Factory: the agents in AgentCore Runtime",
    )
    app.synth()


if __name__ == "__main__":
    main()
