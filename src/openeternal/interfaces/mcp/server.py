"""OpenEternal MCP Server

当前暴露 11 个工具：
- eternal_ingest_file
- eternal_recall_person
- eternal_claim_list
- eternal_claim_add
- eternal_evidence_search
- eternal_tag_person
- eternal_graph_neighbors
- eternal_graph_explain
- eternal_graph_explain_conflicts
- eternal_graph_add_relation
- eternal_graph_paths

参考：plan-mcp-integration.md
"""

from __future__ import annotations

import os
from functools import wraps
from pathlib import Path
from typing import Any, cast

from loguru import logger

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.security.memory_gate import GateDecision, MemorySafetyGate
from openeternal.core.security.trust_context import TrustContext
from openeternal.interfaces.errors import ServiceError
from openeternal.interfaces.mcp.ingest import PathOutsideAllowedRootsError, read_file_under_roots
from openeternal.interfaces.service import ServiceContext, ServiceResult
from openeternal.utils.audit import audited_mcp_tool
from openeternal.utils.time import utc_now_iso

# ---------------------------------------------------------------------------
# MCP-specific constants
# ---------------------------------------------------------------------------

MAX_INPUT_LENGTH = 100_000  # Maximum characters for user-provided string inputs


# ---------------------------------------------------------------------------
# MCP-specific helpers (path validation is MCP-only security)
# ---------------------------------------------------------------------------


def _get_allowed_roots() -> list[Path]:
    """Return allowed root directories for MCP file operations.

    Reads from OPENETERNAL_MCP_ALLOWED_ROOTS env var (semicolon-separated on
    Windows, colon-separated on POSIX). Falls back to the data directory and
    current working directory.
    """
    env = os.getenv("OPENETERNAL_MCP_ALLOWED_ROOTS", "").strip()
    if env:
        sep = ";" if os.name == "nt" else ":"
        roots = [Path(p).resolve() for p in env.split(sep) if p.strip()]
        if roots:
            return roots
    # Default: data dir + cwd
    from openeternal.infrastructure.paths import get_data_dir

    return [get_data_dir().resolve(), Path.cwd().resolve()]


def _run_service(
    ctx: ServiceContext,
    op: str,
    **kwargs: Any,
) -> dict[str, Any]:
    """Execute a ServiceContext operation and convert the result to MCP dict format."""
    method = getattr(ctx, op)
    result: ServiceResult = method(**kwargs)
    if not result.success:
        return _service_failure(result.error_code or "internal_error")
    return result.to_dict()


# ---------------------------------------------------------------------------
# FastMCP setup
# ---------------------------------------------------------------------------


try:
    from fastmcp import FastMCP
except ModuleNotFoundError:

    class FastMCP:  # type: ignore[no-redef]
        def __init__(self, name: str) -> None:
            self.name = name

        def tool(self) -> Any:
            def decorator(func: Any) -> Any:
                return func

            return decorator

        def run(self, transport: str = "stdio") -> None:
            raise RuntimeError(
                "fastmcp is not installed. Install the optional dependency with "
                "'uv pip install -e .[mcp]' before running the MCP server."
            )


mcp = FastMCP("OpenEternal")


def _register_tool(func: Any) -> Any:
    """Register a FastMCP tool while preserving the Python callable."""
    @wraps(func)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return cast("dict[str, Any]", func(*args, **kwargs))
        except Exception:
            return _service_failure("internal_error")

    mcp.tool()(guarded)
    return guarded


# ---------------------------------------------------------------------------
# Error conversion
# ---------------------------------------------------------------------------


def _service_failure(code: str) -> dict[str, Any]:
    message = {
        "conflict": "The operation conflicts with the current state.",
        "missing_resource": "Required local resource not found.",
        "not_found": "Requested resource not found.",
        "permission_denied": "Operation denied.",
        "validation_error": "Input validation failed.",
    }.get(code, "Operation failed.")
    return {"success": False, "error": message, "error_code": code}


def _service_error_to_mcp(exc: Exception) -> dict[str, Any]:
    """Convert an exception into a public MCP error code and message."""
    if isinstance(exc, ServiceError):
        return _service_failure(exc.code)
    if isinstance(exc, FileNotFoundError):
        return _service_failure("missing_resource")
    return _service_failure("internal_error")


