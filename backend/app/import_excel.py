from __future__ import annotations

import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"main": MAIN_NS, "rel": REL_NS, "pkg": PKG_REL_NS}
REQUIRED_HEADERS = (
    "MaMonHoc", "LoaiCau", "NoiDung", "A", "B", "C", "D",
    "DapAnDung", "DapAnThamKhao", "Chuong", "CLO", "Bloom", "DoKho",
)
CELL_REF = re.compile(r"^([A-Z]+)")


class ImportWorkbookError(ValueError):
    pass


def _column_index(reference: str) -> int:
    match = CELL_REF.match(reference)
    if not match:
        raise ImportWorkbookError("File Excel có ô không đúng định dạng.")
    result = 0
    for character in match.group(1):
        result = result * 26 + ord(character) - ord("A") + 1
    return result - 1


def _text(element: ET.Element) -> str:
    return "".join(element.itertext())


def _sheet_path(archive: zipfile.ZipFile, sheet_name: str) -> str:
    try:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    except (KeyError, ET.ParseError) as exc:
        raise ImportWorkbookError("Không đọc được cấu trúc workbook Excel.") from exc

    target_id = None
    for sheet in workbook.findall("main:sheets/main:sheet", NS):
        if sheet.attrib.get("name") == sheet_name:
            target_id = sheet.attrib.get(f"{{{REL_NS}}}id")
            break
    if not target_id:
        raise ImportWorkbookError(f"Không tìm thấy sheet '{sheet_name}'.")

    target = None
    for relation in relationships.findall("pkg:Relationship", NS):
        if relation.attrib.get("Id") == target_id:
            target = relation.attrib.get("Target")
            break
    if not target:
        raise ImportWorkbookError(f"Không xác định được nội dung sheet '{sheet_name}'.")
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join("xl", target))


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    except ET.ParseError as exc:
        raise ImportWorkbookError("Bảng chuỗi trong file Excel bị lỗi.") from exc
    return [_text(item) for item in root.findall("main:si", NS)]


def read_sheet_rows(content: bytes, sheet_name: str = "CauHoi") -> list[dict[str, str]]:
    try:
        archive = zipfile.ZipFile(__import__("io").BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ImportWorkbookError("File không phải workbook .xlsx hợp lệ.") from exc

    with archive:
        shared_strings = _shared_strings(archive)
        sheet_file = _sheet_path(archive, sheet_name)
        try:
            root = ET.fromstring(archive.read(sheet_file))
        except (KeyError, ET.ParseError) as exc:
            raise ImportWorkbookError(f"Không đọc được dữ liệu sheet '{sheet_name}'.") from exc

        parsed_rows: list[tuple[int, list[str]]] = []
        for row in root.findall(".//main:sheetData/main:row", NS):
            row_number = int(row.attrib.get("r", "0"))
            cells: dict[int, str] = {}
            for cell in row.findall("main:c", NS):
                column = _column_index(cell.attrib.get("r", ""))
                cell_type = cell.attrib.get("t")
                value_element = cell.find("main:v", NS)
                if cell_type == "inlineStr":
                    value = _text(cell.find("main:is", NS)) if cell.find("main:is", NS) is not None else ""
                elif value_element is None:
                    value = ""
                else:
                    value = value_element.text or ""
                    if cell_type == "s":
                        try:
                            value = shared_strings[int(value)]
                        except (IndexError, ValueError) as exc:
                            raise ImportWorkbookError("File Excel có tham chiếu chuỗi không hợp lệ.") from exc
                cells[column] = value.strip() if isinstance(value, str) else str(value)
            if cells:
                row_values = [""] * (max(cells) + 1)
                for column, value in cells.items():
                    row_values[column] = value
                parsed_rows.append((row_number, row_values))

    if not parsed_rows:
        raise ImportWorkbookError(f"Sheet '{sheet_name}' đang trống.")
    header_row_number, header_values = parsed_rows[0]
    if header_row_number != 1:
        raise ImportWorkbookError("Tên cột phải nằm ở hàng đầu tiên của sheet CauHoi.")
    headers = [value.strip() for value in header_values]
    missing_headers = [header for header in REQUIRED_HEADERS if header not in headers]
    if missing_headers:
        raise ImportWorkbookError("Thiếu cột bắt buộc: " + ", ".join(missing_headers))

    records = []
    for row_number, values in parsed_rows[1:]:
        if not any(value.strip() for value in values):
            continue
        padded = values + [""] * max(0, len(headers) - len(values))
        records.append(
            {
                "row_number": row_number,
                **{header: padded[index].strip() if index < len(padded) else "" for index, header in enumerate(headers)},
            }
        )
    if not records:
        raise ImportWorkbookError("Sheet CauHoi không có dòng câu hỏi nào.")
    return records
