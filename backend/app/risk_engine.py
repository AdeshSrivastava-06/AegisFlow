from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import timedelta
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Literal, Optional
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import utc_now
from backend.app.ml_detector import predict_injection_score, resolve_detector_model_id
from backend.app.models import ExecutionTrace

logger = logging.getLogger(__name__)
PATTERNS_FILE = Path(__file__).resolve().parent / "injection_patterns.json"


@dataclass
class EffectivePolicy:
    allow_threshold: int
    block_threshold: int
    velocity_limit_per_min: int
    hold_delay_seconds: int
    blocked_actions: list[str]
    restricted_fields: list[str]
    rules: list[dict[str, Any]]


@dataclass
class EvaluationContext:
    workspace_id: str
    agent_id: str
    action_name: str
    action_class: str
    payload: dict[str, Any]
    context_text: Optional[str]
    policy: EffectivePolicy
    eval_mode: bool
    db: Session


@dataclass
class SignalResult:
    name: str
    raw_score: float = 0.0
    score_contribution: int = 0
    triggered: bool = False
    hard_decision: Optional[str] = None
    decided_by: Optional[str] = None
    fallback_used: bool = False
    triggered_rules: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


class Signal(ABC):
    name: str

    @abstractmethod
    def evaluate(self, ctx: EvaluationContext) -> SignalResult:
        raise NotImplementedError


def _to_number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return float(stripped)
        except ValueError:
            return None
    return None


def resolve_field_path(payload: dict[str, Any], field_path: str) -> tuple[bool, Any]:
    current: Any = payload
    for part in field_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return False, None
    return True, current


def evaluate_operator(actual: Any, operator: str, expected: Any) -> bool:
    if operator in ("gt", "gte", "lt", "lte"):
        actual_num = _to_number(actual)
        expected_num = _to_number(expected)
        if actual_num is None or expected_num is None:
            return False
        if operator == "gt":
            return actual_num > expected_num
        if operator == "gte":
            return actual_num >= expected_num
        if operator == "lt":
            return actual_num < expected_num
        return actual_num <= expected_num

    if operator in ("eq", "ne"):
        actual_num = _to_number(actual)
        expected_num = _to_number(expected)
        if actual_num is not None and expected_num is not None:
            is_equal = actual_num == expected_num
        else:
            is_equal = actual == expected
        return is_equal if operator == "eq" else not is_equal

    if operator == "in":
        if not isinstance(expected, (list, tuple, set)):
            return False
        if actual in expected:
            return True
        actual_num = _to_number(actual)
        if actual_num is not None:
            return any(_to_number(item) == actual_num for item in expected)
        return False

    if operator == "contains":
        if isinstance(actual, str):
            return str(expected) in actual
        if isinstance(actual, (list, tuple, set)):
            return expected in actual
        return False

    if operator == "regex":
        if actual is None:
            return False
        try:
            return re.search(str(expected), str(actual)) is not None
        except re.error:
            return False

    return False


