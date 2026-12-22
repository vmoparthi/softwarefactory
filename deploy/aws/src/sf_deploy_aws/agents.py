"""The agents in AgentCore Runtime, allowed to do only what they need."""

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from aws_cdk import CfnOutput, Duration, Stack
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_iam as iam
from constructs import Construct
from sf_providers_agentcore.runtime import SETTINGS
from sf_providers_agentcore.settings import ModelSettings

REPO = Path(__file__).resolve().parents[4]


class AgentsStack(Stack):
    def __init__(
        self, scope: Construct, name: str, settings: ModelSettings, **options: Any
    ) -> None:
        super().__init__(scope, name, **options)
        runtime = agentcore.Runtime(
            self,
            "Agents",
            description="Software Factory agents",
            agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_asset(
                str(REPO), file="services/agent_runtime/Dockerfile"
            ),
            environment_variables={SETTINGS: settings.model_dump_json()},
            # A forgotten session stops costing money soon.
            lifecycle_configuration=agentcore.LifecycleConfiguration(
                idle_runtime_session_timeout=Duration.minutes(5), max_lifetime=Duration.hours(1)
            ),
        )
        ids = {choice.id for choice in settings.models.values()}
        for statement in model_access(self, sorted(ids)):
            runtime.add_to_role_policy(statement)
        # CDK allows this by default. It gives a token for any user id, and we don't use it.
        runtime.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.DENY,
                actions=["bedrock-agentcore:GetWorkloadAccessTokenForUserId"],
                resources=["*"],
            )
        )
        CfnOutput(self, "AgentsArn", value=runtime.agent_runtime_arn)


def model_access(stack: Stack, ids: Iterable[str]) -> list[iam.PolicyStatement]:
    """Only the chosen models. An inference profile sends a request on to models in several
    Regions, so those are allowed too, but only through that profile."""
    prefix = f"arn:{stack.partition}:bedrock"
    direct: list[str] = []
    profiles: list[str] = []
    for model in ids:
        if model.startswith("arn:"):
            direct.append(model)
            if "inference-profile/" in model:
                profiles.append(model)
        else:  # the id doesn't say whether it is a model or a profile
            profile = f"{prefix}:{stack.region}:{stack.account}:inference-profile/{model}"
            direct += [f"{prefix}:{stack.region}::foundation-model/{model}", profile]
            profiles.append(profile)
    statements = [iam.PolicyStatement(actions=["bedrock:InvokeModel"], resources=direct)]
    if profiles:
        statements.append(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=[f"{prefix}:*::foundation-model/*"],
                conditions={"StringEquals": {"bedrock:InferenceProfileArn": profiles}},
            )
        )
    return statements
