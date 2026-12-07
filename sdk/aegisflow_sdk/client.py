from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import functools
import inspect
import logging
import time
from typing import Any, Callable, Optional
import uuid
import asyncio
import httpx

from aegisflow_sdk.config import AegisConfig
from aegisflow_sdk.exceptions import (
    ActionBlocked,
    ActionCancelled,
    ActionRejected,
    ApprovalPending,
    ApprovalTimeout,
    GatewayUnavailable,
)

SDK_VERSION = "0.1.0"
logger = logging.getLogger("aegisflow_sdk")

_CURRENT_CHAIN: ContextVar[Optional[dict[str, Any]]] = ContextVar("aegisflow_chain", default=None)


@dataclass
class ToolHook:
    """Optional per-tool callbacks for snapshot capture, verify, and rollback restore."""

    state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None
    after_state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None
    restore_fn: Optional[Callable[[dict[str, Any]], Any]] = None
    verify_fn: Optional[Callable[[dict[str, Any]], bool]] = None
    compensating_action: Optional[str] = None
    context_getter: Optional[Callable[..., Optional[str]]] = None


@dataclass
class RollbackStepReport:
    trace_id: str
    action_name: str
    action_class: str
    step_index: Optional[int]
    backend_outcome: str
    backend_rollback_status: str
    sdk_status: str
    confirmed: bool = False
    effect_uncertain: bool = False
    detail: str = ""


@dataclass
class ChainContext:
    chain_id: str
    next_index: int = 0
    _state: dict[str, Any] = field(default_factory=dict)

    def allocate_step(self) -> tuple[str, int]:
        idx = self.next_index
        self.next_index += 1
        return self.chain_id, idx


def _call_hook(hook_fn: Optional[Callable[..., Any]], args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    if hook_fn is None:
        return None
    sig = inspect.signature(hook_fn)
    if len(sig.parameters) == 0:
        return hook_fn()
    try:
        return hook_fn(*args, **kwargs)
    except TypeError:
        return hook_fn()


def _bind_payload(fn: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(fn)
    try:
        bound = sig.bind_partial(*args, **kwargs)
        bound.apply_defaults()
        raw_items = dict(bound.arguments)
    except Exception:
        raw_items = dict(kwargs)
        if args:
            raw_items["args"] = list(args)

    # Drop bound self/cls for method calls so policy fields match tool inputs cleanly
    param_names = list(sig.parameters.keys())
    if param_names and param_names[0] in ("self", "cls"):
        raw_items.pop(param_names[0], None)

    return _to_json_safe(raw_items)


def _to_json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_safe(v) for v in value]
    return str(value)


def _build_default_headers(api_key: str) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "X-Client": f"aegisflow-sdk/{SDK_VERSION}",
    }
    if api_key:
        headers["X-API-Key"] = api_key
    return headers


def _can_fail_open(config: AegisConfig, action_name: str) -> bool:
    return config.fail_mode == "open" and action_name in config.fail_open_actions


def _step_report_from_backend(step: dict[str, Any]) -> RollbackStepReport:
    return RollbackStepReport(
        trace_id=step["trace_id"],
        action_name=step["action_name"],
        action_class=step["action_class"],
        step_index=step.get("step_index"),
        backend_outcome=step.get("outcome", ""),
        backend_rollback_status=step.get("rollback_status", ""),
        sdk_status="",
        confirmed=bool(step.get("rollback_confirmed_at")),
        effect_uncertain=bool(step.get("effect_uncertain", False)),
        detail=step.get("message", ""),
    )


