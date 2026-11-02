"""Lettura OOXML in streaming; nessuna valutazione delle formule o dipendenza ML."""

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


@dataclass(frozen=True)
class Sheet:
    name: str
    path: str


class Workbook:
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.archive = ZipFile(self.path)
        try:
            members = self.archive.infolist()
            if len({entry.filename for entry in members}) != len(members):
                raise ValueError("Membri ZIP duplicati")
            if sum(entry.file_size for entry in members) > 1024**3 or any(
                entry.file_size > 256 * 1024**2 for entry in members
            ):
                raise ValueError("Workbook oltre il limite di lettura")
            relations = ET.fromstring(self.archive.read("xl/_rels/workbook.xml.rels"))
            targets = {}
            for node in relations:
                if node.get("TargetMode") == "External":
                    continue
                target = node.attrib["Target"]
                targets[node.attrib["Id"]] = (
                    target.lstrip("/")
                    if target.startswith("/")
                    else posixpath.normpath(posixpath.join("xl", target))
                )
            book = ET.fromstring(self.archive.read("xl/workbook.xml"))
            self.sheets = [
                Sheet(node.attrib["name"], targets[node.attrib[REL + "id"]])
                for node in book.findall(f"{NS}sheets/{NS}sheet")
            ]
            self.strings = []
            if "xl/sharedStrings.xml" in self.archive.namelist():
                with self.archive.open("xl/sharedStrings.xml") as stream:
                    context = ET.iterparse(stream, events=("start", "end"))
                    _, root = next(context)
                    for event, node in context:
                        if event == "end" and node.tag == NS + "si":
                            self.strings.append(self._text(node))
                            root.remove(node)
            return self
        except Exception:
            self.archive.close()
            raise

    def __exit__(self, *args):
        self.archive.close()

    @staticmethod
    def _text(node) -> str:
        # Esclude annotazioni fonetiche rPh dal testo originale.
        return "".join(child.text or "" for child in node.findall(NS + "t")) or "".join(
            child.text or "" for child in node.findall(f"{NS}r/{NS}t")
        )

    def rows(self, sheet: Sheet) -> Iterator[tuple[int, dict]]:
        with self.archive.open(sheet.path) as stream:
            parent = None
            previous = 0
            for event, node in ET.iterparse(stream, events=("start", "end")):
                if event == "start" and node.tag == NS + "sheetData":
                    parent = node
                if event != "end" or node.tag != NS + "row":
                    continue
                number = int(node.attrib["r"])
                if number <= previous:
                    raise ValueError("Numeri riga OOXML non crescenti")
                previous = number
                cells = {}
                for cell in node.findall(NS + "c"):
                    address = cell.attrib["r"]
                    match = re.fullmatch(r"([A-Z]+)(\d+)", address)
                    if not match or int(match[2]) != number or match[1] in cells:
                        raise ValueError("Indirizzo cella OOXML non valido")
                    kind = cell.get("t", "n")
                    value = cell.findtext(NS + "v")
                    formula = cell.find(NS + "f")
                    if kind == "inlineStr":
                        inline = cell.find(NS + "is")
                        value = self._text(inline) if inline is not None else None
                    elif kind == "s" and value is not None:
                        index = int(value)
                        if not 0 <= index < len(self.strings):
                            raise ValueError("Indice shared string non valido")
                        value = self.strings[index]
                    record = {"value": value, "type": kind}
                    if formula is not None:
                        record["formula"] = formula.text or ""
                        record["formula_attributes"] = dict(formula.attrib)
                    cells[match[1]] = record
                yield number, cells
                if parent is not None:
                    parent.remove(node)


def values(cells: dict) -> dict[str, str]:
    return {column: cell["value"] or "" for column, cell in cells.items()}
