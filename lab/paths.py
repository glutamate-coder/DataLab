"""Stable operation identity, independent of presentation and execution versions."""

from __future__ import annotations

import hashlib
import json
import uuid

from pydantic import BaseModel, ConfigDict, Field


class OperationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    title: str = ""
    params: dict = {}
    inputs: list[str] = ["rows"]
    outputs: list[str] = ["rows"]
    version: int = 1
    token: str = ""

    def model_post_init(self, context):
        if self.kind == "custom" and not self.token:
            self.token = uuid.uuid4().hex


class GroupSpec(BaseModel):
    ops: list[str] = Field(min_length=1)
    title: str


class Selection(BaseModel):
    qid: str
    root_id: str
    op_id: str = ""
    run_id: str = ""


class ArtifactRef(BaseModel):
    run_id: str
    op_id: str
    port: str = "rows"


class DraftRef(BaseModel):
    draft_id: str
    revision: int


class PathState(BaseModel):
    revision: int = 0
    selection: dict = {}
    folded: list[str] = []
    labels: dict[str, str] = {}
    groups: dict = {}
    saved: dict = {}
    cache_budget: int = 512 * 1024**2
    cache: dict = {}


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False
        ).encode()
    ).hexdigest()


def root_key(qid, inputs):
    return digest(
        [
            qid,
            [{k: f.get(k) for k in ("path", "key", "sha", "reader", "source_ref")} for f in inputs],
        ]
    )


def operation_key(parent_key, op):
    return digest([parent_key, op.model_dump(exclude={"title"})])


def common_prefix(chains):
    shared = []
    for level in zip(*chains):
        if len(set(level)) > 1:
            break
        shared.append(level[0])
    return shared


def validate_groups(chain, groups, forks=()):
    if len(set(chain)) != len(chain) or [op for g in groups for op in g] != chain:
        raise ValueError("步骤必须按原顺序包含每个操作一次")
    if any(not g or set(g[:-1]).intersection(forks) for g in groups):
        raise ValueError("不可隐藏分叉点或创建空步骤")
