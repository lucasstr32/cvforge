"""The template map: what the model returns after reading the outline.

The map is flat. Groups are spans of block ids; code builds the tree from them. Every field is
required (no defaults) so the same class gives a strict output schema to the model.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Role = Literal["static", "line", "instruction", "consultant_prompt", "sample"]
Source = Literal[
    "cv",
    "position.job_title",
    "position.hiring_company",
    "system.report_date",
    "position.consultant_email",
]
FieldType = Literal["text", "date_year", "date_year_month"]
WhenMissing = Literal["remove_line", "keep_label_blank"]
Rule = Literal["default", "single_child"]
WhenEmpty = Literal["remove_section", "keep_heading_blank_row"]
Sort = Literal["oldest_first", "newest_first", "as_in_cv"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Slot(_Strict):
    run: int
    # A substring of the run to replace: the first occurrence no earlier slot on the run has
    # taken. Or None, to put the value after the block's last tab.
    placeholder: str | None
    field: str


class BlockEntry(_Strict):
    id: str
    role: Role
    slots: list[Slot]
    # Instructions only: a field key, a group key, or None for the whole document.
    applies_to: str | None


class Field(_Strict):
    key: str
    label: str
    source: Source
    type: FieldType
    scope: str | None  # a group key, or None for the root
    when_missing: WhenMissing


class Variant(_Strict):
    rule: Rule
    first: str
    last: str


class Group(_Strict):
    key: str
    label: str
    parent: str | None
    heading: str | None
    first: str
    last: str
    variants: list[Variant]
    when_empty: WhenEmpty
    sort_by: str | None  # a field key
    sort: Sort


class TemplateMap(_Strict):
    map_version: Literal[1]
    blocks: list[BlockEntry]
    fields: list[Field]
    groups: list[Group]
    warnings: list[str]