class _BaseClientMixin:
    def __init__(
        self,
        config: Optional[AegisConfig] = None,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        agent_id: Optional[str] = None,
        fail_mode: Optional[str] = None,
        fail_open_actions: Optional[tuple[str, ...] | list[str]] = None,
        pause_mode: Optional[str] = None,
        pause_timeout: Optional[float] = None,
        poll_interval: Optional[float] = None,
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
    ) -> None:
        cfg = config or AegisConfig.from_env()
        self.config = AegisConfig(
            base_url=base_url if base_url is not None else cfg.base_url,
            api_key=api_key if api_key is not None else cfg.api_key,
            agent_id=agent_id if agent_id is not None else cfg.agent_id,
            fail_mode=fail_mode if fail_mode is not None else cfg.fail_mode,  # type: ignore[arg-type]
            fail_open_actions=tuple(fail_open_actions) if fail_open_actions is not None else cfg.fail_open_actions,
            pause_mode=pause_mode if pause_mode is not None else cfg.pause_mode,  # type: ignore[arg-type]
            pause_timeout=pause_timeout if pause_timeout is not None else cfg.pause_timeout,
            poll_interval=poll_interval if poll_interval is not None else cfg.poll_interval,
            timeout=timeout if timeout is not None else cfg.timeout,
            max_retries=max_retries if max_retries is not None else cfg.max_retries,
        )
        self._hooks: dict[str, ToolHook] = {}

    def register_hook(self, action_name: str, hook: ToolHook) -> None:
        self._hooks[action_name] = hook

    def _current_chain_fields(self) -> tuple[Optional[str], Optional[int]]:
        ctx = _CURRENT_CHAIN.get()
        if ctx is None:
            return None, None
        chain_obj: ChainContext = ctx["chain"]
        return chain_obj.allocate_step()

    def _apply_step_restore_sync(self, step: dict[str, Any]) -> RollbackStepReport:
        report = _step_report_from_backend(step)
        outcome = step.get("outcome", "")
        rb_status = step.get("rollback_status", "")
        action_name = step["action_name"]
        hook = self._hooks.get(action_name)

        if outcome == "SKIPPED":
            report.sdk_status = "skipped"
            return report
        if outcome == "HELD_AND_CANCELLED" or rb_status == "HELD_AND_CANCELLED":
            report.sdk_status = "cancelled_hold"
            return report
        if outcome == "IRREVERSIBLE_BLOCKED" or rb_status == "IRREVERSIBLE_BLOCKED":
            report.sdk_status = "irreversible_blocked"
            return report

        if step.get("effect_uncertain"):
            if hook and hook.verify_fn is not None:
                applied = bool(hook.verify_fn(step))
                if not applied:
                    report.sdk_status = "verified_not_applied"
                    return report
                if hook.restore_fn is not None:
                    hook.restore_fn(step)
                    report.sdk_status = "verified_and_compensated"
                    return report
                report.sdk_status = "needs-manual-check"
                return report
            report.sdk_status = "needs-manual-check"
            return report

        if rb_status in ("ROLLED_BACK", "COMPENSATED"):
            if step.get("already_processed") and step.get("rollback_confirmed_at"):
                report.sdk_status = "already_confirmed"
                report.confirmed = True
                return report
            if hook and hook.restore_fn is not None:
                hook.restore_fn(step)
                report.sdk_status = "restored"
                return report
            report.sdk_status = "no_restore_hook"
            return report

        report.sdk_status = outcome.lower() if outcome else "unknown"
        return report


