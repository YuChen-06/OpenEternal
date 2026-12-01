"""mem0 → OpenEternal 适配层

将 mem0 的记忆管理能力适配到 OpenEternal 的 Claim/Evidence 体系。

参考文档：
- tracked `plans/` 与 `tests/manual/README.md` 中当前有效的 mem0 / live-runner 治理口径
"""

from __future__ import annotations

import hashlib
import inspect
import os
import re
from dataclasses import dataclass, replace
from typing import Any

from dotenv import load_dotenv

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.confidence import ConfidenceEvaluator
from openeternal.core.memory.model import Claim, ClaimState, ClaimType
from openeternal.infrastructure.config import load_llm_config as _load_toml_llm
from openeternal.infrastructure.paths import get_qdrant_path
from openeternal.utils.ids import uuid7_str
from openeternal.utils.time import utc_now_iso


@dataclass
class Mem0Config:
    """mem0 配置

    注意：LLM 和 Embedder 可以使用不同的 provider，因此需要独立的 API Key。
    例如：LLM 用 DeepSeek，Embedder 用 OpenAI。
    """

    llm_provider: str
    llm_model: str
    llm_base_url: str | None
    llm_api_key: str | None
    embedder_provider: str
    embedder_model: str
    embedder_base_url: str | None
    embedder_api_key: str | None  # 独立的 embedder API Key
    qdrant_path: str
    collection_name: str


def _load_toml_config() -> dict[str, str | None] | None:
    """Try to load LLM settings from config.toml. Returns None on failure."""
    try:
        llm = _load_toml_llm()
    except (FileNotFoundError, ValueError, OSError):
        return None
    return {
        "provider": llm.provider,
        "base_url": llm.base_url,
        "model": llm.model,
        "api_key": llm.api_key,
    }


def load_mem0_config() -> Mem0Config:
    """从环境变量加载 mem0 配置，环境变量未设置时回退到 config.toml"""
    load_dotenv(override=False)

    toml_llm = _load_toml_config()

    # LLM 配置：env var > config.toml > hardcoded defaults
    llm_provider = (
        os.getenv("OPENETERNAL_MEM0_LLM_PROVIDER")
        or (toml_llm["provider"] if toml_llm else None)
        or "deepseek"
    )
    llm_model = (
        os.getenv("OPENETERNAL_MEM0_LLM_MODEL")
        or (toml_llm["model"] if toml_llm else None)
        or "deepseek-chat"
    )
    llm_base_url = (
        os.getenv("OPENETERNAL_MEM0_LLM_BASE_URL")
        or os.getenv("DEEPSEEK_API_BASE")
        or (toml_llm["base_url"] if toml_llm else None)
        or "https://api.deepseek.com"
    )
    llm_api_key = (
        os.getenv("OPENETERNAL_MEM0_LLM_API_KEY")
        or os.getenv("DEEPSEEK_API_KEY")
        or (toml_llm["api_key"] if toml_llm else None)
    )

    # Embedder 配置：默认使用 OpenRouter（免费 embed 模型）
    # 可选：openai（需要 OPENAI_API_KEY）或 ollama（本地）
    embedder_provider = os.getenv("OPENETERNAL_MEM0_EMBEDDER_PROVIDER", "openrouter")
    embedder_model = os.getenv("OPENETERNAL_MEM0_EMBEDDER_MODEL", "qwen/qwen3-embedding-8b")
    embedder_base_url = os.getenv("OPENETERNAL_MEM0_EMBEDDER_BASE_URL")
    # Embedder API Key：独立于 LLM API Key
    # 优先级：MEM0 专用 > 通用 OPENROUTER > 项目级 OPENROUTER
    embedder_api_key = (
        os.getenv("OPENETERNAL_MEM0_EMBEDDER_API_KEY")
        or os.getenv("OPENROUTER_API_KEY")
        or os.getenv("OPENETERNAL_OPENROUTER_API_KEY")
        or os.getenv("OPENAI_API_KEY")
    )

    # Qdrant 配置：默认使用 Data Root 下的本地路径
    qdrant_path = str(get_qdrant_path())
    collection_name = os.getenv("OPENETERNAL_MEM0_COLLECTION", "openeternal_memories")

    return Mem0Config(
        llm_provider=llm_provider,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
        llm_api_key=llm_api_key,
        embedder_provider=embedder_provider,
        embedder_model=embedder_model,
        embedder_base_url=embedder_base_url,
        embedder_api_key=embedder_api_key,
        qdrant_path=qdrant_path,
        collection_name=collection_name,
    )