def _validation_error(msg: str) -> dict[str, Any]:
    """Return a validation-error dict for MCP tool responses."""
    return {"success": False, "error": msg, "error_code": "validation_error"}


def _input_too_long(value: object) -> dict[str, Any]:
    """Return a validation-error dict for input that exceeds MAX_INPUT_LENGTH."""
    n = len(str(value))
    return _validation_error(f"Input too long ({n} chars, max {MAX_INPUT_LENGTH})")


# ---------------------------------------------------------------------------
# MCP Tools (delegating to ServiceContext)
# ---------------------------------------------------------------------------


@_register_tool
@audited_mcp_tool("mcp", "eternal_ingest_file")
def eternal_ingest_file(
    file_path: str,
    source_type: str = "file",
) -> dict[str, Any]:
    """导入文件到 OpenEternal Evidence 库

    Args:
        file_path: 文件绝对路径
        source_type: 数据源类型 (file, wechat, obsidian 等)

    Returns:
        包含 evidence_id 和状态的字典
    """
    if len(str(file_path)) > MAX_INPUT_LENGTH:
        return _input_too_long(file_path)
    if len(str(source_type)) > MAX_INPUT_LENGTH:
        return _input_too_long(source_type)
    try:
        content = read_file_under_roots(file_path, _get_allowed_roots())
    except PathOutsideAllowedRootsError:
        logger.warning("MCP ingest blocked by allowed roots")
        return {
            "success": False,
            "error": "Path is outside allowed directories. "
            "Set OPENETERNAL_MCP_ALLOWED_ROOTS to add trusted paths.",
            "error_code": "permission_denied",
        }
    except FileNotFoundError:
        return {"success": False, "error": "File not found.", "error_code": "not_found"}
    except Exception:
        return {"success": False, "error": "Failed to read file.", "error_code": "internal_error"}

    try:
        now = utc_now_iso()
        evidence = new_evidence(
            content=content,
            source=f"cli:{source_type}:{file_path}",
            captured_at=now,
            ingested_at=now,
            type=source_type,
            metadata_json={"original_path": file_path},
        )
        gate = MemorySafetyGate(trust_context=TrustContext.mcp())
        if gate.check_evidence(evidence).decision == GateDecision.BLOCK:
            logger.warning("MCP ingest blocked by safety gate")
            return {
                "success": False,
                "error": "Safety gate blocked file ingestion.",
                "error_code": "permission_denied",
            }
        with ServiceContext() as ctx:
            return _run_service(ctx, "ingest_evidence", evidence=evidence)
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_recall_person")
def eternal_recall_person(
    person_name: str,
    max_claims: int = 20,
    session_id: str | None = None,
    user_id: str | None = None,
    include_session: bool = False,
    max_session_memories: int = 10,
    include_memory_audit: bool = False,
    track_access: bool = False,
    limit_neighbor_claims: int = 0,
) -> dict[str, Any]:
    """查询人物记忆卡片

    Args:
        person_name: 人物名称
        max_claims: 最大返回 claim 数量
        session_id: 可选，会话 ID；提供后可加载 session context
        user_id: 可选，session memory 用户过滤
        include_session: 是否启用 session 层
        max_session_memories: 最大返回 session memory 数
        include_memory_audit: 是否返回与 base recall 同构的 read-only memory_audit
        track_access: 是否更新返回 claims 的访问统计
        limit_neighbor_claims: 1-hop 图谱邻居 claim 最大数量（0 = 不展开）

    Returns:
        人物记忆卡片字典；返回 claims 会带 memory_level / access_count /
        last_accessed_at 等记忆元数据。默认只读，不更新访问统计；
        若显式开启 track_access，会更新返回 claims 的访问统计并可能触发记忆升级。
        若提供 session_id 且 include_session=True，还会返回 session_memories。
    """
    if len(str(person_name)) > MAX_INPUT_LENGTH:
        return _input_too_long(person_name)
    try:
        with ServiceContext(readonly=not track_access) as ctx:
            return _run_service(
                ctx,
                "recall_person",
                person_name=person_name,
                max_claims=max_claims,
                session_id=session_id,
                user_id=user_id,
                include_session=include_session,
                max_session_memories=max_session_memories,
                include_memory_audit=include_memory_audit,
                track_access=track_access,
                limit_neighbor_claims=limit_neighbor_claims,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_claim_list")
def eternal_claim_list(
    entity_key: str | None = None,
    claim_type: str | None = None,
    memory_level: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """列出 Claims

    Args:
        entity_key: 实体键过滤 (可选)
        claim_type: Claim 类型过滤 (可选)
        memory_level: 记忆层级过滤 (session/working/long_term，可选)
        limit: 最大返回数量 (范围 1-1000)

    Returns:
        Claims 列表
    """
    if entity_key and len(str(entity_key)) > MAX_INPUT_LENGTH:
        return _input_too_long(entity_key)
    if limit < 1 or limit > 1000:
        return _validation_error("limit must be between 1 and 1000")
    try:
        with ServiceContext(readonly=True) as ctx:
            return _run_service(
                ctx,
                "list_claims",
                entity_key=entity_key,
                claim_type=claim_type,
                memory_level=memory_level,
                limit=limit,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_evidence_search")
def eternal_evidence_search(
    query: str,
    source_type: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """搜索 Evidence

    Args:
        query: 搜索关键词
        source_type: 数据源类型过滤 (可选)
        limit: 最大返回数量

    Returns:
        Evidence 列表
    """
    if len(str(query)) > MAX_INPUT_LENGTH:
        return _input_too_long(query)
    try:
        with ServiceContext(readonly=True) as ctx:
            return _run_service(
                ctx,
                "search_evidence",
                query=query,
                source_type=source_type,
                limit=limit,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_graph_neighbors")
def eternal_graph_neighbors(
    claim_id: str,
    depth: int = 1,
    relation_type: str | None = None,
) -> dict[str, Any]:
    """查询 Claim 的图谱邻居

    Args:
        claim_id: 中心 Claim ID
        depth: 遍历深度 (默认 1，即直接邻居，最大 10)
        relation_type: 关系类型过滤 (IMPLIES/CONTRADICTS/RELATED_TO，可选)

    Returns:
        邻居节点和关系列表
    """
    if len(str(claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(claim_id)
    if depth < 1 or depth > 10:
        return _validation_error("depth must be between 1 and 10")
    try:
        with ServiceContext(readonly=True) as ctx:
            return _run_service(
                ctx,
                "graph_neighbors",
                claim_id=claim_id,
                depth=depth,
                relation_type=relation_type,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_graph_explain")
def eternal_graph_explain(
    claim_id: str,
    depth: int = 1,
    relation_type: str | None = None,
) -> dict[str, Any]:
    """解释 Claim 的图谱关系，返回邻居 Claim 及其关系链。

    Args:
        claim_id: 要解释的 Claim ID
        depth: 遍历深度，默认 1（直接邻居）
        relation_type: 可选，按关系类型过滤（如 supports, contradicts）

    Returns:
        包含 explanations 列表的字典，每项含 source/target claim、relation_type、content
    """
    if len(str(claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(claim_id)
    if depth < 1:
        return _validation_error("depth must be >= 1")
    try:
        with ServiceContext(readonly=True) as ctx:
            return _run_service(
                ctx,
                "graph_explain",
                claim_id=claim_id,
                depth=depth,
                relation_type=relation_type,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_graph_explain_conflicts")
def eternal_graph_explain_conflicts(
    claim_id: str,
    depth: int = 1,
) -> dict[str, Any]:
    """解释 Claim 的冲突关系，返回冲突链及冲突分组摘要。

    Args:
        claim_id: 要分析的 Claim ID
        depth: 遍历深度，默认 1

    Returns:
        包含 conflicts 列表和 conflict_groups 分组摘要的字典
    """
    if len(str(claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(claim_id)
    if depth < 1:
        return _validation_error("depth must be >= 1")
    try:
        with ServiceContext(readonly=True) as ctx:
            return _run_service(
                ctx,
                "graph_explain_conflicts",
                claim_id=claim_id,
                depth=depth,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_graph_paths")
def eternal_graph_paths(
    source_claim_id: str,
    target_claim_id: str,
    depth: int = 3,
    max_paths: int = 5,
) -> dict[str, Any]:
    """查找两个 Claim 之间的图路径，揭示它们的关联链。

    Args:
        source_claim_id: 起始 Claim ID
        target_claim_id: 目标 Claim ID
        depth: 最大搜索深度，默认 3（范围 1-10）
        max_paths: 最大返回路径数，默认 5（范围 1-20）

    Returns:
        包含 paths 列表的字典，每条路径为 claim_id 和 relation_type 的序列
    """
    if len(str(source_claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(source_claim_id)
    if len(str(target_claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(target_claim_id)
    if depth < 1 or depth > 10:
        return _validation_error("depth must be between 1 and 10")
    if max_paths < 1 or max_paths > 20:
        return _validation_error("max_paths must be between 1 and 20")
    try:
        with ServiceContext(readonly=True) as ctx:
            return _run_service(
                ctx,
                "graph_paths",
                source_claim_id=source_claim_id,
                target_claim_id=target_claim_id,
                depth=depth,
                max_paths=max_paths,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_tag_person")
def eternal_tag_person(
    evidence_id: str,
    person_key: str,
    remove: bool = False,
) -> dict[str, Any]:
    """标注或取消标注 evidence 与 person 的关联

    Args:
        evidence_id: Evidence UUID
        person_key: 人物键（如 "person:mother"）
        remove: True 则移除关联，False 则添加

    Returns:
        包含 evidence_id、person_key、changed、people 的字典
    """
    if len(str(evidence_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(evidence_id)
    if len(str(person_key)) > MAX_INPUT_LENGTH:
        return _input_too_long(person_key)
    try:
        with ServiceContext() as ctx:
            return _run_service(
                ctx,
                "tag_person",
                evidence_id=evidence_id,
                person_key=person_key,
                remove=remove,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_claim_add")
def eternal_claim_add(
    claim_type: str,
    entity_key: str,
    content: str,
    evidence_id: str,
    confidence: float = 0.9,
) -> dict[str, Any]:
    """手动创建一条 Claim

    Args:
        claim_type: Claim 类型（如 preference, fact, identity, relation 等）
        entity_key: 实体键（如 "person:alice", "user.preference.food"）
        content: Claim 内容（自然语言或 JSON）
        evidence_id: 引用的 Evidence ID（Evidence-First 约束）
        confidence: 置信度 0.0-1.0

    Returns:
        包含 claim_id 和 claim 字典的字典
    """
    if len(str(content)) > MAX_INPUT_LENGTH:
        return _input_too_long(content)
    try:
        with ServiceContext() as ctx:
            return _run_service(
                ctx,
                "add_claim",
                claim_type=claim_type,
                entity_key=entity_key,
                content=content,
                evidence_id=evidence_id,
                confidence=confidence,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


@_register_tool
@audited_mcp_tool("mcp", "eternal_graph_add_relation")
def eternal_graph_add_relation(
    source_claim_id: str,
    target_claim_id: str,
    relation_type: str,
    confidence: float = 0.5,
    evidence_ids: str | None = None,
) -> dict[str, Any]:
    """在两个 Claim 之间创建图关系

    Args:
        source_claim_id: 源 Claim ID
        target_claim_id: 目标 Claim ID
        relation_type: 关系类型（IMPLIES, CONTRADICTS, RELATED_TO）
        confidence: 置信度 0.0-1.0
        evidence_ids: 可选，逗号分隔的 Evidence ID 列表

    Returns:
        包含 relation 信息的字典
    """
    if len(str(source_claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(source_claim_id)
    if len(str(target_claim_id)) > MAX_INPUT_LENGTH:
        return _input_too_long(target_claim_id)
    try:
        with ServiceContext() as ctx:
            return _run_service(
                ctx,
                "add_relation",
                source_claim_id=source_claim_id,
                target_claim_id=target_claim_id,
                relation_type=relation_type,
                confidence=confidence,
                evidence_ids=evidence_ids,
            )
    except Exception as exc:
        return _service_error_to_mcp(exc)


if __name__ == "__main__":
    # 运行 MCP Server (stdio 模式)
    mcp.run(transport="stdio")
