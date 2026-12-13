"""A reference consumer of ``integrated_briefing.v1``: decide, then render (ADR-003).

This file is an example for whoever writes a real consumer, such as the Home Assistant
integration that sends the morning email. It is deliberately standalone: it imports
nothing from ``ultra_instinct``, only the standard library and ``jsonschema``, so it can
be read and adapted somewhere this package is not installed.

It is not imported by the application. The tests beside it hold it to the published
cases, so the example cannot drift from the contract.

Two functions matter:

- :func:`decide` answers whether to show the briefing at all, and why not.
- :func:`render_html` turns an accepted briefing into an HTML fragment, escaping every
  piece of text.

A consumer calls ``decide`` and, only when it says ``render``, ``render_html``. Whatever
goes wrong, including an exception from either, the consumer leaves the briefing out
and sends what it would have sent anyway.

Adapted from AI Briefing's reference consumer of ``daily_briefing.v1``. The decision
rule and its reasons are the same.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from html import escape
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator, FormatChecker

MAX_BYTES = 1_000_000
WEB_URL = re.compile(r'^https?://[^\s<>"]+$')

# JSON Schema does not assert `format` unless told to, and a pattern cannot tell that
# 31 February is not a date. The contract is the schema and these two checks.
FORMATS = FormatChecker(formats=())


@FORMATS.checks("date", raises=ValueError)
def _is_calendar_date(value: object) -> bool:
    if isinstance(value, str):
        date.fromisoformat(value)
    return True


@FORMATS.checks("date-time", raises=ValueError)
def _is_real_instant(value: object) -> bool:
    if isinstance(value, str):
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    return True


def decide(data: bytes | None, now: datetime, schema: dict[str, Any]) -> tuple[str, str]:
    """``("render", "accepted")``, or ``("omit", reason)``.

    ``data`` is the bytes of ``latest.json``, or ``None`` when there is no file. ``now``
    is the current time, with a time zone. ``schema`` is the parsed
    ``integrated_briefing.v1.schema.json``.
    """
    if data is None:
        return "omit", "missing"
    if len(data) > MAX_BYTES:
        return "omit", "too_large"
    try:
        content = json.loads(data.decode("utf-8"))
    except ValueError:
        return "omit", "not_json"
    except RecursionError:
        return "omit", "invalid"
    validator = Draft202012Validator(schema, format_checker=FORMATS)
    if next(validator.iter_errors(content), None) is not None:
        return "omit", "invalid"
    try:
        zone = ZoneInfo(content["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        return "omit", "invalid"
    # "Today" is today where the briefing says it was written for.
    day = date.fromisoformat(content["local_date"])
    today = now.astimezone(zone).date()
    if day < today:
        return "omit", "stale"
    if day > today:
        return "omit", "future"
    if content["status"] == "empty":
        return "omit", "empty"
    return "render", "accepted"


def _link(label: str, url: str) -> str:
    """A link for a plain web address; otherwise the label alone. The schema already
    allows only http and https, and the consumer checks again before writing an href."""
    if not WEB_URL.fullmatch(url):
        return escape(label)
    return f'<a href="{escape(url, quote=True)}" rel="noopener noreferrer">{escape(label)}</a>'


def _when(event: dict[str, Any], zone: ZoneInfo) -> str:
    """An event's time for the reader, in the briefing's own time zone.

    An event can last more than a day, so the end's date is shown whenever it differs
    from the start's. An all-day event's ``end`` is the day after its last day.
    """
    if event["all_day"]:
        first = date.fromisoformat(event["start"])
        last = date.fromisoformat(event["end"]) - timedelta(days=1)
        if last <= first:
            return f"{first}, all day"
        return f"{first} to {last}, all day"
    start = datetime.fromisoformat(event["start"].replace("Z", "+00:00")).astimezone(zone)
    end = datetime.fromisoformat(event["end"].replace("Z", "+00:00")).astimezone(zone)
    if end.date() == start.date():
        return f"{start:%Y-%m-%d %H:%M} to {end:%H:%M}"
    return f"{start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}"


def _money(amount: dict[str, Any]) -> str:
    """Minor units as an amount. Two decimal places are assumed, which is right for the
    dollar and wrong for a currency with none; a real consumer formats per currency."""
    minor = int(amount["minor"])
    return f"{minor // 100}.{minor % 100:02d} {amount['currency']}"


def _unavailable(section: dict[str, Any]) -> list[str]:
    return [f"<p><em>Not available today: {escape(section['unavailable_reason'])}</em></p>"]


def _titles(content: dict[str, Any]) -> dict[str, str]:
    """What each item is called, by its identifier, so a note can say what it rests on."""
    sections = content["sections"]
    names = {event["item_id"]: event["title"] for event in sections["calendar"]["events"]}
    names |= {story["item_id"]: story["headline"] for story in sections["ai_briefing"]["stories"]}
    names |= {item["item_id"]: item["headline"] for item in sections["ai_briefing"]["watchlist"]}
    names |= {item["item_id"]: item["name"] for item in sections["purchases"]["items"]}
    return names


def _notes(content: dict[str, Any]) -> list[str]:
    if not content["synthesis_notes"]:
        return []
    names = _titles(content)
    parts = [
        "<h3>Across today</h3>",
        "<p><small>Written by a model from the items below. Check before relying on it.</small></p>",
        "<ul>",
    ]
    for note in content["synthesis_notes"]:
        based_on = "; ".join(escape(names[i]) for i in note["cites"] if i in names)
        parts.append(
            f"<li><strong>{escape(note['kind'].capitalize())}:</strong> {escape(note['text'])}"
            f" <small>Based on: {based_on}</small></li>"
        )
    parts.append("</ul>")
    return parts


def _calendar(section: dict[str, Any], zone: ZoneInfo) -> list[str]:
    parts = ["<h3>Calendar</h3>"]
    if section["source_status"] == "unavailable":
        return parts + _unavailable(section)
    if not section["events"]:
        return [*parts, "<p>Nothing on the calendar.</p>"]
    parts.append("<ul>")
    for event in section["events"]:
        parts.append(
            f"<li>{escape(_when(event, zone))}: {escape(event['title'])} "
            f"<small>({escape(event['calendar_label'])})</small></li>"
        )
    parts.append("</ul>")
    return parts


def _ai_briefing(section: dict[str, Any]) -> list[str]:
    parts = ["<h3>AI Briefing</h3>"]
    if section["source_status"] == "unavailable":
        return parts + _unavailable(section)
    for reason in section.get("degraded_reasons", []):
        parts.append(f"<p><em>Note: {escape(reason)}</em></p>")
    for story in section["stories"]:
        count = int(story["independent_source_count"])
        parts += [
            f"<h4>{escape(story['headline'])}</h4>",
            f"<p><small>{escape(story['class'])}, {escape(story['confidence'])} confidence, "
            f"{count} independent source(s)</small></p>",
            f"<p>{escape(story['summary'])}</p>",
            f"<p><strong>Why it matters:</strong> {escape(story['why_it_matters'])}</p>",
            "<ul>",
        ]
        for evidence in story["evidence"]:
            parts.append(
                f"<li>{_link(evidence['title'], evidence['url'])} "
                f"({escape(evidence['source_name'])}, {escape(evidence['source_role'])})</li>"
            )
        parts.append("</ul>")
    if section["watchlist"]:
        parts += ["<h4>Worth watching</h4>", "<p>Not yet well supported.</p>", "<ul>"]
        for item in section["watchlist"]:
            parts.append(f"<li>{_link(item['headline'], item['url'])}</li>")
        parts.append("</ul>")
    note = section.get("concept_note")
    if note:
        parts += [
            f"<h4>Background: {escape(note['title'])}</h4>",
            f"<p>{escape(note['body'])}</p>",
            "<p><small>Written by a model as background. It is not a source.</small></p>",
        ]
    return parts


def _purchases(section: dict[str, Any]) -> list[str]:
    parts = ["<h3>Purchases</h3>"]
    if section["source_status"] == "unavailable":
        return parts + _unavailable(section)
    if not section["items"]:
        return [*parts, "<p>Nothing to buy.</p>"]
    parts.append("<ul>")
    for item in section["items"]:
        detail = [f"quantity {int(item['quantity_to_buy'])}"]
        if "line_total" in item:
            detail.append(escape(_money(item["line_total"])))
        if "planned_month" in item:
            detail.append(f"planned for {escape(item['planned_month'])}")
        parts.append(f"<li>{escape(item['name'])} <small>({', '.join(detail)})</small></li>")
    parts.append("</ul>")
    if "total_to_buy" in section:
        at_least = "at least " if section.get("total_is_lower_bound") else ""
        parts.append(f"<p>Still to buy: {at_least}{escape(_money(section['total_to_buy']))}</p>")
    return parts


def render_html(content: dict[str, Any]) -> str:
    """An accepted briefing as an HTML fragment. Every string is escaped: the text came
    from web pages, calendar invitations and a model, so it may look like markup and
    must never act as it."""
    zone = ZoneInfo(content["timezone"])
    sections = content["sections"]
    parts = ["<section>", "<h2>Today's briefing</h2>"]
    for reason in content["degraded_reasons"]:
        parts.append(f"<p><em>Note: {escape(reason)}</em></p>")
    for notice in content["quarantine_notices"]:
        parts.append(f"<p><em>Held back: {escape(notice['label'])}</em></p>")
    parts += _notes(content)
    parts += _calendar(sections["calendar"], zone)
    parts += _ai_briefing(sections["ai_briefing"])
    parts += _purchases(sections["purchases"])
    parts.append("</section>")
    return "\n".join(parts) + "\n"
