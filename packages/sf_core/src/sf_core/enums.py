"""Fixed vocabularies (design doc 07)."""

from enum import StrEnum


class Stage(StrEnum):
    DEFINE = "define"
    DESIGN = "design"
    BUILD = "build"
    SHIP = "ship"


class WorkItemType(StrEnum):
    NEW_PROJECT = "new_project"
    FEATURE = "feature"
    BUG = "bug"
    HOTFIX = "hotfix"


class WorkItemState(StrEnum):
    DRAFT = "draft"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    DELIVERED = "delivered"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class StageRunState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    CHECKING = "checking"
    AI_REVIEW = "ai_review"
    AWAITING_HUMAN = "awaiting_human"
    REWORK = "rework"
    ESCALATED = "escalated"
    FAILED = "failed"
    PASSED = "passed"
    REROUTED = "rerouted"
    STOPPED = "stopped"


class GateMode(StrEnum):
    HUMAN_APPROVAL = "human_approval"
    HUMAN_ON_EXCEPTION = "human_on_exception"
    AUTOMATED = "automated"


class HumanAction(StrEnum):
    APPROVE = "approve"
    REQUEST_CHANGES = "request_changes"
    REJECT = "reject"
    REROUTE = "reroute"
    TAKE_OVER = "take_over"
    DECIDE = "decide"


class Severity(StrEnum):
    BLOCKING = "blocking"
    NON_BLOCKING = "non_blocking"


class Undo(StrEnum):
    EASY = "easy"
    HARD = "hard"


class ChoiceArea(StrEnum):
    """What a choice touches. Everything except INTERNAL is hard to undo."""

    INTERNAL = "internal"
    STORED_DATA = "stored_data"
    PUBLIC_CONTRACT = "public_contract"
    SECURITY = "security"
    NEW_DEPENDENCY = "new_dependency"
    INFRASTRUCTURE = "infrastructure"
    COST = "cost"
    TEST_SETUP = "test_setup"  # code that can change how the tests run
    UNCLEAR = "unclear"


class Risk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class PolicyProfile(StrEnum):
    TEAM = "team"
    SOLO = "solo"


class ModelTier(StrEnum):
    DEEP = "deep"
    BALANCED = "balanced"
    FAST = "fast"
