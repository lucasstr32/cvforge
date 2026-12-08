"""The review tree: what the Manager sees of an analyzed template.

The stored map is flat: fields point at a group by key, and groups point at a parent by key. This
builds the nested view from it, in document order. Each field and section carries the policy the
analyzer suggested, because the stored map is never edited before the Manager confirms.
Nothing here comes from a CV: the labels were cleaned by the analysis.
"""

from typing import Any

from pydantic import BaseModel


class ReviewField(BaseModel):
    key: str
    label: str
    source: str
    when_missing: str  # remove_line | keep_label_blank


class ReviewSection(BaseModel):
    key: str
    label: str
    when_empty: str  # remove_section | keep_heading_blank_row
    fields: list[ReviewField]
    sections: list["ReviewSection"]


class ReviewTree(BaseModel):
    fields: list[ReviewField]  # not inside any section
    sections: list[ReviewSection]
    field_count: int
    section_count: int
    warnings: list[str]


def build_review_tree(template_map: dict[str, Any], warnings: list[str]) -> ReviewTree:
    fields = template_map["fields"]
    groups = template_map["groups"]

    def fields_in(scope: str | None) -> list[ReviewField]:
        return [
            ReviewField(
                key=f["key"], label=f["label"], source=f["source"], when_missing=f["when_missing"]
            )
            for f in fields
            if f["scope"] == scope
        ]

    def sections_in(parent: str | None) -> list[ReviewSection]:
        return [
            ReviewSection(
                key=g["key"],
                label=g["label"],
                when_empty=g["when_empty"],
                fields=fields_in(g["key"]),
                sections=sections_in(g["key"]),
            )
            for g in groups
            if g["parent"] == parent
        ]

    return ReviewTree(
        fields=fields_in(None),
        sections=sections_in(None),
        field_count=len(fields),
        section_count=len(groups),
        warnings=warnings,
    )
