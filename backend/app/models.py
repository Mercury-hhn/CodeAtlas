from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class IndexRepoRequest(BaseModel):
    root_path: str = Field(..., min_length=1, description="Absolute local path to repository")
    name: str | None = Field(default=None, description="Optional display alias")


class IndexRepoResponse(BaseModel):
    repo_id: str
    name: str
    root_path: str
    status: str


class ExplainRequest(BaseModel):
    node_id: str = Field(..., min_length=1)
    mode: str = Field(default="architecture")
    persona: str = Field(default="engineer", pattern="^(beginner|engineer)$")
    force_refresh: bool = Field(default=False)


class AnnotateRequest(BaseModel):
    path: str = Field(..., min_length=1)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    node_id: str | None = Field(default=None)
    persona: str = Field(default="engineer", pattern="^(beginner|engineer)$")
    force_refresh: bool = Field(default=False)


class LlmSettingsUpdateRequest(BaseModel):
    provider_preset: str = Field(default="deepseek")
    base_url: str = Field(default="")
    api_key: str | None = Field(default=None)
    clear_api_key: bool = Field(default=False)
    chat_model: str = Field(..., min_length=1)
    fast_model: str | None = Field(default=None)
    enabled: bool = Field(default=True)


class LlmTestRequest(BaseModel):
    provider_preset: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    chat_model: str | None = None


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)
    persona: str = Field(default="beginner", pattern="^(beginner|engineer)$")
    history: list[dict[str, str]] = Field(default_factory=list)
    pinned_node_ids: list[str] = Field(default_factory=list)


class DrillEvaluateRequest(BaseModel):
    topic_id: str = Field(..., min_length=1)
    round_level: int = Field(..., ge=1, le=4)
    user_answer: str = Field(..., min_length=2, max_length=3000)


class CustomDrillRequest(BaseModel):
    node_id: str = Field(..., min_length=1)


class StarScriptRequest(BaseModel):
    topic_id: str | None = Field(default=None)


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    repo_ids: list[str] = Field(..., min_length=2)
    description: str = Field(default="")


class ExportContextRequest(BaseModel):
    mode: str = Field(default="subgraph", pattern="^(subgraph|impact|git_diff|tour|audit)$")
    node_ids: list[str] = Field(default_factory=list)
    format: str = Field(default="agent_md", pattern="^(agent_md|architecture_md|mermaid)$")
    title: str | None = None
    git_target: str | None = None


class AnnotationItem(BaseModel):
    line: int
    text: str
    kind: str = "summary"


class AnnotateResponse(BaseModel):
    path: str
    source: str  # llm | ast_fallback
    cached: bool
    annotations: list[AnnotationItem]


class RepoStatusResponse(BaseModel):
    repo_id: str
    name: str
    status: str
    stage: str
    progress: int
    scanned_files: int
    parsed_files: int
    node_count: int
    edge_count: int
    duration_ms: int
    languages: dict[str, int] = Field(default_factory=dict)
    confidence_counts: dict[str, int] = Field(default_factory=dict)
    error_message: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)