def build_mem0_config_dict(config: Mem0Config) -> dict[str, Any]:
    """构建 mem0 Memory.from_config() 所需的配置字典

    参考 plan-mem0-integration-poc.md 附录 A 和 mem0 OSS LLM.md
    """
    cfg: dict[str, Any] = {
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "path": config.qdrant_path,
                "collection_name": config.collection_name,
                "on_disk": True,
            },
        },
    }

    # LLM 配置
    if config.llm_provider == "deepseek":
        cfg["llm"] = {
            "provider": "deepseek",
            "config": {
                "model": config.llm_model,
                "deepseek_base_url": config.llm_base_url,
                "api_key": config.llm_api_key,
            },
        }
    elif config.llm_provider == "openai":
        cfg["llm"] = {
            "provider": "openai",
            "config": {
                "model": config.llm_model,
                "api_key": config.llm_api_key,
            },
        }
    elif config.llm_provider == "openrouter":
        cfg["llm"] = {
            "provider": "openai",  # mem0 通过 OpenAI 兼容接口使用 OpenRouter
            "config": {
                "model": config.llm_model,
                "openai_base_url": config.llm_base_url or "https://openrouter.ai/api",
                "api_key": config.llm_api_key,
            },
        }
    elif config.llm_provider == "ollama":
        cfg["llm"] = {
            "provider": "ollama",
            "config": {
                "model": config.llm_model,
                "ollama_base_url": config.llm_base_url or "http://localhost:11434",
            },
        }
    else:
        raise ValueError(f"Unsupported mem0 LLM provider: {config.llm_provider}")

    # Embedder 配置（独立 API Key）
    if config.embedder_provider == "openai":
        if not config.embedder_api_key:
            raise ValueError(
                "embedder_api_key is required for OpenAI embedder. "
                "Set OPENETERNAL_MEM0_EMBEDDER_API_KEY or OPENAI_API_KEY."
            )
        cfg["embedder"] = {
            "provider": "openai",
            "config": {
                "model": config.embedder_model,
                "api_key": config.embedder_api_key,
            },
        }
    elif config.embedder_provider == "ollama":
        cfg["embedder"] = {
            "provider": "ollama",
            "config": {
                "model": config.embedder_model,
                "ollama_base_url": config.embedder_base_url or "http://localhost:11434",
            },
        }
    elif config.embedder_provider == "openrouter":
        if not config.embedder_api_key:
            raise ValueError(
                "embedder_api_key is required for OpenRouter embedder. "
                "Set OPENETERNAL_MEM0_EMBEDDER_API_KEY or OPENROUTER_API_KEY."
            )
        # mem0 OpenAI embedder 会拼接 /embeddings，所以 base_url 要到 /v1
        base_url = config.embedder_base_url or "https://openrouter.ai/api/v1"
        cfg["embedder"] = {
            "provider": "openai",  # mem0 通过 OpenAI 兼容接口使用 OpenRouter
            "config": {
                "model": config.embedder_model,
                "openai_base_url": base_url,
                "api_key": config.embedder_api_key,
            },
        }
    else:
        raise ValueError(f"Unsupported mem0 embedder provider: {config.embedder_provider}")

    return cfg


