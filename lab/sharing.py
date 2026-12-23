"""One local preview grants at most one direct planning turn, never a project preference."""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass

from . import dataio
from .adaptive import encode

EXPIRED = "样例预览已失效，请重新预览并确认本次要发送的样例。"


def _versions(project, checked=None):
    hashes = {f["path"]: f["sha"] for f in (checked or [])}
    for item in project.info["selected"]:
        name = item["path"]
        if name not in hashes:
            hashes[name] = dataio.sha(project.file(name))
    return hashes


def _target(project, question):
    cfg = project.agent.cfg.v
    return encode(
        [
            project.instance,
            question.strip(),
            project.info["selected"],
            cfg.get("url"),
            cfg.get("model"),
            cfg.get("documents"),
            cfg.get("document_images"),
        ]
    )


def _fingerprint(ctx):
    # Bind the exact reviewed sample, sheet and input identity. Never keep raw rows here.
    data = [(d["name"], d.get("key"), d.get("records")) for d in ctx["datasets"]]
    return hashlib.sha256(encode(data).encode("utf8")).hexdigest()


@dataclass(frozen=True)
class SamplePreview:
    token: str
    target: str
    fingerprint: str
    versions: dict[str, str]
    deadline: float

    @classmethod
    def create(cls, project, query, ctx):
        if (
            not query.strip()
            or not project.agent.cfg.v["enabled"]
            or not any(d.get("records") for d in ctx["datasets"])
        ):
            return None
        return cls(
            secrets.token_hex(24),
            _target(project, query),
            _fingerprint(ctx),
            _versions(project),
            time.monotonic() + 600,
        )

    def verify(self, project, args):
        if (
            set(args) - {"instance", "question", "sample_token", "summary_only"}
            or args.get("summary_only")
            or args.get("sample_token") != self.token
            or args.get("instance") != project.instance
            or time.monotonic() > self.deadline
            or _target(project, args.get("question", "")) != self.target
        ):
            raise ValueError(EXPIRED)

    def check_rows(self, project, question, ctx, checked=None):
        if (
            _target(project, question) != self.target
            or _versions(project, checked) != self.versions
            or time.monotonic() > self.deadline
            or (ctx.get("record_scope") != "summary" and _fingerprint(ctx) != self.fingerprint)
        ):
            raise ValueError(EXPIRED)
