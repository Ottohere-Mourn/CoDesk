"""Core data structures, commercial-parity policies, and adapter base classes."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable


class FormatPolicy(str, Enum):
    """Defines how an open-source app's project files map to commercial OS/SDK behavior."""

    OPAQUE_ENGINE_MANAGED = "opaque_engine_managed"
    """Mirrors closed-source binary formats (.sldprt, .PcbDoc, .indd, .psd, .mb, .glyphs).
    Raw XML/S-expr/ZIP regex tampering from untrusted bash is blocked; mutations run strictly
    through the real open-source engine or the live desktop GUI, with open-window lock guards.
    """

    OPEN_CONTAINER_WITH_LIVE_LOCK = "open_container_with_live_lock"
    """Mirrors commercial open-container formats (MS Office OOXML .xlsx/.docx/.pptx).
    Batch read/write is open when the file is closed on the desktop, while overwriting a file
    currently open in the live GUI raises LOCKED_BY_LIVE_GUI (Windows WinError 32 parity)
    unless explicitly synchronized or reloaded.
    """

    SHARED_USER_ENVIRONMENT = "shared_user_environment"
    """Mirrors normal non-root workstation paths (~/Downloads, ~/.local/share/fonts, plugins, /workspace)."""


class LiveGuiLockError(RuntimeError):
    """Raised when an offline mutation targets a file currently open in a live desktop GUI window."""

    def __init__(self, target_path: str | Path, holders: list[dict[str, Any]], hint: str = "") -> None:
        self.target_path = str(target_path)
        self.holders = holders
        self.hint = hint or (
            "File is currently open in a live desktop GUI window (Windows ERROR_SHARING_VIOLATION parity). "
            "Edit/save or reload in the live GUI window, close the window first, or use an explicit live-sync operation."
        )
        super().__init__(f"LOCKED_BY_LIVE_GUI: {self.target_path} ({self.hint})")


@dataclass(frozen=True)
class CommercialCounterpartSpec:
    """Explicit side-by-side mapping between an open-source Linux app and its commercial counterpart."""

    app_id: str
    open_source_app: str
    commercial_counterparts: tuple[str, ...]
    commercial_format_and_sdk: str
    oss_raw_bypass_risk: str
    format_policy: FormatPolicy
    interface_scope: tuple[str, ...]
    gui_indispensable_scope: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["format_policy"] = self.format_policy.value
        for k, v in list(out.items()):
            if isinstance(v, tuple):
                out[k] = list(v)
        return out


@dataclass(frozen=True)
class OperationSpec:
    """JSON-Schema-compatible specification for a single curated adapter operation."""

    name: str
    summary: str
    mutates_file: bool
    respects_live_gui_lock: bool = True
    parameters_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ActionResult:
    """Structured, image-free JSON result returned by every adapter operation."""

    ok: bool
    app_id: str
    operation: str
    data: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    live_gui_state: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": self.ok,
            "app_id": self.app_id,
            "operation": self.operation,
            "data": self.data,
        }
        if self.error_code is not None:
            payload["error_code"] = self.error_code
        if self.error_message is not None:
            payload["error_message"] = self.error_message
        if self.live_gui_state is not None:
            payload["live_gui_state"] = self.live_gui_state
        return payload


class AppAdapter:
    """Base class for all per-software open-source application interfaces."""

    spec: CommercialCounterpartSpec

    def operations(self) -> list[OperationSpec]:
        raise NotImplementedError

    def execute(self, operation: str, params: dict[str, Any], context: dict[str, Any] | None = None) -> ActionResult:
        ctx = context or {}
        op_map: dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]] = self._dispatch_map()
        if operation not in op_map:
            return ActionResult(
                ok=False,
                app_id=self.spec.app_id,
                operation=operation,
                error_code="UNKNOWN_OPERATION",
                error_message=f"Unknown operation '{operation}' for adapter '{self.spec.app_id}'. Available: {sorted(op_map)}",
            )
        op_spec = next((o for o in self.operations() if o.name == operation), None)
        target_path = params.get("path") or params.get("project_path") or params.get("board_path")
        live_info: dict[str, Any] | None = None
        if target_path:
            from open_app_interfaces.live_session import inspect_live_file_state

            live_info = inspect_live_file_state(
                Path(str(target_path)),
                display=str(ctx.get("display", ":99")),
                xauthority=ctx.get("xauthority"),
                uno_pipe=ctx.get("uno_pipe"),
            )
            if (
                op_spec is not None
                and op_spec.mutates_file
                and op_spec.respects_live_gui_lock
                and live_info.get("is_open_in_live_gui")
                and not bool(params.get("allow_while_open_unsafe", False))
            ):
                err = LiveGuiLockError(target_path, live_info.get("holders", []))
                return ActionResult(
                    ok=False,
                    app_id=self.spec.app_id,
                    operation=operation,
                    error_code="LOCKED_BY_LIVE_GUI",
                    error_message=str(err),
                    live_gui_state=live_info,
                )
        try:
            res_data = op_map[operation](params, ctx)
            return ActionResult(
                ok=True,
                app_id=self.spec.app_id,
                operation=operation,
                data=res_data,
                live_gui_state=live_info,
            )
        except LiveGuiLockError as lock_exc:
            return ActionResult(
                ok=False,
                app_id=self.spec.app_id,
                operation=operation,
                error_code="LOCKED_BY_LIVE_GUI",
                error_message=str(lock_exc),
                live_gui_state=live_info,
            )
        except Exception as exc:
            return ActionResult(
                ok=False,
                app_id=self.spec.app_id,
                operation=operation,
                error_code=type(exc).__name__,
                error_message=str(exc),
                live_gui_state=live_info,
            )

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        raise NotImplementedError
