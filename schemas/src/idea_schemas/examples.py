"""Canonical example instances.

They are exported to ``schemas/examples/*.json`` for UI mocks (MSW) and service tests, and
they double as executable documentation. The verdict request and verdict reproduce the
worked example in brief section 5.4 exactly.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from pydantic import HttpUrl

from .api.gateway import (
    ApprovalPrompt,
    ClarifyingQuestion,
    CompareResponse,
    CompareRow,
    CompareSide,
    DiscoveredIdea,
    DiscoverResult,
    EventType,
    Run,
    RunEvent,
    RunKind,
    RunStatus,
)
from .cards import IdeaCard
from .common import (
    Compute,
    Dimension,
    Gate,
    GateStatus,
    Goal,
    Source,
    Stability,
    VerdictLabel,
)
from .evidence import EvidenceItem
from .profile import StudentProfile
from .scores import DimensionScore
from .trace import TraceKind, TraceRecord
from .verdict import (
    GateInputs,
    GateResult,
    Sensitivity,
    SensitivityRun,
    Thresholds,
    Verdict,
    VerdictRequest,
    VerdictVersions,
    WhatWouldMakeGo,
)

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

PORTFOLIO_WEIGHTS = {
    Dimension.DEMAND_PAIN: 15.0,
    Dimension.COMPETITION: 15.0,
    Dimension.DIFFERENTIATION: 15.0,
    Dimension.FEASIBILITY: 25.0,
    Dimension.RISK: 10.0,
    Dimension.LEARNING: 20.0,
}

CARD = IdeaCard(
    id="card_8f21",
    name="ExampleApp",
    summary="Turns lecture recordings into searchable flashcards",
    problem="Students lose time re-watching lectures to find one explanation",
    customer="University students",
    niche_tags=["edtech", "study-tools"],
    stage="launched",
    funding_usd=None,
    source=Source.HACKERNEWS,
    url=HttpUrl("https://news.ycombinator.com/item?id=1"),
    published_at=date(2026, 3, 2),
    fetched_at=T0,
    text="ExampleApp turns lecture recordings into flashcards. Users say export is slow.",
)

EVIDENCE = [
    EvidenceItem(
        evidence_id="card_8f21#c2",
        card_id="card_8f21",
        quote="Export is slow",
        source=Source.HACKERNEWS,
        url=HttpUrl("https://news.ycombinator.com/item?id=1"),
        retrieved_at=T0,
        relevance=0.91,
    ),
    EvidenceItem(
        evidence_id="card_77a1#c0",
        card_id="card_77a1",
        quote="I would pay for flashcards generated from my own lectures",
        source=Source.REDDIT,
        url=HttpUrl("https://www.reddit.com/r/college/comments/abc"),
        retrieved_at=T0,
        relevance=0.84,
    ),
    EvidenceItem(
        evidence_id="card_3c09#c1",
        card_id="card_3c09",
        quote="Open-source lecture transcription toolkit, 2k stars",
        source=Source.GITHUB,
        url=HttpUrl("https://github.com/example/lecture-tools"),
        retrieved_at=T0,
        relevance=0.77,
    ),
]

PROFILE = StudentProfile(
    user_id="u_12",
    skills=["python", "react"],
    hours_per_week=10,
    weeks_available=12,
    team_size=2,
    compute=Compute.LAPTOP,
    goal=Goal.PORTFOLIO,
    interests=["education"],
    profile_version=1,
)

_SCORES_54 = {
    Dimension.DEMAND_PAIN: (3.5, 0.7),
    Dimension.COMPETITION: (2.0, 0.6),
    Dimension.DIFFERENTIATION: (3.0, 0.65),
    Dimension.FEASIBILITY: (4.0, 0.8),
    Dimension.RISK: (3.5, 0.75),
    Dimension.LEARNING: (4.5, 0.85),
}

SCORES = [
    DimensionScore(
        dimension=dim,
        score=score,
        confidence=conf,
        evidence_ids=["card_8f21#c2", "card_77a1#c0"],
        features={"n_sources": 3, "n_platforms": 3},
        reason=f"Example reason for {dim.value}, citing card_8f21#c2",
        rubric_version=f"{dim.value}@v1",
        model="scorer-lora@v1",
    )
    for dim, (score, conf) in _SCORES_54.items()
]

VERDICT_REQUEST = VerdictRequest(
    idea_id="idea_5",
    version=1,
    run_id="run_90",
    profile=PROFILE,
    scores=SCORES,
    gate_inputs=GateInputs(
        n_sources=3,
        n_platforms=3,
        estimated_build_hours=160,
        risk_blockers=[],
        duplicate_of=None,
    ),
)
"""Brief 5.4: portfolio goal, all gates pass (160 h needed <= 240 h available)."""

_ALL_PASS = {g: GateResult(status=GateStatus.PASS) for g in Gate}

VERDICT = Verdict(
    idea_id="idea_5",
    version=1,
    run_id="run_90",
    verdict=VerdictLabel.GO,
    stability=Stability.BORDERLINE,
    score=70.5,
    confidence=0.6875,  # 0.7 * mean(0.7, 0.6, 0.65, 0.8, 0.75, 0.85) + 0.3 * min(1, 3/5)
    gates=_ALL_PASS,
    weights=PORTFOLIO_WEIGHTS,
    thresholds=Thresholds(),
    scores=SCORES,
    weakest_dimension=Dimension.COMPETITION,
    what_would_make_go=[
        WhatWouldMakeGo(
            change="Raise competition from 2.0 to 3.0, e.g. narrow to a less crowded segment",
            dimension=Dimension.COMPETITION,
            from_score=2.0,
            to_score=3.0,
            new_score=73.5,
            new_verdict=VerdictLabel.GO,
            new_stability=Stability.STABLE,
        )
    ],
    sensitivity=Sensitivity(
        runs=14,
        flipped=4,
        flips=[
            SensitivityRun(
                description="competition weight 15 -> 18",
                new_score=69.42,
                new_verdict=VerdictLabel.PIVOT,
            ),
            SensitivityRun(
                description="feasibility weight 25 -> 20",
                new_score=69.87,
                new_verdict=VerdictLabel.PIVOT,
            ),
            SensitivityRun(
                description="learning weight 20 -> 16",
                new_score=69.53,
                new_verdict=VerdictLabel.PIVOT,
            ),
            SensitivityRun(
                description="competition score 2.0 -> 1.0 (least confident)",
                new_score=67.5,
                new_verdict=VerdictLabel.PIVOT,
            ),
        ],
    ),
    reasons=[
        "All four gates pass",
        "Weighted score 70.5 >= T_go 70 and no score below floor 1.5",
        "Confidence 0.69 >= 0.5",
        "Sensitivity: 4 of 14 runs flip the verdict -> BORDERLINE",
    ],
    versions=VerdictVersions(
        engine="m11@v1",
        rubrics="r1",
        profile_weights="portfolio",
        config="verdict_config@v1",
    ),
)
"""Expected M11 output for :data:`VERDICT_REQUEST` (brief 5.4: "GO, BORDERLINE").

