"""Optional AI assistance: suggest how unfamiliar source columns map to the data model.

Used only by `bds onboard --ai` for columns the rule-based matcher could not map.
Suggestions are written into the *draft* contract marked `# AI suggestion - verify`;
a steward reviews them before the contract is enabled. The pipeline itself never
calls a model, so production runs stay deterministic and need no API key.

Requires the `anthropic` package and credentials (ANTHROPIC_API_KEY or an
`ant auth login` profile). Without them, onboarding falls back to rule-based mapping.
"""
from __future__ import annotations

import json
import logging

import pandas as pd

log = logging.getLogger(__name__)

MODEL = "claude-opus-5-5"
SYSTEM = (
    "You map columns of plant-breeding trial files to a fixed data model. "
    "For each column, choose exactly one target from the allowed list: a canonical field "
    "(field:<name>), a trait from the ontology (trait:<trait_id>), or 'ignore' when the column "
    "is not needed. Use the header, the sample values and the crop. Give the unit the values "
    "are in as written in the header or implied by the values (empty string if unknown). "
    "Prefer 'ignore' over a guess; a wrong mapping is worse than none."
)


def _schema(targets: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"mappings": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "column": {"type": "string"},
                "maps_to": {"type": "string", "enum": targets},
                "unit": {"type": "string"},
                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                "reason": {"type": "string"},
            },
            "required": ["column", "maps_to", "unit", "confidence", "reason"],
            "additionalProperties": False,
        }}},
        "required": ["mappings"],
        "additionalProperties": False,
    }


def suggest_mappings(columns: list[dict], ontology: pd.DataFrame, crop: str | None,
                     canonical_fields: tuple[str, ...], client=None) -> dict[str, dict]:
    """columns: [{'column': name, 'samples': [...], 'inferred_type': ...}] -> {column: suggestion}."""
    if not columns:
        return {}
    try:
        import anthropic
    except ImportError:          # a client can still be injected (tests, custom gateways)
        anthropic = None
        if client is None:
            log.warning("anthropic package not installed (pip install '.[ai]'); skipping AI suggestions")
            return {}
    # Exception classes resolve to () when the SDK is absent: `except ()` matches nothing.
    auth_err = anthropic.AuthenticationError if anthropic else ()
    rate_err = anthropic.RateLimitError if anthropic else ()
    status_err = anthropic.APIStatusError if anthropic else ()
    conn_err = anthropic.APIConnectionError if anthropic else ()
    traits = ontology if crop is None else ontology[ontology.crop == crop]
    targets = [f"field:{f}" for f in canonical_fields if f != "record_key"] + \
              [f"trait:{t}" for t in traits.index] + ["ignore"]
    catalogue = [{"target": f"trait:{t}", "name": r.trait_name, "unit": r.standard_unit,
                  "description": r.description} for t, r in traits.iterrows()]
    prompt = json.dumps({"crop": crop, "trait_catalogue": catalogue, "columns": columns},
                        ensure_ascii=False, default=str)
    if client is None:
        try:
            client = anthropic.Anthropic()
        except Exception as exc:  # the SDK raises at construction when no credentials are configured
            log.warning("Anthropic client unavailable (%s); skipping AI suggestions", type(exc).__name__)
            return {}
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _schema(targets)}},
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
    except auth_err:
        log.warning("no valid Anthropic credentials; skipping AI suggestions")
        return {}
    except rate_err:
        log.warning("Anthropic rate limit reached; skipping AI suggestions")
        return {}
    except status_err as exc:
        log.warning("Anthropic API error %s; skipping AI suggestions", exc.status_code)
        return {}
    except conn_err:
        log.warning("could not reach the Anthropic API; skipping AI suggestions")
        return {}
    except TypeError:  # raised by the SDK when no credentials are configured at all
        log.warning("no Anthropic credentials configured (ANTHROPIC_API_KEY); skipping AI suggestions")
        return {}

    if response.stop_reason == "refusal":
        log.warning("model declined the request; skipping AI suggestions")
        return {}
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        log.warning("AI response was not valid JSON (stop_reason=%s)", response.stop_reason)
        return {}
    known = {c["column"] for c in columns}
    out = {}
    for m in data.get("mappings", []):
        if m.get("column") in known and m.get("maps_to") in targets:   # never trust unvalidated output
            out[m["column"]] = m
    return out
