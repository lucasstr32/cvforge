"""Checks the model's answer against the stored schema with Pydantic models built from it.

Harmless slips are fixed without a retry: a value whose status is not `found` is cleared, and a
date's `end` is cleared when it is `ongoing`. A date that is not `YYYY` or `YYYY-MM`, or an end
before the start, is invalid. Error texts hold a location and a message, never the input value.
"""

import re
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    create_model,
    field_validator,
    model_validator,
)

from reports_core.extraction.wire import leaf_kind

_DATE = re.compile(r"^(\d{4})(?:-(0[1-9]|1[0-2]))?$")
Status = Literal["found", "not_in_cv", "not_applicable"]


class InvalidExtraction(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__(f"{len(errors)} errors")
        self.errors = errors  # "location: message" lines, safe to send back to the model


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextValue(_Closed):
    value: str | None
    status: Status

    @model_validator(mode="before")
    @classmethod
    def _clear_unless_found(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("status") != "found":
            return {**data, "value": None}
        return data


class DateValue(_Closed):
    start: str | None
    end: str | None
    ongoing: bool
    status: Status

    @model_validator(mode="before")
    @classmethod
    def _clear_slips(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if data.get("status") != "found":
            return {**data, "start": None, "end": None, "ongoing": False}
        if data.get("ongoing") is True:
            return {**data, "end": None}
        return data

    @field_validator("start", "end")
    @classmethod
    def _check_format(cls, value: str | None) -> str | None:
        if value is not None and not _DATE.match(value):
            raise ValueError("not YYYY or YYYY-MM")
        return value

    @model_validator(mode="after")
    def _check_order(self) -> "DateValue":
        if self.start and self.end and _month(self.end, last=True) < _month(self.start, last=False):
            raise ValueError("end is before start")
        return self


def _month(date: str, last: bool) -> tuple[int, int]:
    """(year, month); a year alone counts as its first month for a start and its last for an end."""
    year, _, month = date.partition("-")
    return int(year), int(month) if month else (12 if last else 1)


def _build(node: dict[str, Any], name: str) -> Any:
    kind = leaf_kind(node)
    if kind:
        return TextValue if kind == "text" else DateValue
    if node.get("type") == "array":
        return list[_build(node["items"], name + "Item")]  # type: ignore[misc]
    if node.get("type") == "object":
        fields = {key: (_build(sub, name + key), ...) for key, sub in node["properties"].items()}
        return create_model(name, __base__=_Closed, **fields)  # type: ignore[call-overload]
    return bool if node.get("type") == "boolean" else int


def _where(location: tuple[int | str, ...]) -> str:
    path = ""
    for part in location:
        path += f"[{part}]" if isinstance(part, int) else f".{part}" if path else str(part)
    return path or "answer"


def validate_extraction(stored: dict[str, Any], answer: object) -> dict[str, Any]:
    """The normalised answer, or InvalidExtraction listing every problem."""
    model = _build(stored, "Extraction")
    try:
        return model.model_validate(answer).model_dump()  # type: ignore[no-any-return]
    except ValidationError as error:
        raise InvalidExtraction([_describe(e) for e in error.errors()]) from None


def _describe(error: Any) -> str:
    if error["type"] == "missing":
        message = "field required"
    elif error["type"] == "value_error":
        message = str(error["ctx"]["error"])
    else:
        message = error["msg"]  # Pydantic's own texts name the expected type, not the input
    return f"{_where(error['loc'])}: {message}"