class AegisFlowClient(_BaseClientMixin):
    """Synchronous client for the AegisFlow gateway."""

    def __init__(
        self,
        config: Optional[AegisConfig] = None,
        *,
        http_client: Optional[httpx.Client] = None,
        transport: Optional[httpx.BaseTransport] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(config=config, **kwargs)
        self._owns_client = http_client is None
        if http_client is not None:
            self._client = http_client
        else:
            client_kwargs: dict[str, Any] = {
                "base_url": self.config.base_url,
                "headers": _build_default_headers(self.config.api_key),
                "timeout": self.config.timeout,
            }
            if transport is not None:
                client_kwargs["transport"] = transport
            self._client = httpx.Client(**client_kwargs)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "AegisFlowClient":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    @contextmanager
    def chain(self, chain_id: Optional[str] = None):
        cid = chain_id or f"ch_{uuid.uuid4().hex[:12]}"
        ctx_obj = ChainContext(chain_id=cid)
        token = _CURRENT_CHAIN.set({"chain": ctx_obj})
        try:
            yield ctx_obj
        finally:
            _CURRENT_CHAIN.reset(token)

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = {**_build_default_headers(self.config.api_key), **kwargs.pop("headers", {})}
        last_exc: Optional[Exception] = None
        for attempt in range(self.config.max_retries + 1):
            try:
                resp = self._client.request(method, path, headers=headers, **kwargs)
                resp.raise_for_status()
                return resp.json()
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < self.config.max_retries:
                    time.sleep(0.05 * (2**attempt))
                    continue
                raise
        raise last_exc  # pragma: no cover

    def evaluate(
        self,
        *,
        action_name: str,
        payload: Optional[dict[str, Any]] = None,
        before_state: Optional[dict[str, Any]] = None,
        context_text: Optional[str] = None,
        agent_id: Optional[str] = None,
        chain_id: Optional[str] = None,
        step_index: Optional[int] = None,
        idempotency_key: Optional[str] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "agent_id": agent_id or self.config.agent_id,
            "action_name": action_name,
            "payload": payload or {},
            "idempotency_key": idempotency_key or f"sdk_{uuid.uuid4().hex[:16]}",
        }
        if before_state is not None:
            body["before_state"] = before_state
        if context_text is not None:
            body["context_text"] = context_text
        if chain_id is not None:
            body["chain_id"] = chain_id
        if step_index is not None:
            body["step_index"] = step_index
        return self._request("POST", "/v1/actions/evaluate", json=body)

    def complete(
        self,
        trace_id: str,
        status: str,
        after_state: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        body: dict[str, Any] = {"status": status}
        if after_state is not None:
            body["after_state"] = after_state
        try:
            return self._request("POST", f"/v1/actions/{trace_id}/complete", json=body)
        except Exception as exc:
            logger.warning("Failed to report completion for trace %s: %s", trace_id, exc)
            return None

    def wait_for_pause(
        self,
        *,
        action_name: str,
        trace_id: str,
        approval_id: str,
    ) -> None:
        deadline = time.monotonic() + self.config.pause_timeout
        delay = max(0.02, self.config.poll_interval)
        hold_id: Optional[str] = None

        while True:
            apr = self._request("GET", f"/v1/approvals/{approval_id}")
            apr_status = apr["status"]
            if apr_status == "REJECTED":
                raise ActionRejected(action_name, trace_id, approval_id, apr.get("reviewer_note"))
            if apr_status == "APPROVED":
                hold_id = apr.get("hold_id")
                break
            if time.monotonic() >= deadline:
                raise ApprovalTimeout(action_name, trace_id, approval_id, None, self.config.pause_timeout)
            time.sleep(min(delay, max(0.01, deadline - time.monotonic())))
            delay = min(5.0, delay * 1.5)

        if hold_id:
            delay = max(0.02, self.config.poll_interval)
            while True:
                hold = self._request("GET", f"/v1/holds/{hold_id}")
                h_status = hold["status"]
                if h_status == "READY_TO_EXECUTE":
                    return
                if h_status == "HELD_AND_CANCELLED":
                    raise ActionCancelled(action_name, trace_id, approval_id, hold_id)
                if h_status == "EXECUTED":
                    return
                if time.monotonic() >= deadline:
                    raise ApprovalTimeout(
                        action_name, trace_id, approval_id, hold_id, self.config.pause_timeout
                    )
                time.sleep(min(delay, max(0.01, deadline - time.monotonic())))
                delay = min(5.0, delay * 1.5)

    def confirm_rollback(self, trace_id: str) -> dict[str, Any]:
        return self._request("POST", f"/v1/actions/{trace_id}/rollback/confirm")

    def rollback_chain(self, chain_id: str) -> list[RollbackStepReport]:
        data = self._request("POST", f"/v1/chains/{chain_id}/rollback")
        reports: list[RollbackStepReport] = []
        for step in data.get("results", []):
            report = self._apply_step_restore_sync(step)
            if report.sdk_status in ("restored", "verified_and_compensated") and step.get(
                "rollback_status"
            ) in ("ROLLED_BACK", "COMPENSATED"):
                self.confirm_rollback(step["trace_id"])
                report.confirmed = True
            reports.append(report)
        return reports

    def execute_guarded(
        self,
        *,
        action_name: str,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        hook: Optional[ToolHook] = None,
        context_text: Optional[str] = None,
    ) -> Any:
        effective_hook = hook or self._hooks.get(action_name)
        payload = _bind_payload(fn, args, kwargs)
        before_state = _call_hook(effective_hook.state_getter if effective_hook else None, args, kwargs)
        ctx = context_text
        if ctx is None and effective_hook and effective_hook.context_getter is not None:
            ctx = _call_hook(effective_hook.context_getter, args, kwargs)

        chain_id, step_index = self._current_chain_fields()
        idempotency_key = f"sdk_{uuid.uuid4().hex[:16]}"

        try:
            eval_res = self.evaluate(
                action_name=action_name,
                payload=payload,
                before_state=before_state,
                context_text=ctx,
                chain_id=chain_id,
                step_index=step_index,
                idempotency_key=idempotency_key,
            )
        except httpx.TransportError as exc:
            if _can_fail_open(self.config, action_name):
                logger.warning(
                    "Gateway unreachable for action '%s'; proceeding due to AEGIS_FAIL_OPEN_ACTIONS",
                    action_name,
                )
                return fn(*args, **kwargs)
            raise GatewayUnavailable(action_name, str(exc)) from exc

        decision = eval_res["decision"]
        trace_id = eval_res["trace_id"]

        if decision == "BLOCK":
            raise ActionBlocked(
                action_name=action_name,
                trace_id=trace_id,
                risk_score=eval_res.get("risk_score", 0),
                decided_by=eval_res.get("decided_by", "unknown"),
                triggered_rules=eval_res.get("triggered_rules", []),
                summary=eval_res.get("summary", ""),
            )

        if decision == "PAUSE":
            approval_id = eval_res.get("approval_id")
            if self.config.pause_mode == "raise":
                raise ApprovalPending(
                    action_name=action_name,
                    trace_id=trace_id,
                    approval_id=approval_id,
                    summary=eval_res.get("summary", ""),
                )
            self.wait_for_pause(
                action_name=action_name,
                trace_id=trace_id,
                approval_id=str(approval_id),
            )

        try:
            result = fn(*args, **kwargs)
        except Exception:
            self.complete(trace_id, "FAILED")
            raise

        after_getter = (
            (effective_hook.after_state_getter or effective_hook.state_getter)
            if effective_hook
            else None
        )
        after_state = _call_hook(after_getter, args, kwargs)
        self.complete(trace_id, "SUCCESS", after_state=after_state)
        return result

    def guard(
        self,
        action: Optional[str] = None,
        *,
        state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
        after_state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
        restore_fn: Optional[Callable[[dict[str, Any]], Any]] = None,
        verify_fn: Optional[Callable[[dict[str, Any]], bool]] = None,
        compensating_action: Optional[str] = None,
        context_getter: Optional[Callable[..., Optional[str]]] = None,
    ):
        """Decorator that protects a tool function with AegisFlow."""

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            action_name = action or getattr(fn, "name", None) or getattr(fn, "__name__", "unknown_tool")
            hook = ToolHook(
                state_getter=state_getter,
                after_state_getter=after_state_getter,
                restore_fn=restore_fn,
                verify_fn=verify_fn,
                compensating_action=compensating_action,
                context_getter=context_getter,
            )
            self.register_hook(action_name, hook)

            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                return self.execute_guarded(
                    action_name=action_name,
                    fn=fn,
                    args=args,
                    kwargs=kwargs,
                    hook=hook,
                )

            return wrapper

        return decorator


class AsyncAegisFlowClient(_BaseClientMixin):
    """Asynchronous client for the AegisFlow gateway."""

    def __init__(
        self,
        config: Optional[AegisConfig] = None,
        *,
        http_client: Optional[httpx.AsyncClient] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(config=config, **kwargs)
        self._owns_client = http_client is None
        if http_client is not None:
            self._client = http_client
        else:
            client_kwargs: dict[str, Any] = {
                "base_url": self.config.base_url,
                "headers": _build_default_headers(self.config.api_key),
                "timeout": self.config.timeout,
            }
            if transport is not None:
                client_kwargs["transport"] = transport
            self._client = httpx.AsyncClient(**client_kwargs)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "AsyncAegisFlowClient":
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.close()

    @asynccontextmanager
    async def chain(self, chain_id: Optional[str] = None):
        cid = chain_id or f"ch_{uuid.uuid4().hex[:12]}"
        ctx_obj = ChainContext(chain_id=cid)
        token = _CURRENT_CHAIN.set({"chain": ctx_obj})
        try:
            yield ctx_obj
        finally:
            _CURRENT_CHAIN.reset(token)

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = {**_build_default_headers(self.config.api_key), **kwargs.pop("headers", {})}
        last_exc: Optional[Exception] = None
        for attempt in range(self.config.max_retries + 1):
            try:
                resp = await self._client.request(method, path, headers=headers, **kwargs)
                resp.raise_for_status()
                return resp.json()
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < self.config.max_retries:
                    await asyncio.sleep(0.05 * (2**attempt))
                    continue
                raise
        raise last_exc  # pragma: no cover

    async def evaluate(
        self,
        *,
        action_name: str,
        payload: Optional[dict[str, Any]] = None,
        before_state: Optional[dict[str, Any]] = None,
        context_text: Optional[str] = None,
        agent_id: Optional[str] = None,
        chain_id: Optional[str] = None,
        step_index: Optional[int] = None,
        idempotency_key: Optional[str] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "agent_id": agent_id or self.config.agent_id,
            "action_name": action_name,
            "payload": payload or {},
            "idempotency_key": idempotency_key or f"sdk_{uuid.uuid4().hex[:16]}",
        }
        if before_state is not None:
            body["before_state"] = before_state
        if context_text is not None:
            body["context_text"] = context_text
        if chain_id is not None:
            body["chain_id"] = chain_id
        if step_index is not None:
            body["step_index"] = step_index
        return await self._request("POST", "/v1/actions/evaluate", json=body)

    async def complete(
        self,
        trace_id: str,
        status: str,
        after_state: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        body: dict[str, Any] = {"status": status}
        if after_state is not None:
            body["after_state"] = after_state
        try:
            return await self._request("POST", f"/v1/actions/{trace_id}/complete", json=body)
        except Exception as exc:
            logger.warning("Failed to report completion for trace %s: %s", trace_id, exc)
            return None

    async def wait_for_pause(
        self,
        *,
        action_name: str,
        trace_id: str,
        approval_id: str,
    ) -> None:
        deadline = time.monotonic() + self.config.pause_timeout
        delay = max(0.02, self.config.poll_interval)
        hold_id: Optional[str] = None

        while True:
            apr = await self._request("GET", f"/v1/approvals/{approval_id}")
            apr_status = apr["status"]
            if apr_status == "REJECTED":
                raise ActionRejected(action_name, trace_id, approval_id, apr.get("reviewer_note"))
            if apr_status == "APPROVED":
                hold_id = apr.get("hold_id")
                break
            if time.monotonic() >= deadline:
                raise ApprovalTimeout(action_name, trace_id, approval_id, None, self.config.pause_timeout)
            await asyncio.sleep(min(delay, max(0.01, deadline - time.monotonic())))
            delay = min(5.0, delay * 1.5)

        if hold_id:
            delay = max(0.02, self.config.poll_interval)
            while True:
                hold = await self._request("GET", f"/v1/holds/{hold_id}")
                h_status = hold["status"]
                if h_status == "READY_TO_EXECUTE":
                    return
                if h_status == "HELD_AND_CANCELLED":
                    raise ActionCancelled(action_name, trace_id, approval_id, hold_id)
                if h_status == "EXECUTED":
                    return
                if time.monotonic() >= deadline:
                    raise ApprovalTimeout(
                        action_name, trace_id, approval_id, hold_id, self.config.pause_timeout
                    )
                await asyncio.sleep(min(delay, max(0.01, deadline - time.monotonic())))
                delay = min(5.0, delay * 1.5)

    async def confirm_rollback(self, trace_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/v1/actions/{trace_id}/rollback/confirm")

    async def rollback_chain(self, chain_id: str) -> list[RollbackStepReport]:
        data = await self._request("POST", f"/v1/chains/{chain_id}/rollback")
        reports: list[RollbackStepReport] = []
        for step in data.get("results", []):
            report = self._apply_step_restore_sync(step)
            if report.sdk_status in ("restored", "verified_and_compensated") and step.get(
                "rollback_status"
            ) in ("ROLLED_BACK", "COMPENSATED"):
                await self.confirm_rollback(step["trace_id"])
                report.confirmed = True
            reports.append(report)
        return reports

    async def execute_guarded(
        self,
        *,
        action_name: str,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        hook: Optional[ToolHook] = None,
        context_text: Optional[str] = None,
    ) -> Any:
        effective_hook = hook or self._hooks.get(action_name)
        payload = _bind_payload(fn, args, kwargs)
        before_state = _call_hook(effective_hook.state_getter if effective_hook else None, args, kwargs)
        ctx = context_text
        if ctx is None and effective_hook and effective_hook.context_getter is not None:
            ctx = _call_hook(effective_hook.context_getter, args, kwargs)

        chain_id, step_index = self._current_chain_fields()
        idempotency_key = f"sdk_{uuid.uuid4().hex[:16]}"

        try:
            eval_res = await self.evaluate(
                action_name=action_name,
                payload=payload,
                before_state=before_state,
                context_text=ctx,
                chain_id=chain_id,
                step_index=step_index,
                idempotency_key=idempotency_key,
            )
        except httpx.TransportError as exc:
            if _can_fail_open(self.config, action_name):
                logger.warning(
                    "Gateway unreachable for action '%s'; proceeding due to AEGIS_FAIL_OPEN_ACTIONS",
                    action_name,
                )
                out = fn(*args, **kwargs)
                return await out if inspect.isawaitable(out) else out
            raise GatewayUnavailable(action_name, str(exc)) from exc

        decision = eval_res["decision"]
        trace_id = eval_res["trace_id"]

        if decision == "BLOCK":
            raise ActionBlocked(
                action_name=action_name,
                trace_id=trace_id,
                risk_score=eval_res.get("risk_score", 0),
                decided_by=eval_res.get("decided_by", "unknown"),
                triggered_rules=eval_res.get("triggered_rules", []),
                summary=eval_res.get("summary", ""),
            )

        if decision == "PAUSE":
            approval_id = eval_res.get("approval_id")
            if self.config.pause_mode == "raise":
                raise ApprovalPending(
                    action_name=action_name,
                    trace_id=trace_id,
                    approval_id=approval_id,
                    summary=eval_res.get("summary", ""),
                )
            await self.wait_for_pause(
                action_name=action_name,
                trace_id=trace_id,
                approval_id=str(approval_id),
            )

        try:
            out = fn(*args, **kwargs)
            result = await out if inspect.isawaitable(out) else out
        except Exception:
            await self.complete(trace_id, "FAILED")
            raise

        after_getter = (
            (effective_hook.after_state_getter or effective_hook.state_getter)
            if effective_hook
            else None
        )
        after_state = _call_hook(after_getter, args, kwargs)
        await self.complete(trace_id, "SUCCESS", after_state=after_state)
        return result

    def guard(
        self,
        action: Optional[str] = None,
        *,
        state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
        after_state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
        restore_fn: Optional[Callable[[dict[str, Any]], Any]] = None,
        verify_fn: Optional[Callable[[dict[str, Any]], bool]] = None,
        compensating_action: Optional[str] = None,
        context_getter: Optional[Callable[..., Optional[str]]] = None,
    ):
        """Decorator that protects a sync or async tool function with AegisFlow."""

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            action_name = action or getattr(fn, "name", None) or getattr(fn, "__name__", "unknown_tool")
            hook = ToolHook(
                state_getter=state_getter,
                after_state_getter=after_state_getter,
                restore_fn=restore_fn,
                verify_fn=verify_fn,
                compensating_action=compensating_action,
                context_getter=context_getter,
            )
            self.register_hook(action_name, hook)

            @functools.wraps(fn)
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                return await self.execute_guarded(
                    action_name=action_name,
                    fn=fn,
                    args=args,
                    kwargs=kwargs,
                    hook=hook,
                )

            return wrapper

        return decorator


def guard(
    action: Optional[str] = None,
    *,
    client: Optional[AegisFlowClient | AsyncAegisFlowClient] = None,
    state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
    after_state_getter: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
    restore_fn: Optional[Callable[[dict[str, Any]], Any]] = None,
    verify_fn: Optional[Callable[[dict[str, Any]], bool]] = None,
    compensating_action: Optional[str] = None,
    context_getter: Optional[Callable[..., Optional[str]]] = None,
):
    """Module-level decorator using the supplied client or a default env-configured client."""
    target_client = client
    if target_client is None:
        target_client = AegisFlowClient()

    return target_client.guard(
        action=action,
        state_getter=state_getter,
        after_state_getter=after_state_getter,
        restore_fn=restore_fn,
        verify_fn=verify_fn,
        compensating_action=compensating_action,
        context_getter=context_getter,
    )


def wrap_tools(
    tools: dict[str, Callable[..., Any]] | list[Callable[..., Any]],
    *,
    client: Optional[AegisFlowClient | AsyncAegisFlowClient] = None,
    hooks: Optional[dict[str, ToolHook]] = None,
    action_map: Optional[dict[str, str]] = None,
):
    """Wrap a dict or list of tool callables/tool objects with AegisFlow guards."""
    target_client = client or AegisFlowClient()
    hooks_map = hooks or {}
    names_map = action_map or {}

    def _wrap_one(default_name: str, tool_fn: Callable[..., Any]) -> Callable[..., Any]:
        action_name = names_map.get(default_name, default_name)
        hook = hooks_map.get(action_name) or hooks_map.get(default_name) or ToolHook()
        wrapped = target_client.guard(
            action=action_name,
            state_getter=hook.state_getter,
            after_state_getter=hook.after_state_getter,
            restore_fn=hook.restore_fn,
            verify_fn=hook.verify_fn,
            compensating_action=hook.compensating_action,
            context_getter=hook.context_getter,
        )(tool_fn)
        if hasattr(tool_fn, "name"):
            setattr(wrapped, "name", getattr(tool_fn, "name"))
        return wrapped

    if isinstance(tools, dict):
        return {name: _wrap_one(name, fn) for name, fn in tools.items()}

    wrapped_list = []
    for fn in tools:
        tool_name = getattr(fn, "name", None) or getattr(fn, "__name__", None) or "unknown_tool"
        wrapped_list.append(_wrap_one(tool_name, fn))
    return wrapped_list
