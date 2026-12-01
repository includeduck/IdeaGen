"""IdeaGen shared contracts.

Every module validates its inputs and outputs against these models. Import from here::

    from idea_schemas import DimensionScore, Verdict, VerdictRequest, load_verdict_config
"""

from .cards import CardSource, IdeaCard
from .common import (
    FLOOR_DIMENSIONS,
    SCHEMA_VERSION,
    Compute,
    Contract,
    Dimension,
    Gate,
    GateStatus,
    Goal,
    IdeaOrigin,
    Source,
    Stability,
    VerdictLabel,
)
from .config import load_verdict_config
from .evidence import EvidenceItem
from .finetune import ChatMessage, Role, TrainingExample
from .profile import StudentProfile
from .rubric import Rubric, RubricExample
from .scores import DimensionScore
from .trace import TraceKind, TraceRecord
from .verdict import (
    AcceptedObjection,
    ChallengeConfig,
    ConfidenceConfig,
    GateConfig,
    GateInputs,
    GateResult,
    ScoreChange,
    Sensitivity,
    SensitivityConfig,
    SensitivityRun,
    Thresholds,
    Verdict,
    VerdictConfig,
    VerdictRequest,
    VerdictVersions,
    Weights,
    WhatIfConfig,
    WhatIfRequest,
    WhatWouldMakeGo,
    check_weights,
)

__all__ = [
    "FLOOR_DIMENSIONS",
    "SCHEMA_VERSION",
    "AcceptedObjection",
    "CardSource",
    "ChallengeConfig",
    "ChatMessage",
    "Compute",
    "ConfidenceConfig",
    "Contract",
    "Dimension",
    "DimensionScore",
    "EvidenceItem",
    "Gate",
    "GateConfig",
    "GateInputs",
    "GateResult",
    "GateStatus",
    "Goal",
    "IdeaCard",
    "IdeaOrigin",
    "Role",
    "Rubric",
    "RubricExample",
    "ScoreChange",
    "Sensitivity",
    "SensitivityConfig",
    "SensitivityRun",
    "Source",
    "Stability",
    "StudentProfile",
    "Thresholds",
    "TraceKind",
    "TraceRecord",
    "TrainingExample",
    "Verdict",
    "VerdictConfig",
    "VerdictLabel",
    "VerdictRequest",
    "VerdictVersions",
    "Weights",
    "WhatIfConfig",
    "WhatIfRequest",
    "WhatWouldMakeGo",
    "check_weights",
    "load_verdict_config",
]
