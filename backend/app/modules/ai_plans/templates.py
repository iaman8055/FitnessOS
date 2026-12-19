"""Versioned prompt templates (files) and their registration in ``ai_prompt_templates``."""

import hashlib
import json
import uuid
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from string import Template
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.database.session import Database
from app.modules.ai_plans.models import AiPromptTemplate

PROMPTS = Path(__file__).parent / "prompts"
# The active version of each template. Bump the version (new file) for any wording change.
ACTIVE: dict[str, int] = {"workout": 1, "nutrition": 1, "alternatives": 1}


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    key: str
    version: int
    system: str
    user: Template
    checksum: str

    @property
    def label(self) -> str:
        return f"{self.key}.v{self.version}"

    def render(self, **values: str) -> str:
        return self.user.substitute(**values)


@cache
def load(key: str) -> PromptTemplate:
    version = ACTIVE[key]
    raw = (PROMPTS / f"{key}.v{version}.md").read_text(encoding="utf-8")
    _, _, rest = raw.partition("## system")
    system, _, user = rest.partition("## user")
    if not system.strip() or not user.strip():
        raise RuntimeError(f"Prompt template {key}.v{version} needs '## system' and '## user'")
    return PromptTemplate(
        key=key,
        version=version,
        system=system.strip(),
        user=Template(user.strip()),
        checksum=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    )


async def register(db: Database, tpl: PromptTemplate) -> uuid.UUID:
    """Idempotently record (key, version, checksum). A changed file under an already used
    version number is refused, so a request's template reference always means one text."""
    async with db.global_transaction() as s:
        await s.execute(
            insert(AiPromptTemplate)
            .values(id=uuid.uuid4(), key=tpl.key, version=tpl.version, checksum=tpl.checksum)
            .on_conflict_do_nothing(index_elements=["key", "version"])
        )
        row = (
            await s.execute(
                select(AiPromptTemplate.id, AiPromptTemplate.checksum).where(
                    AiPromptTemplate.key == tpl.key, AiPromptTemplate.version == tpl.version
                )
            )
        ).one()
    if row.checksum != tpl.checksum:
        raise RuntimeError(
            f"Prompt template {tpl.label} changed after it was used; add a new version instead"
        )
    template_id: uuid.UUID = row.id
    return template_id


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic schema with ``$ref``s inlined and titles removed (constrained-decoding friendly)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            out = {}
            for k, v in node.items():
                if k == "properties":
                    # Keys here are field names (e.g. a day's ``title``), not annotations.
                    out[k] = {name: walk(prop) for name, prop in v.items()}
                elif k not in ("title", "default"):
                    out[k] = walk(v)
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    result: dict[str, Any] = walk(schema)
    return result


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
