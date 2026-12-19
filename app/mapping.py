from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError


class Canonical(BaseModel):
    kind: Literal["customer", "ticket"]
    customer_id: str = Field(min_length=1, max_length=128)
    ticket_id: str | None = Field(None, min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=256)
    status: Literal["open", "closed"]
    updated: AwareDatetime


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = ""
    default: str | None = None
    transform: Literal["text", "lower", "upper", "timestamp", "integer"] = "text"
    values: dict[str, str] = {}


class Rules(BaseModel):
    fields: dict[
        Literal["kind", "customer_id", "ticket_id", "title", "status", "updated"], Rule
    ]


def transform(payload, rules):
    data = {}
    errors = {}
    missing = []
    warnings = []
    for key, r in rules.fields.items():
        value = payload
        for part in r.source.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if value is None:
            if r.default is None:
                missing.append(key)
                continue
            value = r.default
            warnings.append("default " + key)
        try:
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise ValueError()
            value = str(value).strip()
            if r.values:
                value = r.values[value]
            if r.transform == "timestamp":
                d = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if not d.tzinfo:
                    raise ValueError()
                value = d.astimezone(timezone.utc).isoformat()
            elif r.transform == "integer":
                value = str(int(value))
            elif r.transform == "lower":
                value = value.lower()
            elif r.transform == "upper":
                value = value.upper()
            data[key] = value
        except (ValueError, KeyError, OverflowError):
            errors[key] = "invalid value"
    if (
        data.get("kind") == "ticket"
        and not data.get("ticket_id")
        and "ticket_id" not in missing
    ):
        missing.append("ticket_id")
    try:
        data = Canonical.model_validate(data).model_dump(mode="json")
    except ValidationError as e:
        for issue in e.errors():
            field = str(issue["loc"][0])
            if (
                issue["type"] == "missing"
                and field not in missing
                and field not in errors
            ):
                missing.append(field)
            errors.setdefault(field, issue["type"])
    return dict(
        original=payload,
        transformed=data,
        valid=not errors and not missing,
        missing=missing,
        errors=errors,
        warnings=warnings,
    )
