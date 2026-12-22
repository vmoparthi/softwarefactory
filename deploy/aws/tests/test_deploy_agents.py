"""The template that CDK makes. Nothing here talks to AWS."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from sf_providers_agentcore.settings import ModelSettings

if shutil.which("node") is None:
    pytest.skip("CDK needs Node.js", allow_module_level=True)

from aws_cdk import App, Environment
from sf_deploy_aws.agents import AgentsStack

ACCOUNT = "111122223333"
PROFILE = f"arn:aws:bedrock:us-east-1:{ACCOUNT}:application-inference-profile/team"
SETTINGS = ModelSettings.model_validate(
    {
        "provider": "bedrock",
        "region": "us-east-1",
        "models": {"fast": "one.model-a", "balanced": "eu.one.model-a", "deep": PROFILE},
    }
)


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    out = tmp_path_factory.mktemp("cdk")
    app = App(outdir=str(out))
    AgentsStack(app, "T", SETTINGS, env=Environment(account=ACCOUNT, region="us-east-1"))
    template: dict[str, Any] = app.synth().get_stack_by_name("T").template
    return template, next(out.glob("asset.*"))


def statements(template: dict[str, Any]) -> list[dict[str, Any]]:
    policies = [r for r in template["Resources"].values() if r["Type"] == "AWS::IAM::Policy"]
    return [s for p in policies for s in p["Properties"]["PolicyDocument"]["Statement"]]


def actions(statement: dict[str, Any]) -> list[str]:
    found = statement["Action"]
    return [found] if isinstance(found, str) else found


def test_it_makes_one_runtime_and_nothing_that_costs_money_while_idle(made: Any) -> None:
    kinds = sorted(r["Type"] for r in made[0]["Resources"].values())
    assert kinds == ["AWS::BedrockAgentCore::Runtime", "AWS::IAM::Policy", "AWS::IAM::Role"]


def test_the_runtime(made: Any) -> None:
    runtime = next(
        r["Properties"] for r in made[0]["Resources"].values() if r["Type"].endswith("::Runtime")
    )
    assert "AuthorizerConfiguration" not in runtime  # so callers must sign with IAM
    assert runtime["LifecycleConfiguration"] == {
        "IdleRuntimeSessionTimeout": 300,
        "MaxLifetime": 3600,
    }
    sent = runtime["EnvironmentVariables"]["SF_MODEL_SETTINGS"]
    assert ModelSettings.model_validate_json(sent) == SETTINGS


def test_only_the_chosen_models_are_allowed(made: Any) -> None:
    bedrock = [s for s in statements(made[0]) if "bedrock:InvokeModel" in actions(s)]
    direct, routed = bedrock
    text = json.dumps(direct["Resource"])
    assert "*" not in text
    for name in ("foundation-model/one.model-a", "inference-profile/eu.one.model-a", PROFILE):
        assert name in text
    through = json.dumps(routed["Condition"]["StringEquals"]["bedrock:InferenceProfileArn"])
    assert PROFILE in through
    assert "inference-profile/eu.one.model-a" in through


def test_no_statement_allows_too_much(made: Any) -> None:
    for statement in statements(made[0]):
        assert all("*" not in action for action in actions(statement))
        if statement["Resource"] == "*" and statement["Effect"] == "Allow":
            services = {action.split(":")[0] for action in actions(statement)}
            # AWS has no smaller resource for these.
            assert services <= {"xray", "cloudwatch", "ecr"}
    denied = [a for s in statements(made[0]) if s["Effect"] == "Deny" for a in actions(s)]
    assert denied == ["bedrock-agentcore:GetWorkloadAccessTokenForUserId"]


def test_the_image_gets_code_only(made: Any) -> None:
    files = [p.relative_to(made[1]) for p in made[1].rglob("*") if p.is_file()]
    assert Path("services/agent_runtime/Dockerfile") in files
    assert {p.parts[0] for p in files} <= {
        ".dockerignore",
        "pyproject.toml",
        "uv.lock",
        "packages",
        "services",
        "cli",
        "deploy",
    }
    assert not [
        p
        for p in files
        if "tests" in p.parts
        or p.name.startswith(".env")
        or p.suffix == ".key"
        or p.name == "models.yaml"
    ]
