"""Mem0Adapter 单元测试

测试 mem0 → OpenEternal 适配层的核心功能。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from openeternal.adapters.mem0_adapter import (
    Mem0Adapter,
    Mem0Config,
    build_mem0_config_dict,
)
from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.model import Claim, ClaimState, ClaimType


@pytest.fixture
def sample_evidence() -> Evidence:
    """测试用 Evidence"""
    return Evidence(
        id="ev_test_001",
        content="用户说他喜欢披萨，不喜欢西兰花",
        source="test:conversation:001",
        captured_at="2024-01-15T10:00:00Z",
        ingested_at="2024-01-15T10:00:00Z",
        type="chat",
        metadata_json={"user_id": "test_user"},
    )


@pytest.fixture
def mock_mem0() -> MagicMock:
    """模拟 mem0 Memory 实例"""
    mock = MagicMock()
    mock.add.return_value = {
        "results": [
            {
                "id": "mem_001",
                "memory": "用户喜欢披萨",
                "event": "ADD",
                "created_at": "2024-01-15T10:00:00Z",
                "metadata": {"evidence_id": "ev_test_001"},
            },
            {
                "id": "mem_002",
                "memory": "用户不喜欢西兰花",
                "event": "ADD",
                "created_at": "2024-01-15T10:00:00Z",
                "metadata": {"evidence_id": "ev_test_001"},
            },
        ],
        "relations": [],
    }
    mock.search.return_value = {
        "results": [
            {
                "id": "mem_001",
                "memory": "用户喜欢披萨",
                "score": 0.85,
                "created_at": "2024-01-15T10:00:00Z",
            },
        ],
    }
    mock.get_all.return_value = {
        "results": [
            {"id": "mem_001", "memory": "用户喜欢披萨"},
        ],
    }
    return mock


@pytest.fixture
def test_config() -> Mem0Config:
    """测试用配置"""
    return Mem0Config(
        llm_provider="deepseek",
        llm_model="deepseek-chat",
        llm_base_url="https://api.deepseek.com",
        llm_api_key="test-llm-api-key",
        embedder_provider="openai",
        embedder_model="text-embedding-3-small",
        embedder_base_url=None,
        embedder_api_key="test-embedder-api-key",  # 独立的 embedder API Key
        qdrant_path=".openeternal/qdrant_test",
        collection_name="test_memories",
    )


class TestMem0Config:
    """配置相关测试"""

    def test_build_config_dict_deepseek(self, test_config: Mem0Config) -> None:
        """测试 DeepSeek 配置构建"""
        cfg = build_mem0_config_dict(test_config)

        assert cfg["vector_store"]["provider"] == "qdrant"
        assert cfg["vector_store"]["config"]["path"] == ".openeternal/qdrant_test"
        assert cfg["llm"]["provider"] == "deepseek"
        assert cfg["llm"]["config"]["model"] == "deepseek-chat"

    def test_build_config_dict_openrouter(self) -> None:
        """测试 OpenRouter 配置构建"""
        config = Mem0Config(
            llm_provider="openrouter",
            llm_model="stepfun/step-3.5-flash:free",
            llm_base_url="https://openrouter.ai/api",
            llm_api_key="test-llm-key",
            embedder_provider="openai",
            embedder_model="text-embedding-3-small",
            embedder_base_url=None,
            embedder_api_key="test-embedder-key",
            qdrant_path=".openeternal/qdrant",
            collection_name="test",
        )
        cfg = build_mem0_config_dict(config)

        assert cfg["llm"]["provider"] == "openai"  # mem0 通过 OpenAI 兼容接口
        assert "openai_base_url" in cfg["llm"]["config"]

    def test_build_config_dict_ollama(self) -> None:
        """测试 Ollama 配置构建"""
        config = Mem0Config(
            llm_provider="ollama",
            llm_model="llama3",
            llm_base_url="http://localhost:11434",
            llm_api_key=None,
            embedder_provider="ollama",
            embedder_model="nomic-embed-text",
            embedder_base_url="http://localhost:11434",
            embedder_api_key=None,  # Ollama 不需要 API Key
            qdrant_path=".openeternal/qdrant",
            collection_name="test",
        )
        cfg = build_mem0_config_dict(config)

        assert cfg["llm"]["provider"] == "ollama"
        assert cfg["embedder"]["provider"] == "ollama"

    def test_build_config_dict_openrouter_embedder(self) -> None:
        """测试 OpenRouter embedder 配置构建"""
        config = Mem0Config(
            llm_provider="deepseek",
            llm_model="deepseek-chat",
            llm_base_url="https://api.deepseek.com",
            llm_api_key="test-llm-key",
            embedder_provider="openrouter",
            embedder_model="nvidia/llama-nemotron-embed-vl-1b-v2:free",
            embedder_base_url="https://openrouter.ai/api",
            embedder_api_key="test-openrouter-key",
            qdrant_path=".openeternal/qdrant",
            collection_name="test",
        )
        cfg = build_mem0_config_dict(config)

        # OpenRouter 通过 OpenAI 兼容接口
        assert cfg["embedder"]["provider"] == "openai"
        assert cfg["embedder"]["config"]["model"] == "nvidia/llama-nemotron-embed-vl-1b-v2:free"
        assert "openai_base_url" in cfg["embedder"]["config"]


class TestMem0Adapter:
    """适配器核心功能测试"""

    def test_extract_claims_basic(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
        mock_mem0: MagicMock,
    ) -> None:
        """测试基本抽取功能"""
        adapter = Mem0Adapter(test_config)
        adapter._mem0 = mock_mem0  # 注入 mock

        claims = adapter.extract_claims(sample_evidence, user_id="test_user")

        assert len(claims) >= 1
        assert all(c.evidence_ids == ("ev_test_001",) for c in claims)
        assert all(0 <= c.confidence <= 1 for c in claims)

    def test_extract_claims_evidence_binding(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
        mock_mem0: MagicMock,
    ) -> None:
        """测试 Evidence ID 绑定"""
        adapter = Mem0Adapter(test_config)
        adapter._mem0 = mock_mem0

        claims = adapter.extract_claims(sample_evidence)

        for claim in claims:
            assert claim.evidence_ids == ("ev_test_001",)
            assert "mem0_id" in (claim.metadata_json or {})

    def test_extract_claims_defaults_user_id_from_evidence_metadata(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
        mock_mem0: MagicMock,
    ) -> None:
        adapter = Mem0Adapter(test_config)
        adapter._mem0 = mock_mem0

        adapter.extract_claims(sample_evidence)

        assert mock_mem0.add.call_args.kwargs["user_id"] == "test_user"

    def test_extract_claims_confidence_range(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
        mock_mem0: MagicMock,
    ) -> None:
        """测试置信度范围"""
        adapter = Mem0Adapter(test_config)
        adapter._mem0 = mock_mem0

        claims = adapter.extract_claims(sample_evidence)

        for claim in claims:
            assert 0.0 <= claim.confidence <= 1.0

    def test_search_memories(
        self,
        test_config: Mem0Config,
        mock_mem0: MagicMock,
    ) -> None:
        """测试记忆搜索"""
        adapter = Mem0Adapter(test_config)
        adapter._mem0 = mock_mem0

        claims = adapter.search_memories("披萨", user_id="test_user")

        assert len(claims) >= 1
        assert "披萨" in claims[0].content
        assert claims[0].claim_type == ClaimType.PREFERENCE.value
        assert claims[0].entity_key.startswith("user.preference.")
        assert claims[0].entity_key != "search:mem0"
        mock_mem0.search.assert_called_once_with("披萨", user_id="test_user")

    def test_search_memories_falls_back_to_filters_for_new_mem0_signature(
        self,
        test_config: Mem0Config,
    ) -> None:
        adapter = Mem0Adapter(test_config)
        search_result = {
            "results": [
                {
                    "id": "mem_legacy_001",
                    "memory": "用户喜欢披萨",
                    "score": 0.85,
                    "created_at": "2024-01-15T10:00:00Z",
                }
            ],
        }

        class FilterOnlyMem0:
            def __init__(self) -> None:
                self.calls: list[tuple[str, dict[str, str]]] = []

            def search(self, query: str, *, filters: dict[str, str]) -> dict[str, Any]:
                self.calls.append((query, filters))
                return search_result

        filter_only_mem0 = FilterOnlyMem0()
        adapter._mem0 = filter_only_mem0

        claims = adapter.search_memories("披萨", user_id="test_user")

        assert len(claims) == 1
        assert filter_only_mem0.calls == [("披萨", {"user_id": "test_user"})]

    def test_search_memories_retries_with_filters_when_runtime_rejects_top_level_user_id(
        self,
        test_config: Mem0Config,
    ) -> None:
        adapter = Mem0Adapter(test_config)
        search_result = {
            "results": [
                {
                    "id": "mem_retry_001",
                    "memory": "用户喜欢披萨",
                    "score": 0.85,
                    "created_at": "2024-01-15T10:00:00Z",
                }
            ],
        }

        class RuntimeRejectingMem0:
            def __init__(self) -> None:
                self.calls: list[tuple[str, str, dict[str, str] | None]] = []

            def search(
                self,
                query: str,
                *,
                user_id: str | None = None,
                filters: dict[str, str] | None = None,
            ) -> dict[str, Any]:
                self.calls.append((query, user_id or "", filters))
                if user_id is not None:
                    raise ValueError("top-level user_id rejected by runtime")
                assert filters == {"user_id": "test_user"}
                return search_result

        runtime_rejecting_mem0 = RuntimeRejectingMem0()
        adapter._mem0 = runtime_rejecting_mem0

        claims = adapter.search_memories("披萨", user_id="test_user")

        assert len(claims) == 1
        assert runtime_rejecting_mem0.calls == [
            ("披萨", "test_user", None),
            ("披萨", "", {"user_id": "test_user"}),
        ]

    def test_resolve_conflict_higher_confidence(
        self,
        test_config: Mem0Config,
    ) -> None:
        """测试冲突解决：新 Claim 置信度更高"""
        adapter = Mem0Adapter(test_config)

        old_claim = Claim(
            id="claim_001",
            claim_type=ClaimType.PREFERENCE.value,
            entity_key="user.food.preference",
            content="用户喜欢披萨",
            confidence=0.7,
            evidence_ids=["ev_001"],
            state=ClaimState.ACTIVE.value,
            created_at="2024-01-01T00:00:00Z",
        )

        new_claim = Claim(
            id="claim_002",
            claim_type=ClaimType.PREFERENCE.value,
            entity_key="user.food.preference",
            content="用户不喜欢披萨",
            confidence=0.9,
            evidence_ids=["ev_002"],
            state=ClaimState.ACTIVE.value,
            created_at="2024-01-15T00:00:00Z",
        )

        resolved = adapter.resolve_conflict(old_claim, new_claim)

        # 新 Claim 置信度更高，应成为主导
        assert resolved.id == "claim_002"
        assert resolved.state == ClaimState.ACTIVE.value
        assert "conflict_resolution" in (resolved.metadata_json or {})

    def test_resolve_conflict_lower_confidence(
        self,
        test_config: Mem0Config,
    ) -> None:
        """测试冲突解决：旧 Claim 置信度更高"""
        adapter = Mem0Adapter(test_config)

        old_claim = Claim(
            id="claim_001",
            claim_type=ClaimType.PREFERENCE.value,
            entity_key="user.food.preference",
            content="用户喜欢披萨",
            confidence=0.9,
            evidence_ids=["ev_001"],
            state=ClaimState.ACTIVE.value,
            created_at="2024-01-01T00:00:00Z",
        )

        new_claim = Claim(
            id="claim_002",
            claim_type=ClaimType.PREFERENCE.value,
            entity_key="user.food.preference",
            content="用户不喜欢披萨",
            confidence=0.7,
            evidence_ids=["ev_002"],
            state=ClaimState.ACTIVE.value,
            created_at="2024-01-15T00:00:00Z",
        )

        resolved = adapter.resolve_conflict(old_claim, new_claim)

        # 旧 Claim 置信度更高，新 Claim 应被标记为需要审核
        assert resolved.id == "claim_002"
        assert resolved.state == ClaimState.FLAGGED.value
        assert (resolved.metadata_json or {}).get("conflict_resolution", {}).get(
            "strategy"
        ) == "annotate"

    def test_infer_claim_metadata_preference(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        """测试 Claim 类型推断：偏好"""
        adapter = Mem0Adapter(test_config)

        claim_type, entity_key = adapter._infer_claim_metadata(
            "用户喜欢吃辣的食物",
            sample_evidence,
        )

        assert claim_type == ClaimType.PREFERENCE.value
        assert entity_key.startswith("user.preference.")
        assert entity_key != "user.preference.generic"

    def test_infer_claim_metadata_identity(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        """测试 Claim 类型推断：身份"""
        adapter = Mem0Adapter(test_config)

        claim_type, entity_key = adapter._infer_claim_metadata(
            "我是一名软件工程师",
            sample_evidence,
        )

        assert claim_type == ClaimType.IDENTITY.value
        assert entity_key.startswith("user.identity.")
        assert entity_key != "user.identity.generic"

    def test_infer_claim_metadata_identity_name_in_chinese(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        adapter = Mem0Adapter(test_config)

        claim_type, entity_key = adapter._infer_claim_metadata(
            "我的名字是张三",
            sample_evidence,
        )

        assert claim_type == ClaimType.IDENTITY.value
        assert entity_key.startswith("user.identity.")
        assert entity_key != "user.identity.generic"

    def test_infer_claim_metadata_relation(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        adapter = Mem0Adapter(test_config)

        claim_type, entity_key = adapter._infer_claim_metadata(
            "我的朋友是张三",
            sample_evidence,
        )

        assert claim_type == ClaimType.RELATION.value
        assert entity_key.startswith("user.relation.")
        assert entity_key != "user.relation.generic"

    def test_infer_claim_metadata_boundary(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        """测试 Claim 类型推断：边界"""
        adapter = Mem0Adapter(test_config)

        claim_type, entity_key = adapter._infer_claim_metadata(
            "不要在晚上9点后给我打电话",
            sample_evidence,
        )

        assert claim_type == ClaimType.BOUNDARY.value
        assert entity_key.startswith("user.boundary.")
        assert entity_key != "user.boundary.generic"

    def test_infer_claim_metadata_uses_distinct_preference_keys_for_distinct_topics(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        adapter = Mem0Adapter(test_config)

        _, pizza_key = adapter._infer_claim_metadata("喜欢披萨", sample_evidence)
        _, broccoli_key = adapter._infer_claim_metadata("不喜欢西兰花", sample_evidence)

        assert pizza_key.startswith("user.preference.")
        assert broccoli_key.startswith("user.preference.")
        assert pizza_key != broccoli_key

    def test_infer_claim_metadata_clusters_same_preference_topic_across_polarity(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        adapter = Mem0Adapter(test_config)

        _, like_key = adapter._infer_claim_metadata("喜欢披萨", sample_evidence)
        _, dislike_key = adapter._infer_claim_metadata("不喜欢披萨", sample_evidence)

        assert like_key == dislike_key


class TestMem0AdapterIntegration:
    """集成测试（需要真实 mem0 环境，标记为 skip）"""

    @pytest.mark.skip(reason="需要真实 mem0 环境")
    def test_real_extract_claims(self, sample_evidence: Evidence) -> None:
        """真实环境抽取测试"""
        adapter = Mem0Adapter.from_env()
        claims = adapter.extract_claims(sample_evidence)

        assert len(claims) >= 1
        assert all(c.evidence_ids == (sample_evidence.id,) for c in claims)

    @pytest.mark.skip(reason="需要真实 mem0 环境")
    def test_real_search_memories(self) -> None:
        """真实环境搜索测试"""
        adapter = Mem0Adapter.from_env()
        claims = adapter.search_memories("披萨")

        assert isinstance(claims, list)


class TestClaimConversion:
    """Claim ↔ mem0 memory 转换测试"""

    def test_convert_item_to_claim(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        """测试单个 mem0 item 转换为 Claim"""
        adapter = Mem0Adapter(test_config)

        item = {
            "id": "mem_001",
            "memory": "用户喜欢披萨",
            "event": "ADD",
            "created_at": "2024-01-15T10:00:00Z",
            "metadata": {"source_type": "chat"},
        }

        claim = adapter._convert_item_to_claim(item, sample_evidence)

        assert claim is not None
        assert claim.content == "用户喜欢披萨"
        assert claim.claim_type == ClaimType.PREFERENCE.value
        assert claim.entity_key.startswith("user.preference.")
        assert claim.entity_key != "user.preference.generic"
        assert claim.created_at == "2024-01-15T10:00:00Z"
        assert claim.evidence_ids == ("ev_test_001",)
        assert claim.metadata_json is not None
        assert claim.metadata_json.get("source_type") == "chat"
        assert claim.metadata_json.get("mem0_id") == "mem_001"
        assert claim.metadata_json.get("mem0", {}).get("id") == "mem_001"
        assert claim.metadata_json.get("mem0", {}).get("event") == "ADD"

    def test_mem0_item_delete_maps_to_superseded_state(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        adapter = Mem0Adapter(test_config)
        item = {
            "id": "mem_003",
            "memory": "用户喜欢披萨",
            "event": "DELETE",
            "created_at": "2024-01-16T10:00:00Z",
            "metadata": {"source_type": "chat"},
        }

        claim = adapter._convert_item_to_claim(item, sample_evidence)

        assert claim is not None
        assert claim.state == ClaimState.SUPERSEDED.value

    def test_mem0_item_empty_content(
        self,
        test_config: Mem0Config,
        sample_evidence: Evidence,
    ) -> None:
        """测试空内容的 mem0 item"""
        adapter = Mem0Adapter(test_config)

        item = {"id": "mem_001", "memory": "", "event": "ADD"}

        claim = adapter._convert_item_to_claim(item, sample_evidence)

        assert claim is None
