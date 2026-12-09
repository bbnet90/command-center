from typing import NotRequired, TypedDict

from .text import clean


MAX_LINES = 100
MAX_CHARS = 300
MAX_ROWS = 500
MAX_ROW_TEXT = 300
MAX_ROW_VALUE = 40
MIN_REFRESH_SECONDS = 5
MAX_REFRESH_SECONDS = 3600


class PanelData(TypedDict):
    title: str
    lines: list[str]
    open: NotRequired[list[str]]
    refresh_seconds: NotRequired[int]


class ListRow(TypedDict):
    text: str
    value: NotRequired[str]
    done: NotRequired[bool]


class ListData(TypedDict):
    rows: list[ListRow]
    refresh_seconds: NotRequired[int]


def valid_argv(value):
    return (isinstance(value, list) and 1 <= len(value) <= 16
            and all(isinstance(arg, str) and 1 <= len(arg) <= 200 and "\0" not in arg for arg in value)
            and not value[0].startswith("-"))


def validate(value: object) -> PanelData:
    if not isinstance(value, dict):
        raise ValueError("Panel bir sözlük olmalı.")
    title = value.get("title")
    lines = value.get("lines")
    if not isinstance(title, str) or not clean(title).strip():
        raise ValueError("title boş olmayan bir metin olmalı.")
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise ValueError("lines yalnızca metin içeren bir liste olmalı.")
    output = []
    truncated = len(lines) > MAX_LINES
    for raw in lines[:MAX_LINES]:
        text = clean(raw)
        truncated |= len(text) > MAX_CHARS
        output.append(text[:MAX_CHARS])
    if truncated:
        output[MAX_LINES - 1:] = ["… (kısaltıldı)"]
    panel: PanelData = {"title": clean(title), "lines": output}
    if valid_argv(value.get("open")):
        panel["open"] = value["open"]
    refresh = refresh_interval(value.get("refresh_seconds"))
    if refresh is not None:
        panel["refresh_seconds"] = refresh
    return panel


def refresh_interval(value):
    """Return a clamped module refresh hint, or None when it is invalid/absent."""
    if type(value) is not int:
        return None
    return max(MIN_REFRESH_SECONDS, min(MAX_REFRESH_SECONDS, value))


def validate_list(value: object) -> ListData:
    if not isinstance(value, dict):
        raise ValueError("Liste bir sözlük olmalı.")
    rows = value.get("rows")
    if not isinstance(rows, list):
        raise ValueError("rows bir liste olmalı.")
    output: list[ListRow] = []
    truncated = len(rows) > MAX_ROWS
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("Liste satırı bir sözlük olmalı.")
        raw_text = row.get("text")
        if not isinstance(raw_text, str) or not clean(raw_text).strip():
            raise ValueError("Satır text alanı boş olmayan bir metin olmalı.")
        item: ListRow = {"text": clean(raw_text)}
        if len(item["text"]) > MAX_ROW_TEXT:
            item["text"] = item["text"][:MAX_ROW_TEXT]
            truncated = True
        if "value" in row:
            if not isinstance(row["value"], str):
                raise ValueError("Satır value alanı metin olmalı.")
            raw_value = clean(row["value"])
            item["value"] = raw_value[:MAX_ROW_VALUE]
            truncated |= len(raw_value) > MAX_ROW_VALUE
        if "done" in row:
            if type(row["done"]) is not bool:
                raise ValueError("Satır done alanı boolean olmalı.")
            item["done"] = row["done"]
        if index < MAX_ROWS:
            output.append(item)
        else:
            truncated = True
    if truncated and output:
        if len(output) == MAX_ROWS:
            output[-1:] = [{"text": "… (kısaltıldı)"}]
        else:
            output.append({"text": "… (kısaltıldı)"})
    result: ListData = {"rows": output}
    refresh = refresh_interval(value.get("refresh_seconds"))
    if refresh is not None:
        result["refresh_seconds"] = refresh
    return result