class Mem0Adapter:
    """mem0 → OpenEternal 适配层

    核心职责：
    1. 调用 mem0.add() 从 Evidence 抽取 facts
    2. 将 mem0 memory 转换为 Claim
    3. 注入 evidence_ids 绑定
    4. 计算并注入 confidence
    """

    def __init__(self, config: Mem0Config | None = None) -> None:
        """初始化 mem0 实例

        Args:
            config: mem0 配置，默认从环境变量加载
        """
        self._config = config or load_mem0_config()
        self._mem0 = None  # 延迟初始化
        self._confidence_evaluator = ConfidenceEvaluator()

    def _ensure_mem0(self) -> Any:
        """延迟初始化 mem0 Memory 实例"""
        if self._mem0 is None:
            from mem0 import Memory

            config_dict = build_mem0_config_dict(self._config)
            self._mem0 = Memory.from_config(config_dict)
        return self._mem0

    @classmethod
    def from_env(cls) -> Mem0Adapter:
        """从环境变量创建适配器"""
        return cls(load_mem0_config())

    def extract_claims(
        self,
        evidence: Evidence,
        *,
        user_id: str | None = None,
        infer: bool = True,
    ) -> list[Claim]:
        """从 Evidence 抽取 Claim

        关键步骤：
        1. 调用 mem0.add() 抽取 facts
        2. 将 mem0 memory 转换为 Claim
        3. 注入 evidence_ids 绑定
        4. 计算并注入 confidence

        Args:
            evidence: 源 Evidence 对象
            user_id: 会话标识；若未显式提供，则优先取 Evidence.metadata_json.user_id
            infer: 是否启用 mem0 的推断能力

        Returns:
            抽取的 Claim 列表
        """
        mem0 = self._ensure_mem0()
        resolved_user_id = user_id or str(evidence.metadata_json.get("user_id") or "default")

        # 构造 mem0.add() 所需的消息格式
        messages = [{"role": "user", "content": evidence.content}]

        # 调用 mem0.add() 抽取 facts
        # metadata 中保存 Evidence ID 以便后续绑定
        try:
            result = mem0.add(
                messages,
                user_id=resolved_user_id,
                metadata={
                    "evidence_id": evidence.id,
                    "ingested_at": evidence.ingested_at,
                    "captured_at": evidence.captured_at,
                },
                run_id=f"run:{uuid7_str()}",
                agent_id="openeternal",
                enable_infer=infer,
            )
        except TypeError:
            # Backward-compat for mem0 versions without `enable_infer`
            result = mem0.add(
                messages,
                user_id=resolved_user_id,
                metadata={
                    "evidence_id": evidence.id,
                    "ingested_at": evidence.ingested_at,
                    "captured_at": evidence.captured_at,
                },
                run_id=f"run:{uuid7_str()}",
                agent_id="openeternal",
            )

        # 解析 mem0 返回，转换为 Claim
        claims: list[Claim] = []
        for item in result.get("results", []):
            claim = self._convert_item_to_claim(item, evidence)
            if claim:
                claims.append(claim)

        # 计算 confidence 并注入
        evaluated: list[Claim] = []
        for c in claims:
            evaluated.append(self._evaluate_confidence(c, evidence))

        return evaluated

    def _infer_claim_metadata(
        self,
        text: str,
        evidence: Evidence | None = None,
    ) -> tuple[str, str]:
        """推断 claim_type 与 entity_key（保留最小规则，但避免 generic bucket 误聚类）"""
        t = text.lower()
        if any(
            kw in t
            for kw in [
                "喜欢",
                "不喜欢",
                "爱",
                "讨厌",
                "like",
                "love",
                "hate",
                "prefer",
                "dislike",
            ]
        ):
            claim_type = ClaimType.PREFERENCE.value
            return (claim_type, self._infer_entity_key(text, claim_type))
        if any(kw in t for kw in ["不要", "请勿", "不可以", "after 9", "9点后", "21:00"]):
            claim_type = ClaimType.BOUNDARY.value
            return (claim_type, self._infer_entity_key(text, claim_type))
        if any(
            kw in t
            for kw in [
                "我是",
                "我叫",
                "我的名字是",
                "名字是",
                "我在",
                "住在",
                "邮箱",
                "email",
                "地址",
                "address",
                "电话",
                "phone",
                "软件工程师",
                "engineer",
                "student",
                "name is",
                "live in",
                "lives in",
            ]
        ):
            claim_type = ClaimType.IDENTITY.value
            return (claim_type, self._infer_entity_key(text, claim_type))
        if any(
            kw in t
            for kw in [
                "朋友",
                "同事",
                "同学",
                "妈妈",
                "母亲",
                "父亲",
                "老师",
                "导师",
                "mentor",
                "manager",
                "friend",
                "colleague",
                "coworker",
                "classmate",
                "mother",
                "father",
                "teacher",
                "works with",
            ]
        ):
            claim_type = ClaimType.RELATION.value
            return (claim_type, self._infer_entity_key(text, claim_type))
        claim_type = ClaimType.OPINION.value
        return (claim_type, self._infer_entity_key(text, claim_type))

    def _infer_entity_key(self, text: str, claim_type: str) -> str:
        generic_keys = {
            ClaimType.PREFERENCE.value: "user.preference.generic",
            ClaimType.IDENTITY.value: "user.identity.generic",
            ClaimType.RELATION.value: "user.relation.generic",
            ClaimType.BOUNDARY.value: "user.boundary.generic",
            ClaimType.OPINION.value: "user.opinion.generic",
        }
        generic_key = generic_keys.get(claim_type, "user.opinion.generic")
        prefix = generic_key.removesuffix(".generic")
        topic_source = self._extract_entity_topic_source(text, claim_type)
        topic_anchor = self._stable_entity_topic_anchor(topic_source)
        if not topic_anchor:
            return generic_key
        return f"{prefix}.{topic_anchor}"

    def _extract_entity_topic_source(self, text: str, claim_type: str) -> str:
        normalized = str(text or "").strip().casefold()
        if not normalized:
            return ""

        cleanup_patterns: dict[str, tuple[str, ...]] = {
            ClaimType.PREFERENCE.value: (
                r"^(?:用户说(?:他|她)?|用户表示|用户提到)\s*",
                r"\b(?:i|user|he|she|they)\b",
                r"(?:不喜欢|喜欢|喜歡|爱|愛|讨厌|討厭|偏好|更喜欢|更喜歡|想吃|吃|喝)",
                r"\b(?:do not like|don't like|dislike|like|love|hate|prefer|enjoy)\b",
            ),
            ClaimType.IDENTITY.value: (
                r"^(?:用户说(?:他|她)?|用户表示|用户提到)\s*",
                r"(?:我是一名|我是|我叫|我的名字是|名字是|我的邮箱是|我的地址在|我的电话是|住在)",
                r"\b(?:my name is|name is|i am an|i am a|i am|"
                r"i'm an|i'm a|i'm|email is|address is|"
                r"phone is|live in|lives in)\b",
            ),
            ClaimType.RELATION.value: (
                r"^(?:用户说(?:他|她)?|用户表示|用户提到)\s*",
                r"(?:我的)",
                r"\b(?:my)\b",
            ),
            ClaimType.BOUNDARY.value: (
                r"^(?:用户说(?:他|她)?|用户表示|用户提到)\s*",
                r"(?:不要|请勿|不可以|别|禁止)",
                r"\b(?:please do not|please don't|do not|don't|never)\b",
            ),
            ClaimType.OPINION.value: (
                r"^(?:用户说(?:他|她)?|用户表示|用户提到)\s*",
                r"(?:我觉得|我认为|我感觉)",
                r"\b(?:i think|i believe|i feel)\b",
            ),
        }
        for pattern in cleanup_patterns.get(claim_type, ()):
            normalized = re.sub(pattern, " ", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"[^\w\u4e00-\u9fff]+", " ", normalized, flags=re.UNICODE)
        normalized = re.sub(r"\s+", " ", normalized).strip(" ._-")
        return normalized

    def _stable_entity_topic_anchor(self, topic_source: str) -> str:
        normalized = str(topic_source or "").strip()
        if not normalized:
            return ""
        if re.search(r"[\u4e00-\u9fff]", normalized):
            digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:10]
            return f"h{digest}"

        stopwords = {
            "a",
            "an",
            "and",
            "are",
            "at",
            "be",
            "for",
            "i",
            "in",
            "is",
            "it",
            "me",
            "my",
            "of",
            "on",
            "or",
            "that",
            "the",
            "this",
            "to",
            "user",
            "very",
        }
        tokens = [token for token in re.findall(r"[a-z0-9]+", normalized) if token not in stopwords]
        if not tokens:
            return ""
        return "_".join(tokens[:6])

    def _build_mem0_metadata(self, item: dict[str, Any]) -> dict[str, Any] | None:
        md: dict[str, Any] = {}
        if isinstance(item.get("metadata"), dict):
            md.update(item["metadata"])
        if item.get("id") is not None:
            md["mem0_id"] = item.get("id")
        if item.get("event") is not None:
            md["mem0_event"] = item.get("event")

        mem0_meta: dict[str, Any] = {}
        for key in ("id", "event", "score", "updated_at"):
            if item.get(key) is not None:
                mem0_meta[key] = item.get(key)
        if mem0_meta:
            md["mem0"] = mem0_meta
        return md or None

    def search_memories(self, query: str, *, user_id: str = "default") -> list[Claim]:
        """通过 mem0 搜索相关记忆并转换为 Claim 列表（只做最小映射以便测试）"""
        mem0 = self._ensure_mem0()
        result = self._search_mem0_memories(mem0, query=query, user_id=user_id)
        claims: list[Claim] = []
        for item in result.get("results", []):
            content = item.get("memory", "")
            if not content:
                continue
            claim_type, entity_key = self._infer_claim_metadata(content)
            claims.append(
                Claim(
                    id=f"claim:{uuid7_str()}",
                    claim_type=claim_type,
                    entity_key=entity_key,
                    content=content,
                    confidence=min(max(float(item.get("score", 0.5)), 0.0), 1.0),
                    evidence_ids=("mem0:search",),
                    state=ClaimState.ACTIVE.value,
                    created_at=item.get("created_at", utc_now_iso()),
                    metadata_json=self._build_mem0_metadata(item),
                    memory_level="working",
                    last_accessed_at="",
                    access_count=0,
                )
            )
        return claims

    def _search_mem0_memories(
        self,
        mem0: Any,
        *,
        query: str,
        user_id: str,
    ) -> dict[str, Any]:
        search_fn = mem0.search
        supports_filters = self._mem0_search_supports_filters(search_fn)
        if self._mem0_search_prefers_top_level_user_id(search_fn):
            try:
                return search_fn(query, user_id=user_id)  # type: ignore[no-any-return]
            except (TypeError, ValueError):
                if not supports_filters:
                    raise
        if supports_filters:
            return search_fn(query, filters={"user_id": user_id})  # type: ignore[no-any-return]
        return search_fn(query, user_id=user_id)  # type: ignore[no-any-return]

    def _mem0_search_prefers_top_level_user_id(self, search_fn: Any) -> bool:
        try:
            parameters = inspect.signature(search_fn).parameters
        except (TypeError, ValueError):
            return True
        if "user_id" in parameters:
            return True
        return "filters" not in parameters

    def _mem0_search_supports_filters(self, search_fn: Any) -> bool:
        try:
            parameters = inspect.signature(search_fn).parameters
        except (TypeError, ValueError):
            return False
        return "filters" in parameters

    def resolve_conflict(self, old_claim: Claim, new_claim: Claim) -> Claim:
        """基于置信度的简单冲突解决策略：
        - 新 Claim 置信度更高：直接作为主导（ACTIVE），并在 metadata 标注来源
        - 否则：保留新 Claim 但标记为 FLAGGED，并记录冲突注解
        """
        if new_claim.confidence > old_claim.confidence:
            md = dict(new_claim.metadata_json or {})
            md["conflict_resolution"] = {"strategy": "promote", "reason": "higher_confidence"}
            return replace(new_claim, state=ClaimState.ACTIVE.value, metadata_json=md)
        else:
            md = dict(new_claim.metadata_json or {})
            md["conflict_resolution"] = {"strategy": "annotate", "reason": "lower_confidence"}
            return replace(new_claim, state=ClaimState.FLAGGED.value, metadata_json=md)

    def _convert_item_to_claim(self, item: dict[str, Any], evidence: Evidence) -> Claim | None:
        """将单个 mem0 memory item 转换为 Claim"""
        memory_content = item.get("memory", "")
        if not memory_content:
            return None

        claim_type, entity_key = self._infer_claim_metadata(memory_content, evidence)

        claim = Claim(
            id=f"claim:{uuid7_str()}",
            claim_type=claim_type,
            entity_key=entity_key,
            content=memory_content,
            confidence=0.5,
            evidence_ids=(evidence.id,),
            state=self._mem0_event_to_claim_state(item.get("event")),
            created_at=str(item.get("created_at") or utc_now_iso()),
            metadata_json=self._build_mem0_metadata(item),
            memory_level="working",
            last_accessed_at="",
            access_count=0,
            expires_at=None,
            promoted_from=None,
        )
        return claim

    def _mem0_event_to_claim_state(self, event: Any) -> str:
        normalized = str(event or "").upper()
        if normalized == "DELETE":
            return ClaimState.SUPERSEDED.value
        return ClaimState.ACTIVE.value

    def _evaluate_confidence(
        self,
        claim: Claim,
        evidence: Evidence,
        existing_claims: list[Claim] | None = None,
    ) -> Claim:
        """评估并更新 Claim 的置信度

        组合因素：
        - 文本匹配/字段吻合
        - 证据新鲜度/稳定度
        - 语义重复度（可选）
        """
        evaluator = self._confidence_evaluator
        evaluation = evaluator.evaluate(
            claim=claim,
            evidence=evidence,
            existing_claims=existing_claims or [],
        )
        md = dict(claim.metadata_json or {})
        md["confidence_tier"] = evaluation.tier
        return replace(claim, confidence=evaluation.confidence, metadata_json=md)