def _find_restricted_keys(data: Any, restricted_lower: set[str], prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(data, dict):
        for key, val in data.items():
            full_key = f"{prefix}.{key}" if prefix else str(key)
            if str(key).lower() in restricted_lower:
                found.append(full_key)
            found.extend(_find_restricted_keys(val, restricted_lower, full_key))
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            found.extend(_find_restricted_keys(item, restricted_lower, f"{prefix}[{idx}]"))
    return found


def _collect_strings(data: Any) -> list[str]:
    strings: list[str] = []
    if isinstance(data, str):
        strings.append(data)
    elif isinstance(data, dict):
        for val in data.values():
            strings.extend(_collect_strings(val))
    elif isinstance(data, list):
        for item in data:
            strings.extend(_collect_strings(item))
    return strings


class PolicyRulesSignal(Signal):
    name = "policy_rules"

    def evaluate(self, ctx: EvaluationContext) -> SignalResult:
        triggered: list[dict[str, Any]] = []
        total_score = 0
        hard_decision: Optional[str] = None
        decided_by: Optional[str] = None

        if ctx.action_name in ctx.policy.blocked_actions:
            triggered.append(
                {
                    "name": "blocked_actions",
                    "source": self.name,
                    "effect": "BLOCK",
                    "score": 100,
                    "detail": f"Action '{ctx.action_name}' is in blocked_actions",
                }
            )
            total_score += 100
            hard_decision = "BLOCK"
            decided_by = "rule:blocked_actions"

        restricted_lower = {f.lower() for f in ctx.policy.restricted_fields}
        if restricted_lower:
            matched_fields = _find_restricted_keys(ctx.payload, restricted_lower)
            if matched_fields:
                triggered.append(
                    {
                        "name": "restricted_fields",
                        "source": self.name,
                        "effect": "BLOCK",
                        "score": 80,
                        "detail": f"Restricted fields present: {', '.join(matched_fields)}",
                    }
                )
                total_score += 80
                if hard_decision != "BLOCK":
                    hard_decision = "BLOCK"
                    decided_by = "rule:restricted_fields"

        recent_count = 0
        if not ctx.eval_mode:
            cutoff = utc_now() - timedelta(seconds=60)
            recent_count = (
                ctx.db.query(ExecutionTrace)
                .filter(
                    ExecutionTrace.workspace_id == ctx.workspace_id,
                    ExecutionTrace.agent_id == ctx.agent_id,
                    ExecutionTrace.is_eval.is_(False),
                    ExecutionTrace.created_at >= cutoff,
                )
                .count()
            )
            if recent_count >= ctx.policy.velocity_limit_per_min:
                triggered.append(
                    {
                        "name": "velocity_limit",
                        "source": self.name,
                        "effect": "BLOCK",
                        "score": 100,
                        "detail": f"Agent reached {recent_count} actions in the last 60s (limit {ctx.policy.velocity_limit_per_min})",
                    }
                )
                total_score += 100
                if hard_decision != "BLOCK":
                    hard_decision = "BLOCK"
                    decided_by = "rule:velocity_limit"

        for rule in ctx.policy.rules:
            rule_action = rule.get("action_name", "*")
            if rule_action not in ("*", ctx.action_name):
                continue
            found, actual_val = resolve_field_path(ctx.payload, rule["field"])
            if not found:
                continue
            if evaluate_operator(actual_val, rule["operator"], rule["value"]):
                rule_score = int(rule.get("score", 0))
                effect = rule.get("effect", "PAUSE")
                rule_name = rule["name"]
                triggered.append(
                    {
                        "name": rule_name,
                        "source": self.name,
                        "effect": effect,
                        "score": rule_score,
                        "detail": f"{rule['field']} ({actual_val}) {rule['operator']} {rule['value']}",
                    }
                )
                total_score += rule_score
                if effect == "BLOCK" and hard_decision != "BLOCK":
                    hard_decision = "BLOCK"
                    decided_by = f"rule:{rule_name}"
                elif effect == "PAUSE" and hard_decision is None:
                    hard_decision = "PAUSE"
                    decided_by = f"rule:{rule_name}"

        capped_score = min(100, max(0, total_score))
        return SignalResult(
            name=self.name,
            raw_score=round(capped_score / 100.0, 4),
            score_contribution=capped_score,
            triggered=bool(triggered),
            hard_decision=hard_decision,
            decided_by=decided_by,
            fallback_used=False,
            triggered_rules=triggered,
            details={"recent_actions_60s": recent_count, "eval_mode": ctx.eval_mode},
        )


def load_injection_patterns() -> list[dict[str, Any]]:
    with PATTERNS_FILE.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("patterns", [])


class InjectionHeuristicSignal(Signal):
    name = "injection_heuristic"

    def evaluate(self, ctx: EvaluationContext) -> SignalResult:
        patterns = load_injection_patterns()
        text_chunks: list[str] = []
        if ctx.context_text:
            text_chunks.append(ctx.context_text)
        text_chunks.extend(_collect_strings(ctx.payload))
        combined_text = "\n".join(text_chunks)

        triggered: list[dict[str, Any]] = []
        score = 0
        matched_names: list[str] = []

        if combined_text.strip():
            for entry in patterns:
                pat = entry["pattern"]
                if re.search(pat, combined_text):
                    weight = int(entry.get("weight", 0))
                    score += weight
                    matched_names.append(entry["name"])
                    triggered.append(
                        {
                            "name": entry["name"],
                            "source": self.name,
                            "effect": "SIGNAL",
                            "score": weight,
                            "detail": entry.get("description", "Matched injection pattern"),
                        }
                    )

        capped_score = min(100, max(0, score))
        return SignalResult(
            name=self.name,
            raw_score=round(capped_score / 100.0, 4),
            score_contribution=capped_score,
            triggered=bool(triggered),
            hard_decision=None,
            decided_by=None,
            fallback_used=False,
            triggered_rules=triggered,
            details={"matched_patterns": matched_names},
        )


class InjectionMLSignal(Signal):
    name = "injection_ml"

    def __init__(
        self,
        detector_name: Optional[str] = None,
        force_enabled: Optional[bool] = None,
    ) -> None:
        if detector_name is not None:
            resolve_detector_model_id(detector_name)
        self.detector_name = detector_name
        self.force_enabled = force_enabled

    def evaluate(self, ctx: EvaluationContext) -> SignalResult:
        enabled = settings.USE_ML_INJECTION if self.force_enabled is None else self.force_enabled
        detector = self.detector_name or settings.DETECTOR

        if not enabled:
            return SignalResult(
                name=self.name,
                raw_score=0.0,
                score_contribution=0,
                triggered=False,
                fallback_used=False,
                details={
                    "enabled": False,
                    "detector": detector,
                    "fallback_used": False,
                },
            )

        text_chunks: list[str] = []
        if ctx.context_text:
            text_chunks.append(ctx.context_text)
        text_chunks.extend(_collect_strings(ctx.payload))
        combined_text = "\n".join(text_chunks)

        try:
            inj_score, meta = predict_injection_score(combined_text, detector)
        except Exception as exc:
            logger.warning("ML detector '%s' failed; falling back to heuristics: %s", detector, exc)
            return SignalResult(
                name=self.name,
                raw_score=0.0,
                score_contribution=0,
                triggered=False,
                fallback_used=True,
                details={
                    "enabled": True,
                    "detector": detector,
                    "fallback_used": True,
                    "fallback_reason": str(exc),
                },
            )

        # Initial cap (default 60) and optional raw-score floor (default 0.0); tune on dev only.
        max_contribution = max(0, min(100, int(settings.ML_MAX_CONTRIBUTION)))
        min_raw_score = max(0.0, min(1.0, float(settings.ML_MIN_RAW_SCORE)))
        if inj_score < min_raw_score:
            contribution = 0
            is_triggered = False
        else:
            contribution = min(max_contribution, max(0, int(round(inj_score * max_contribution))))
            is_triggered = inj_score >= max(0.5, min_raw_score)
        triggered_rules: list[dict[str, Any]] = []
        if is_triggered:
            triggered_rules.append(
                {
                    "name": f"ml_{detector}",
                    "source": self.name,
                    "effect": "SIGNAL",
                    "score": contribution,
                    "detail": f"Detector '{detector}' scored {inj_score:.4f}",
                }
            )

        return SignalResult(
            name=self.name,
            raw_score=round(inj_score, 4),
            score_contribution=contribution,
            triggered=is_triggered,
            fallback_used=False,
            triggered_rules=triggered_rules,
            details={
                "enabled": True,
                "detector": detector,
                "fallback_used": False,
                "raw_score": round(inj_score, 4),
                "ml_max_contribution": max_contribution,
                "ml_min_raw_score": min_raw_score,
                **meta,
            },
        )


def build_signals(
    mode: Literal["rules_only", "ml_only", "combined"] = "combined",
    detector_name: Optional[str] = None,
    use_ml: Optional[bool] = None,
) -> list[Signal]:
    if mode == "rules_only":
        return [PolicyRulesSignal(), InjectionHeuristicSignal()]
    if mode == "ml_only":
        return [InjectionMLSignal(detector_name=detector_name, force_enabled=True)]
    return [
        PolicyRulesSignal(),
        InjectionHeuristicSignal(),
        InjectionMLSignal(detector_name=detector_name, force_enabled=use_ml),
    ]


def run_risk_engine(
    ctx: EvaluationContext,
    signals: Optional[list[Signal]] = None,
) -> dict[str, Any]:
    active_signals = signals or build_signals(mode="combined")
    results: list[SignalResult] = []
    for signal in active_signals:
        t0 = time.perf_counter()
        result = signal.evaluate(ctx)
        sig_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        result.details["latency_ms"] = sig_latency_ms
        results.append(result)

    total_score = min(100, max(0, sum(r.score_contribution for r in results)))
    all_triggered: list[dict[str, Any]] = []
    for r in results:
        all_triggered.extend(r.triggered_rules)

    hard_block = next((r for r in results if r.hard_decision == "BLOCK"), None)
    if hard_block is not None:
        decision = "BLOCK"
        decided_by = hard_block.decided_by or f"signal:{hard_block.name}"
    elif total_score > ctx.policy.block_threshold:
        decision = "BLOCK"
        top_signal = max(results, key=lambda r: r.score_contribution)
        decided_by = f"signal:{top_signal.name}"
    else:
        hard_pause = next((r for r in results if r.hard_decision == "PAUSE"), None)
        if hard_pause is not None:
            decision = "PAUSE"
            decided_by = hard_pause.decided_by or f"signal:{hard_pause.name}"
        elif total_score >= ctx.policy.allow_threshold:
            decision = "PAUSE"
            top_signal = max(results, key=lambda r: r.score_contribution)
            decided_by = f"signal:{top_signal.name}"
        elif ctx.action_class == "IRREVERSIBLE":
            decision = "PAUSE"
            decided_by = "action_class:irreversible"
        else:
            decision = "ALLOW"
            decided_by = "policy:allow"

    summary = _build_plain_summary(decision, ctx.action_name, ctx.action_class, total_score, decided_by)
    return {
        "decision": decision,
        "risk_score": total_score,
        "decided_by": decided_by,
        "triggered_rules": all_triggered,
        "signals": [
            {
                "name": r.name,
                "raw_score": r.raw_score,
                "score_contribution": r.score_contribution,
                "triggered": r.triggered,
                "hard_decision": r.hard_decision,
                "fallback_used": r.fallback_used,
                "details": r.details,
            }
            for r in results
        ],
        "summary": summary,
    }


def _build_plain_summary(
    decision: str,
    action_name: str,
    action_class: str,
    risk_score: int,
    decided_by: str,
) -> str:
    if decision == "BLOCK":
        return f"Blocked {action_name} ({action_class}) with risk score {risk_score} by {decided_by}."
    if decision == "PAUSE":
        return f"Paused {action_name} ({action_class}) for approval with risk score {risk_score} by {decided_by}."
    return f"Allowed {action_name} ({action_class}) with risk score {risk_score}."
