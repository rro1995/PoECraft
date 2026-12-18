"""Persistent manual crafting session state (explicit dataclass schema + JSON persistence)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.math_engine import StoppingRuleAssessment, evaluate_stopping_rules

VALID_STEP_OUTCOMES = frozenset({"hit", "miss", "partial", "aborted"})


@dataclass
class PriceRecord:
    name: str
    chaos_value: float
    source: str
    fetched_at: str


@dataclass
class CraftStepLog:
    step_index: int
    method: str
    outcome: str
    cost_chaos: float
    notes: str
    timestamp: str


@dataclass
class CraftSession:
    session_id: str
    league: str
    item_class: str
    base_name: str
    item_level: int
    plan_name: str
    budget_chaos: float | None
    expected_final_value_chaos: float | None
    current_stage: int = 1
    accumulated_cost_chaos: float = 0.0
    status: str = "in_progress"
    prices_used: list[PriceRecord] = field(default_factory=list)
    history: list[CraftStepLog] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CraftSession:
        return cls(
            session_id=str(data["session_id"]),
            league=str(data["league"]),
            item_class=str(data["item_class"]),
            base_name=str(data["base_name"]),
            item_level=int(data["item_level"]),
            plan_name=str(data["plan_name"]),
            budget_chaos=float(data["budget_chaos"]) if data.get("budget_chaos") is not None else None,
            expected_final_value_chaos=(
                float(data["expected_final_value_chaos"])
                if data.get("expected_final_value_chaos") is not None
                else None
            ),
            current_stage=int(data.get("current_stage", 1)),
            accumulated_cost_chaos=float(data.get("accumulated_cost_chaos", 0.0)),
            status=str(data.get("status", "in_progress")),
            prices_used=[PriceRecord(**p) for p in (data.get("prices_used") or [])],
            history=[CraftStepLog(**h) for h in (data.get("history") or [])],
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )


def record_step_result(
    session: CraftSession,
    *,
    method: str,
    outcome: str,
    cost_chaos: float,
    notes: str = "",
    remaining_success_within_budget_pct: float | None = None,
    next_action_irreversible: bool = False,
) -> StoppingRuleAssessment:
    """Validate and record a manual crafting step result, updating accumulated cost and stage."""
    norm_outcome = outcome.strip().lower()
    if norm_outcome not in VALID_STEP_OUTCOMES:
        raise ValueError(f"Outcome inválido: {outcome!r}. Use um de {sorted(VALID_STEP_OUTCOMES)}.")
    if cost_chaos < 0:
        raise ValueError(f"Custo não pode ser negativo: {cost_chaos}")

    now = datetime.now(UTC).isoformat(timespec="seconds")
    log_entry = CraftStepLog(
        step_index=session.current_stage,
        method=method.strip(),
        outcome=norm_outcome,
        cost_chaos=round(float(cost_chaos), 2),
        notes=notes.strip(),
        timestamp=now,
    )
    session.history.append(log_entry)
    session.accumulated_cost_chaos = round(session.accumulated_cost_chaos + cost_chaos, 2)
    session.updated_at = now

    if norm_outcome == "hit":
        session.current_stage += 1
    elif norm_outcome == "aborted":
        session.status = "aborted"

    assessment = evaluate_stopping_rules(
        spent_chaos=session.accumulated_cost_chaos,
        expected_final_item_value_chaos=session.expected_final_value_chaos,
        success_within_budget_pct=remaining_success_within_budget_pct,
        next_action_irreversible=next_action_irreversible,
    )
    if assessment.should_stop_and_resell:
        session.status = "stop_recommended"
    return assessment


def save_session(session: CraftSession, sessions_dir: Path | str = Path("data/sessions")) -> Path:
    """Persist a CraftSession to JSON."""
    directory = Path(sessions_dir)
    directory.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in session.session_id)
    target = directory / f"{safe_id}.json"
    with target.open("w", encoding="utf-8") as fh:
        json.dump(session.to_dict(), fh, indent=2, ensure_ascii=False)
    return target


def load_session(path: Path | str) -> CraftSession:
    """Load a CraftSession from a JSON file."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as fh:
        data: dict[str, Any] = json.load(fh)
    return CraftSession.from_dict(data)