Score, confidence and all 14 sensitivity runs are computed exactly (weights +/-20% shared
in proportion; least confident score, competition at 0.6, moved +/-1). M11's tests should
reproduce every number here. The what-if wording is illustrative."""

VERDICT_INSUFFICIENT = Verdict(
    idea_id="idea_6",
    version=1,
    run_id="run_91",
    verdict=VerdictLabel.INSUFFICIENT_EVIDENCE,
    stability=None,
    score=None,
    confidence=0.31,
    gates={
        Gate.EVIDENCE: GateResult(
            status=GateStatus.FAIL,
            detail="Found 1 source on 1 platform; need 3 sources on 2 platforms",
        ),
        Gate.FEASIBILITY: GateResult(status=GateStatus.PASS),
        Gate.RISK: GateResult(status=GateStatus.PASS),
        Gate.DUPLICATE: GateResult(status=GateStatus.PASS),
    },
    deciding_gate=Gate.EVIDENCE,
    weights=PORTFOLIO_WEIGHTS,
    thresholds=Thresholds(),
    scores=SCORES,
    missing=[
        "2 more independent sources",
        "evidence from a second platform (only hackernews found)",
    ],
    reasons=["Evidence gate failed: 1 source on 1 platform"],
    versions=VERDICT.versions,
)

QUESTION = ClarifyingQuestion(
    question_id="q_1",
    text="Will students upload their own recordings, or should the app fetch them from the LMS?",
    affects=[Dimension.RISK, Dimension.FEASIBILITY],
    options=["Upload their own", "Fetch from LMS"],
)

APPROVAL = ApprovalPrompt(
    approval_id="ap_1",
    action="Deep search: 40 more pages from GitHub and Hacker News",
    estimated_cost_usd=0.12,
    spent_usd=0.09,
    budget_usd=0.15,
    message="This step would take the run to $0.21, over the $0.15 budget. Continue?",
)

DISCOVERED = DiscoveredIdea(
    rank=1,
    idea_id="idea_5",
    title="Lecture-to-flashcards for one course",
    one_liner="Flashcards generated from your own lecture recordings, with fast export",
    niche="edtech / study-tools",
    gap_evidence_ids=["card_8f21#c2"],
    reason="Users of the closest product complain export is slow",
    verdict=VERDICT,
)

DISCOVER_RESULT = DiscoverResult(
    ideas=[DISCOVERED],
    dropped=["Generic AI tutor: Skeptic cited 12 funded competitors (card_aa10#c0)"],
)

RUN_DONE = Run(
    run_id="run_90",
    kind=RunKind.VALIDATE,
    status=RunStatus.DONE,
    idea_id="idea_5",
    version=1,
    created_at=T0,
    updated_at=T0,
    spent_usd=0.09,
    budget_usd=0.15,
    verdict=VERDICT,
)

EVENTS = [
    RunEvent(
        run_id="run_90",
        seq=0,
        type=EventType.RUN_STARTED,
        ts=T0,
        budget_usd=0.15,
        status=RunStatus.RUNNING,
        message="Validate started",
    ),
    RunEvent(
        run_id="run_90",
        seq=1,
        type=EventType.AGENT_STARTED,
        ts=T0,
        agent="evidence",
        message="Retrieving evidence",
    ),
    RunEvent(
        run_id="run_90",
        seq=2,
        type=EventType.TOOL_CALL,
        ts=T0,
        agent="evidence",
        tool="search_kb",
        message="search_kb('lecture flashcards')",
        step_cost_usd=0.0,
        spent_usd=0.0,
    ),
    RunEvent(
        run_id="run_90",
        seq=3,
        type=EventType.LLM_CALL,
        ts=T0,
        agent="demand_scorer",
        message="Scoring demand_pain",
        step_cost_usd=0.0004,
        spent_usd=0.0004,
    ),
    RunEvent(
        run_id="run_90",
        seq=4,
        type=EventType.QUESTION,
        ts=T0,
        agent="orchestrator",
        question=QUESTION,
        status=RunStatus.WAITING_FOR_ANSWER,
        spent_usd=0.0004,
    ),
    RunEvent(
        run_id="run_90",
        seq=5,
        type=EventType.APPROVAL_REQUIRED,
        ts=T0,
        agent="orchestrator",
        approval=APPROVAL,
        status=RunStatus.WAITING_FOR_APPROVAL,
        spent_usd=0.09,
    ),
    RunEvent(
        run_id="run_90",
        seq=6,
        type=EventType.VERDICT,
        ts=T0,
        agent="verdict_engine",
        verdict=VERDICT,
        spent_usd=0.09,
    ),
    RunEvent(
        run_id="run_90",
        seq=7,
        type=EventType.RUN_FINISHED,
        ts=T0,
        status=RunStatus.DONE,
        spent_usd=0.09,
    ),
]

COMPARE = CompareResponse(
    a=CompareSide(
        idea_id="idea_5",
        version=1,
        title="Lecture flashcards v1",
        verdict=VerdictLabel.GO,
        score=70.5,
    ),
    b=CompareSide(
        idea_id="idea_5",
        version=2,
        title="Lecture flashcards v2",
        verdict=VerdictLabel.GO,
        score=73.5,
    ),
    rows=[
        CompareRow(
            dimension=s.dimension,
            a_score=s.score,
            b_score=3.0 if s.dimension is Dimension.COMPETITION else s.score,
            a_confidence=s.confidence,
            b_confidence=s.confidence,
        )
        for s in SCORES
    ],
)

TRACE = TraceRecord(
    run_id="run_90",
    step_id=12,
    parent_step=9,
    agent="competition_scorer",
    kind=TraceKind.TOOL_CALL,
    tool="search_kb",
    input="competitors for lecture flashcards",
    output="5 evidence items",
    tokens_in=812,
    tokens_out=140,
    cost_usd=0.0004,
    latency_ms=930,
    model="scorer-lora@v1",
    ts=T0,
)

ALL = {
    "idea_card": CARD,
    "evidence_items": EVIDENCE,
    "student_profile": PROFILE,
    "dimension_scores": SCORES,
    "verdict_request_5_4": VERDICT_REQUEST,
    "verdict_5_4": VERDICT,
    "verdict_insufficient_evidence": VERDICT_INSUFFICIENT,
    "run_done": RUN_DONE,
    "run_events": EVENTS,
    "discover_result": DISCOVER_RESULT,
    "compare": COMPARE,
    "trace_record": TRACE,
}
"""Name -> example. Exported to ``schemas/examples/<name>.json``."""
