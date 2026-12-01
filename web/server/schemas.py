"""Pydantic request/response models for the API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# -- Request models --


class IngestFileRequest(BaseModel):
    file_path: str = Field(..., max_length=4096, description="文件绝对路径")
    source_type: str = Field(default="file", max_length=50, description="数据源类型")


class AddClaimRequest(BaseModel):
    claim_type: str = Field(..., max_length=50, description="Claim 类型 (fact/preference/identity/relation)")
    entity_key: str = Field(..., max_length=200, description="实体键 (如 person:alice)")
    content: str = Field(..., max_length=10000, description="Claim 内容")
    evidence_id: str | None = Field(default=None, max_length=100, description="引用的 Evidence ID")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0, description="置信度")


class TagPersonRequest(BaseModel):
    evidence_id: str = Field(..., max_length=100, description="Evidence UUID")
    person_key: str = Field(..., max_length=200, description="人物键 (如 person:mother)")
    remove: bool = Field(default=False, description="True 则移除关联")


class AddRelationRequest(BaseModel):
    source_claim_id: str = Field(..., max_length=100, description="源 Claim ID")
    target_claim_id: str = Field(..., max_length=100, description="目标 Claim ID")
    relation_type: Literal["IMPLIES", "CONTRADICTS", "RELATED_TO"] = Field(
        ..., description="关系类型",
    )
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence_ids: str | None = Field(default=None, max_length=1000, description="逗号分隔的 Evidence ID 列表")


# -- Chat / Conversation models --


class CreateConversationRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    person_key: str | None = Field(default=None, max_length=200)
    memory_mode: Literal["manual", "auto", "batch"] = Field(default="manual")


class UpdateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    memory_mode: Literal["manual", "auto", "batch"] | None = Field(default=None)
    is_pinned: bool | None = Field(default=None, description="Pin conversation to top of list")


class ChatSettingsOverride(BaseModel):
    """Per-message LLM overrides sent from the frontend settings panel."""

    model: str | None = Field(default=None, description="LLM model override")
    system_prompt: str | None = Field(default=None, description="System prompt override")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0, description="Sampling temperature")
    max_tokens: int | None = Field(default=None, ge=256, le=128000, description="Max tokens for response")


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)
    files: list[str] | None = Field(default=None, description="Attached file paths or identifiers")
    settings: ChatSettingsOverride | None = Field(default=None, description="Optional per-message LLM overrides")


# -- Settings models --


class LLMProviderResponse(BaseModel):
    base_url: str
    model: str
    api_key: str | None = Field(default=None, description="脱敏后的 API key")
    temperature: float | None = None
    extra_body: dict | None = None


class LLMSettingsResponse(BaseModel):
    default_provider: str
    providers: dict[str, LLMProviderResponse]


class LLMProviderUpdate(BaseModel):
    base_url: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    extra_body: dict | None = None


class LLMSettingsUpdate(BaseModel):
    default_provider: str = Field(..., min_length=1)
    providers: dict[str, LLMProviderUpdate]


class DreamSettingsResponse(BaseModel):
    trigger_mode: str
    idle_minutes: int
    cron: str
    halflife_days: int


class DreamSettingsUpdate(BaseModel):
    trigger_mode: str = Field(default="manual")
    idle_minutes: int = Field(default=30, ge=1, le=1440)
    cron: str = Field(default="0 3 * * *")
    halflife_days: int = Field(default=180, ge=1, le=3650)


# -- Recall feedback --

class RecallFeedbackRequest(BaseModel):
    claim_id: str = Field(..., min_length=1, description="Target claim ID")
    feedback: Literal["useful", "wrong", "outdated"] = Field(
        ..., description="Feedback signal: useful, wrong, or outdated",
    )


# -- Response envelope --

