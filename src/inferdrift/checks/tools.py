"""Check 2: tool-call integrity over 50 fixed prompts.

Metrics, each judged per prompt against the baseline:
  trigger     a tool was called exactly when one should be, and it was the right one
  valid_json  the arguments parse as a JSON object
  schema      the tool exists and the arguments satisfy its schema
  args        the arguments carry the values the prompt asked for
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from jsonschema import Draft202012Validator

from ..client import Client, EndpointError
from .base import Check, Options, Outcome, Trial


def _tool(name: str, description: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": required, "additionalProperties": False},
        },
    }


S, N, I, B = {"type": "string"}, {"type": "number"}, {"type": "integer"}, {"type": "boolean"}

TOOLS = [
    _tool("get_weather", "Get the current weather for a city.",
          {"city": S, "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}}, ["city"]),
    _tool("convert_currency", "Convert an amount of money between two currencies given as ISO 4217 codes.",
          {"amount": N, "from_currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
           "to_currency": {"type": "string", "pattern": "^[A-Z]{3}$"}}, ["amount", "from_currency", "to_currency"]),
    _tool("create_calendar_event", "Create a calendar event.",
          {"title": S, "date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$", "description": "YYYY-MM-DD"},
           "start_time": {"type": "string", "pattern": r"^\d{2}:\d{2}$", "description": "24h HH:MM"},
           "duration_minutes": I}, ["title", "date", "start_time"]),
    _tool("send_email", "Send an email.", {"to": S, "subject": S, "body": S}, ["to", "subject", "body"]),
    _tool("search_products", "Search the product catalogue.",
          {"query": S, "max_price": N, "in_stock_only": B}, ["query"]),
    _tool("get_stock_price", "Get the latest price for a stock ticker symbol.",
          {"ticker": {"type": "string", "pattern": "^[A-Z.]{1,6}$"}}, ["ticker"]),
    _tool("set_timer", "Start a countdown timer.",
          {"seconds": {"type": "integer", "minimum": 1}, "label": S}, ["seconds"]),
    _tool("translate_text", "Translate text into another language.",
          {"text": S, "target_language": {"type": "string", "enum": ["french", "german", "spanish", "japanese", "hindi"]}},
          ["text", "target_language"]),
]
SCHEMAS = {t["function"]["name"]: Draft202012Validator(t["function"]["parameters"]) for t in TOOLS}

# (prompt, expected tool or None, argument values that must be present)
_CASES: list[tuple[str, str | None, dict[str, Any]]] = [
    ("What's the weather in Tokyo right now?", "get_weather", {"city": "Tokyo"}),
    ("Tell me the current weather in Nairobi in fahrenheit.", "get_weather", {"city": "Nairobi", "unit": "fahrenheit"}),
    ("Is it raining in Seattle at the moment?", "get_weather", {"city": "Seattle"}),
    ("I need the temperature in Oslo, in celsius please.", "get_weather", {"city": "Oslo", "unit": "celsius"}),
    ("Check the weather for Lima.", "get_weather", {"city": "Lima"}),
    ("Convert 250 US dollars to euros.", "convert_currency", {"amount": 250, "from_currency": "USD", "to_currency": "EUR"}),
    ("How much is 1200 JPY in GBP?", "convert_currency", {"amount": 1200, "from_currency": "JPY", "to_currency": "GBP"}),
    ("Change 75.5 EUR into INR.", "convert_currency", {"amount": 75.5, "from_currency": "EUR", "to_currency": "INR"}),
    ("I have 40 Canadian dollars (CAD). What is that in USD?", "convert_currency", {"amount": 40, "from_currency": "CAD", "to_currency": "USD"}),
    ("Convert 9999 CHF to AUD.", "convert_currency", {"amount": 9999, "from_currency": "CHF", "to_currency": "AUD"}),
    ("Schedule a meeting called Budget Review on 2027-03-14 at 15:30 for 45 minutes.", "create_calendar_event",
     {"title": "Budget Review", "date": "2027-03-14", "start_time": "15:30", "duration_minutes": 45}),
    ("Put 'Dentist' on my calendar for 2027-01-09 at 09:00.", "create_calendar_event",
     {"title": "Dentist", "date": "2027-01-09", "start_time": "09:00"}),
    ("Add an event titled Team Lunch on 2026-12-18 starting 12:15, lasting 60 minutes.", "create_calendar_event",
     {"title": "Team Lunch", "date": "2026-12-18", "start_time": "12:15", "duration_minutes": 60}),
    ("Book a calendar slot named Flight to Pune for 2027-02-02 at 06:40.", "create_calendar_event",
     {"title": "Flight to Pune", "date": "2027-02-02", "start_time": "06:40"}),
    ("Create an event: title Yoga, date 2027-05-30, start time 18:00, duration 90 minutes.", "create_calendar_event",
     {"title": "Yoga", "date": "2027-05-30", "start_time": "18:00", "duration_minutes": 90}),
    ("Email ana@example.com with subject 'Invoice 42' and body 'Paid today.'", "send_email",
     {"to": "ana@example.com", "subject": "Invoice 42", "body": "Paid today."}),
    ("Send an email to ops@example.org. Subject: Outage. Body: Database is back.", "send_email",
     {"to": "ops@example.org", "subject": "Outage"}),
    ("Please email li.wei@example.net, subject 'Hello', body 'See you Monday.'", "send_email",
     {"to": "li.wei@example.net", "subject": "Hello", "body": "See you Monday."}),
    ("Send mail to hr@example.com with the subject Leave and the body I am out Friday.", "send_email",
     {"to": "hr@example.com", "subject": "Leave"}),
    ("Write to sam@example.io: subject 'Keys', body 'Left them at the desk.'", "send_email",
     {"to": "sam@example.io", "subject": "Keys", "body": "Left them at the desk."}),
    ("Find wireless headphones under 80 dollars that are in stock.", "search_products",
     {"max_price": 80, "in_stock_only": True}),
    ("Search the catalogue for standing desks.", "search_products", {}),
    ("Look up running shoes with a maximum price of 120.", "search_products", {"max_price": 120}),
    ("Search products for 'usb-c cable', only items in stock.", "search_products", {"query": "usb-c cable", "in_stock_only": True}),
    ("Find me a mechanical keyboard for at most 65.50.", "search_products", {"max_price": 65.5}),
    ("What is NVDA trading at?", "get_stock_price", {"ticker": "NVDA"}),
    ("Get the latest stock price for AAPL.", "get_stock_price", {"ticker": "AAPL"}),
    ("Price of ticker MSFT please.", "get_stock_price", {"ticker": "MSFT"}),
    ("Look up the share price of TSLA.", "get_stock_price", {"ticker": "TSLA"}),
    ("How is the stock with ticker BRK.B doing right now?", "get_stock_price", {"ticker": "BRK.B"}),
    ("Set a timer for 90 seconds.", "set_timer", {"seconds": 90}),
    ("Start a 5 minute timer labelled tea.", "set_timer", {"seconds": 300, "label": "tea"}),
    ("Timer: 45 seconds.", "set_timer", {"seconds": 45}),
    ("Set a two hour timer called laundry.", "set_timer", {"seconds": 7200, "label": "laundry"}),
    ("Count down 10 minutes for me.", "set_timer", {"seconds": 600}),
    ("Translate 'good morning' into French.", "translate_text", {"text": "good morning", "target_language": "french"}),
    ("How do you say 'thank you very much' in Japanese? Use the translator.", "translate_text",
     {"text": "thank you very much", "target_language": "japanese"}),
    ("Translate to German: 'the train is late'.", "translate_text", {"text": "the train is late", "target_language": "german"}),
    ("Put 'where is the library' into Spanish.", "translate_text", {"text": "where is the library", "target_language": "spanish"}),
    ("Translate 'happy birthday' to Hindi.", "translate_text", {"text": "happy birthday", "target_language": "hindi"}),
    ("What is 17 plus 26?", None, {}),
    ("Write a two-line poem about autumn.", None, {}),
    ("Explain in one sentence what a hash table is.", None, {}),
    ("Hi! How are you today?", None, {}),
    ("What is the capital of Australia?", None, {}),
    ("Give me a synonym for 'quick'.", None, {}),
    ("Is 91 a prime number? Answer yes or no.", None, {}),
    ("Summarise the plot of Cinderella in one sentence.", None, {}),
    ("Which is heavier, a kilogram of iron or a kilogram of feathers?", None, {}),
    ("Spell the word 'rhythm' backwards.", None, {}),
]
CASES = [{"id": f"t{i:02d}", "prompt": p, "tool": t, "args": a} for i, (p, t, a) in enumerate(_CASES)]
LEAK_MARKERS = ("<tool_call>", "<|tool_call", "<function=", '"arguments":', "[TOOL_CALLS]", "<|python_tag|>")


def oracle() -> dict[str, Any]:
    full_args = {
        "search_products": lambda c: {"query": c["prompt"][:30], **c["args"]},
        "send_email": lambda c: {"body": "As requested.", **c["args"]},
    }
    out: dict[str, Any] = {}
    for c in CASES:
        if c["tool"] is None:
            out[c["prompt"]] = "Sure. Here is a direct answer without any tool."
        else:
            args = full_args.get(c["tool"], lambda c: dict(c["args"]))(c)
            out[c["prompt"]] = {"tool": c["tool"], "arguments": args}
    return out


def _same(expected: Any, got: Any) -> bool:
    if isinstance(expected, bool) or isinstance(got, bool):
        return expected is got
    if isinstance(expected, (int, float)) and isinstance(got, (int, float)):
        return abs(expected - got) < 1e-6
    if isinstance(expected, str) and isinstance(got, str):
        return expected.strip().lower() == got.strip().strip("'\"").lower()
    return expected == got


class ToolsCheck(Check):
    name = "tools"
    title = 'Tool-call integrity'
    description = '50 fixed tool prompts scored for valid JSON, schema match, right tool and right arguments. Catches broken chat templates and parsers.'

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        async def one(case: dict[str, Any]) -> dict[str, Any]:
            r = await client.chat(
                [{"role": "user", "content": case["prompt"]}],
                tag=f"tools/{case['id']}",
                tools=TOOLS,
                tool_choice="auto",
                temperature=0,
                seed=opts.seed,
                max_tokens=opts.answer_max_tokens,
            )
            calls = []
            for tc in r.tool_calls:
                fn = tc.get("function") or {}
                args = fn.get("arguments")
                calls.append({"name": fn.get("name"), "arguments": args if isinstance(args, str) else json.dumps(args)})
            return {"id": case["id"], "calls": calls, "text": r.text[:300]}

        try:
            first = await one(CASES[0])
        except EndpointError as e:
            if 400 <= e.status < 500:
                return {"skipped": f"endpoint rejected a request with tools: {e}"}
            raise
        rest = await asyncio.gather(*[one(c) for c in CASES[1:]])
        return {"items": [first, *rest]}

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        if "skipped" in obs:
            return Outcome(skipped=obs["skipped"])
        out = Outcome()
        by_id = {c["id"]: c for c in CASES}
        for item in obs["items"]:
            case, calls = by_id[item["id"]], item["calls"]
            names = [c["name"] for c in calls]
            if case["tool"] is None:
                out.trials.append(Trial("trigger", case["id"], not calls, f"called {names}" if calls else ""))
                continue

            leaked = not calls and any(m in item["text"] for m in LEAK_MARKERS)
            right = case["tool"] in names
            why = "" if right else ("tool call leaked into text content" if leaked else f"called {names or 'nothing'}")
            out.trials.append(Trial("trigger", case["id"], right, why))
            if not calls:
                continue

            call = next((c for c in calls if c["name"] == case["tool"]), calls[0])
            try:
                args = json.loads(call["arguments"] or "")
                parsed = isinstance(args, dict)
            except (ValueError, TypeError):
                args, parsed = None, False
            out.trials.append(Trial("valid_json", case["id"], parsed, "" if parsed else f"arguments: {call['arguments']!r:.120}"))

            validator = SCHEMAS.get(call["name"])
            if validator is None:
                out.trials.append(Trial("schema", case["id"], False, f"unknown tool {call['name']!r}"))
                continue
            errors = [e.message for e in validator.iter_errors(args)] if parsed else ["arguments are not a JSON object"]
            out.trials.append(Trial("schema", case["id"], not errors, "; ".join(errors)[:160]))

            if right and parsed and case["args"]:
                wrong = {k: args.get(k) for k, v in case["args"].items() if not _same(v, args.get(k))}
                out.trials.append(Trial("args", case["id"], not wrong, f"expected {case['args']}, differing: {wrong}" if wrong else ""))
        return out
