"""Markdown helpers for tool responses.

MCP clients hand a tool's text straight to a model and often to a person, so
every response is short, labelled and readable without a JSON viewer.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence


def one_line(value: Any, limit: int = 160) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def eok(amount_manwon: float | int | None) -> str:
    """Korean real-estate style price: 123400 만원 → '12.34억'."""
    if amount_manwon is None:
        return "-"
    value = float(amount_manwon)
    if value >= 10000:
        return f"{value / 10000:.2f}억"
    return f"{value:,.0f}만원"


def krw(amount: float | int | None) -> str:
    if amount is None:
        return "-"
    return f"₩{float(amount):,.0f}"


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    rows = [["" if cell is None else str(cell) for cell in row] for row in rows]
    if not rows:
        return "_(no rows)_"
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row[: len(widths)]):
            widths[i] = max(widths[i], len(cell))
    def line(cells: Sequence[str]) -> str:
        return "| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)) + " |"
    out = [line(list(headers)), "|" + "|".join("-" * (w + 2) for w in widths) + "|"]
    out.extend(line(row[: len(widths)]) for row in rows)
    return "\n".join(out)


def bullets(pairs: Sequence[tuple[str, Any]]) -> str:
    return "\n".join(f"- **{label}:** {value}" for label, value in pairs if value not in (None, ""))


def footer(source: str, extra: str | None = None) -> str:
    lines = [f"_Source: {source}. Data fetched {timestamp()} (Asia/Seoul)._"]
    if extra:
        lines.append(f"_{extra}_")
    return "\n".join(lines)


def timestamp() -> str:
    from datetime import datetime, timedelta, timezone

    kst = timezone(timedelta(hours=9))
    return datetime.now(kst).strftime("%Y-%m-%d %H:%M KST")


def header(title: str, subtitle: str | None = None) -> str:
    out = f"## {title}"
    if subtitle:
        out += f"\n{subtitle}"
    return out
