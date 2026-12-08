"""Opens an uploaded .docx safely: zip limits, safe part names, no macros or ActiveX, no
embedded objects, no DOCTYPE, no external parts.

Everything that reads a template or a report goes through `open_safe`.
"""

import io
import zipfile
import zlib
from dataclasses import dataclass

from lxml import etree

MAX_ENTRIES = 300
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100

# What zipfile raises for an entry it cannot read: a corrupt stream or CRC, a truncated entry, an
# encrypted entry, or a compression method it does not support. Some of these messages name the
# entry, so they are replaced by the code `bad_zip`.
_READ_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError)

REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
DOCUMENT_PART = "word/document.xml"
DOCUMENT_RELS = "word/_rels/document.xml.rels"

# No entity expansion, no network, no DTD loading.
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


class UnsafeDocxError(Exception):
    """The file was rejected. `code` says why; it never contains file content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _parse(data: bytes) -> etree._Element:
    try:
        return etree.fromstring(data, _PARSER)
    except etree.XMLSyntaxError as exc:
        raise UnsafeDocxError("bad_xml") from exc


@dataclass(frozen=True)
class DocxPackage:
    parts: dict[str, bytes]

    def xml(self, name: str) -> etree._Element:
        return _parse(self.parts[name])

    def content_parts(self) -> list[str]:
        """The document, then its headers, then its footers, in relationship order."""
        found: dict[str, list[str]] = {"header": [], "footer": []}
        if DOCUMENT_RELS in self.parts:
            for rel in self.xml(DOCUMENT_RELS).iter(f"{{{REL_NS}}}Relationship"):
                kind = rel.get("Type", "").rsplit("/", 1)[-1]
                if kind in found:
                    found[kind].append("word/" + rel.get("Target", ""))
        names = [DOCUMENT_PART, *found["header"], *found["footer"]]
        return [n for n in names if n in self.parts]


def _read_zip(data: bytes) -> dict[str, bytes]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UnsafeDocxError("bad_zip") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise UnsafeDocxError("too_many_entries")
        parts: dict[str, bytes] = {}
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            if info.file_size > MAX_COMPRESSION_RATIO * max(info.compress_size, 1):
                raise UnsafeDocxError("zip_bomb")
            # Read at most what is left of the budget, so a lying header cannot blow memory.
            try:
                with archive.open(info) as entry:
                    content = entry.read(MAX_TOTAL_BYTES - total + 1)
            except _READ_ERRORS as exc:
                raise UnsafeDocxError("bad_zip") from exc
            total += len(content)
            if total > MAX_TOTAL_BYTES:
                raise UnsafeDocxError("too_large")
            parts[info.filename] = content
        return parts


def _check_name(name: str) -> None:
    """A part name is a plain relative path: no `..`, no leading slash, no backslash."""
    if name.startswith("/") or "\\" in name or ".." in name.split("/"):
        raise UnsafeDocxError("bad_part_name")


def _check_macros(parts: dict[str, bytes]) -> None:
    # Part names are case-insensitive in a package, so every name check uses lower case.
    names = [name.lower() for name in parts]
    if any(n.endswith("vbaproject.bin") or "activex" in n.split("/") for n in names):
        raise UnsafeDocxError("macro")
    if b"macroenabled" in parts.get("[Content_Types].xml", b"").lower():
        raise UnsafeDocxError("macro")


# Relationship types a template may not have, even inside the package: macros, ActiveX
# controls, embedded objects, and content that Word pulls in from another file.
BLOCKED_RELATIONSHIPS = {
    "vbaproject",
    "control",
    "activexcontrolbinary",
    "oleobject",
    "afchunk",
    "subdocument",
    "attachedtemplate",
}


def _check_xml(name: str, data: bytes) -> None:
    """Rejects a DOCTYPE in any xml part, blocked relationship types, and external
    relationships other than hyperlinks."""
    root = _parse(data)
    # lxml-stubs omits `doctype`, which exists at runtime.
    if root.getroottree().docinfo.doctype:  # type: ignore[attr-defined]
        raise UnsafeDocxError("doctype")
    if name.lower().endswith(".rels"):
        for rel in root.iter(f"{{{REL_NS}}}Relationship"):
            kind = rel.get("Type", "").rsplit("/", 1)[-1].lower()
            if rel.get("TargetMode") == "External" and kind != "hyperlink":
                raise UnsafeDocxError("external_relationship")
            if kind in BLOCKED_RELATIONSHIPS:
                raise UnsafeDocxError("blocked_relationship")


def open_safe(data: bytes) -> DocxPackage:
    parts = _read_zip(data)
    for name in parts:
        _check_name(name)
    _check_macros(parts)
    if DOCUMENT_PART not in parts:
        raise UnsafeDocxError("no_document")
    for name, content in parts.items():
        if name.lower().endswith((".xml", ".rels")):
            _check_xml(name, content)
    return DocxPackage(parts)
