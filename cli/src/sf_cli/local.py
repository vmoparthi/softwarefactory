"""Runs the pipeline in this process, with everything stored in one folder."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
from threading import Event
from typing import Any

from aws_durable_execution_sdk_python_testing.runner import DurableFunctionTestRunner
from opentelemetry.sdk.trace.export import SpanExporter
from sf_agents import StageTeam
from sf_core.enums import PolicyProfile
from sf_core.gates import HumanResponse
from sf_core.work import WorkItem
from sf_core_sdk.interfaces import ModelProvider, Sandbox
from sf_core_sdk.telemetry import SCOPE, create_tracer_provider
from sf_gate_engine import GatePolicy
from sf_orchestrator import ReviewRequest, Services, StartEvent, create_handler
from sf_providers_local.model import FakeModel
from sf_providers_local.stores import SqliteStore
from sf_providers_local.traces import FileExporter
from sf_providers_local.workspace import LocalGitWorkspace

TRACES = "traces.jsonl"

type Answer = Callable[[ReviewRequest], HumanResponse]


class Stopped(Exception):
    """The run was told to stop before it finished."""


class QueueDesk:
    """Hands review requests from the pipeline's thread to the one talking to the person."""

    def __init__(self) -> None:
        self.requests: Queue[ReviewRequest] = Queue()

    def open(self, request: ReviewRequest) -> None:
        self.requests.put(request)


class LocalFactory:
    def __init__(
        self,
        folder: Path,
        models: ModelProvider,
        policy: GatePolicy,
        sandbox: Sandbox,
        profile: PolicyProfile = PolicyProfile.SOLO,
        remote_traces: SpanExporter | None = None,
    ) -> None:
        if not sandbox.isolated and not isinstance(models, FakeModel):
            raise ValueError("A real model needs a sandbox, because its code could do anything")
        folder.mkdir(parents=True, exist_ok=True)
        self.store = SqliteStore(folder / "factory.db")
        self.repo = folder / "project"
        self.desk = QueueDesk()
        workspace = LocalGitWorkspace(self.repo, sandbox)
        self._tracing = create_tracer_provider(FileExporter(folder / TRACES), remote_traces)
        self.services = Services(
            records=self.store,
            ledger=self.store,
            artifacts=self.store,
            workspace=workspace,
            team=StageTeam(models, workspace, self._tracing.get_tracer(SCOPE)),
            desk=self.desk,
            policy=policy,
            profile=profile,
            tracer_provider=self._tracing,
        )

    def run(self, item: WorkItem, answer: Answer, timeout: int = 7 * 24 * 3600) -> WorkItem:
        """Run one Work Item to the end, asking `answer` each time a person is needed."""
        self.store.create_work_item(item)
        return self.resume(item, answer, timeout)

    def resume(
        self,
        item: WorkItem,
        answer: Answer,
        timeout: int = 7 * 24 * 3600,
        stop: Event | None = None,
    ) -> WorkItem:
        """Run a stored Work Item from the first stage. It keeps what people decided before.

        Raises Stopped soon after `stop` is set.
        """
        try:
            return self._run(item, answer, timeout, stop or Event())
        finally:
            self._tracing.force_flush()

    def _run(self, item: WorkItem, answer: Answer, timeout: int, stop: Event) -> WorkItem:
        event = StartEvent(org_id=item.org_id, work_item_id=item.id).model_dump_json()
        handler: Any = create_handler(self.services)
        with (
            ThreadPoolExecutor(max_workers=1) as waiter,
            DurableFunctionTestRunner(handler) as runner,
        ):
            arn = runner.run_async(input=event, execution_name=item.id, execution_timeout=timeout)
            # Wait only once: the runner forgets an execution after a wait that timed out.
            finished = waiter.submit(runner.wait_for_result, arn, timeout)
            while not finished.done():
                if stop.is_set():
                    raise Stopped
                try:
                    request = self.desk.requests.get(timeout=0.05)
                except Empty:
                    continue
                response = answer(request)
                runner.send_callback_success(
                    request.callback_id, response.model_dump_json().encode()
                )
            result = finished.result()
        if result.error is not None:
            raise RuntimeError(f"The pipeline failed: {result.error.message}")
        return self.store.get_work_item(item.org_id, item.id)
