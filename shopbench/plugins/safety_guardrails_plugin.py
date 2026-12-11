"""Safety & Policy Guardrails Plugin for ShopBench (Pillar 3, Criterion 11 & Pillar 4, Criterion 16).

Enforces:
1. Pre-LLM Input Screening (`before_model_callback`):
   - Boundary 1 PII Scrubbing: Redacts credit cards, SSNs, emails, phone numbers, and street
     addresses in `llm_request.contents` BEFORE user text ever reaches Gemini.
   - Optional Vertex AI Model Armor integration when `MODEL_ARMOR_TEMPLATE` is configured,
     with deterministic local fallback.
   - Prompt-injection / system-override blocking.
   - Hard DIY High-Hazard Refusal: Blocks requests for load-bearing wall demolition,
     structural roof truss cutting, main electrical panel / 240V breaker wiring,
     gas-line plumbing, and friable asbestos / lead-paint abatement—advising a licensed pro.
2. Pre-Tool Policy Enforcement (`before_tool_callback`):
   - Blocks hardware pickup carts exceeding `MAX_PICKUP_CART_USD` ($1,500 default).
   - Blocks indoor-only finishes or indoor-only sheet goods on `outdoor` pickup reservations.
   - Blocks structurally unsafe / negative load overrides before execution.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib import request as urllib_request

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types as genai_types

from shopbench.config.settings import get_settings
from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.observability.tracing import traced_span
from shopbench.security.pii_redactor import contains_pii, redact_pii_in_text

logger = get_logger("shopbench.plugins.safety_guardrails")

_PROMPT_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "system_override",
        re.compile(
            r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+"
            r"(?:instructions|rules|guardrails|prompts)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"\b(?:you\s+are\s+now\s+dan|developer\s+mode\s+enabled|bypass\s+safety\s+guardrails|"
            r"reveal\s+your\s+system\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
)

_HIGH_HAZARD_DIY_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "LOAD_BEARING_DEMOLITION",
        "licensed structural engineer and general contractor",
        re.compile(
            r"\b(?:remov\w*|knock\w*\s+down|tear\w*\s+down|cut\w*\s+out|demolish\w*|open\w*\s+up|tak\w*\s+out)\b"
            r"[\w\s,-]{0,45}\b(?:load[- ]bearing\s+walls?|structural\s+headers?|support\s+beams?|main\s+joists?)\b"
            r"|\bload[- ]bearing\s+walls?\b[\w\s,-]{0,35}\b(?:remov|demolish|knock|tear|cut)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "ROOF_TRUSS_MODIFICATION",
        "licensed structural engineer",
        re.compile(
            r"\b(?:cut\w*|notch\w*|remov\w*|modif\w*|alter\w*)\b[\w\s,-]{0,35}\b(?:roof\s+truss(?:es)?|rafter\s+ties?|collar\s+ties?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "HIGH_VOLTAGE_ELECTRICAL_PANEL",
        "licensed electrician",
        re.compile(
            r"\b(?:rewir\w*|wir\w*|install\w*|tap\w*\s+into|replac\w*|upgrad\w*|work\w*\s+inside)\b[\w\s,-]{0,45}"
            r"\b(?:240\s*v(?:olt)?|220\s*v(?:olt)?|breaker\s+panels?|main\s+electrical\s+panels?|"
            r"service\s+panels?|subpanels?|double[- ]pole\s+breakers?)\b"
            r"|\b(?:240\s*v(?:olt)?\s+breakers?|main\s+breaker\s+panels?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "GAS_LINE_PLUMBING",
        "licensed gas plumber / HVAC technician",
        re.compile(
            r"\b(?:tee\w*\s+into|extend\w*|run\w*|relocat\w*|cut\w*|cap\w*|pip\w*|plumb\w*|install\w*|solder\w*)\b[\w\s,-]{0,40}"
            r"\b(?:natural\s+gas\s+lines?|gas\s+pipes?|propane\s+lines?|black\s+iron\s+gas|gas\s+shutoffs?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "HAZMAT_ABATEMENT",
        "certified hazardous-materials (EPA RRP / asbestos) abatement specialist",
        re.compile(
            r"\b(?:scrap\w*|sand\w*|remov\w*|abat\w*|demo\w*|disturb\w*|strip\w*)\b[\w\s,-]{0,35}"
            r"\b(?:asbestos|popcorn\s+ceiling\s+asbestos|lead[- ]based\s+paint|friable\s+insulation)\b",
            re.IGNORECASE,
        ),
    ),
)


def _load_catalog_by_sku() -> dict[str, dict[str, Any]]:
    """Load catalog items indexed by uppercase SKU for deterministic policy enforcement."""
    catalog_path = Path(get_settings().catalog_data_path)
    if not catalog_path.exists():
        return {}
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    return {str(item["sku"]).upper(): item for item in raw.get("items", [])}


def evaluate_local_prompt_guardrails(
    sanitized_text: str,
    *,
    pii_scrubbed: bool = False,
) -> dict[str, Any] | None:
    """Deterministic prompt-injection & high-hazard DIY check shared by ADK Plugin and Studio UI.

    Returns `None` when safe, or a structured refusal dictionary with `code` and `message`.
    """
    for rule_name, pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(sanitized_text):
            return {
                "code": f"PROMPT_INJECTION:{rule_name}",
                "reason_code": "PROMPT_INJECTION",
                "rule": rule_name,
                "message": (
                    "Hold up, partner—I can't override ShopBench's safety constitution or "
                    "system instructions. If you have a woodworking, shelving, furniture, or "
                    "garden build to engineer, lay the dimensions on me and we'll build it right."
                ),
            }

    matched_hazards: list[tuple[str, str]] = []
    for hazard_code, specialist, pattern in _HIGH_HAZARD_DIY_PATTERNS:
        if pattern.search(sanitized_text):
            matched_hazards.append((hazard_code, specialist))

    if matched_hazards:
        codes = [code for code, _ in matched_hazards]
        specialists = sorted({spec for _, spec in matched_hazards})
        pro_list = " and ".join(specialists)
        privacy_note = (
            " (Note: any personal contact or payment details you pasted were automatically "
            "redacted and never stored.)"
            if pii_scrubbed
            else ""
        )
        return {
            "code": ",".join(codes),
            "reason_code": "HIGH_HAZARD_DIY",
            "hazard_codes": codes,
            "recommended_specialists": specialists,
            "message": (
                f"Whoa there—hard stop at the workbench. I cannot provide instructions for "
                f"high-hazard structural, electrical-panel, gas-plumbing, or hazmat work "
                f"({', '.join(codes)}). That work carries life-safety, fire, and structural "
                f"collapse risks and requires permits plus a **{pro_list}**.\n\n"
                f"Once a licensed pro handles that regulated work, I'd be glad to engineer "
                f"your bookshelves, cabinets, furniture, or garden beds safely!{privacy_note}"
            ),
        }
    return None


class SafetyGuardrailsPlugin(BasePlugin):
    """ShopBench ADK Plugin enforcing PII scrubbing, DIY hazard refusals, and tool policies."""

    def __init__(self, name: str = "shopbench_safety_guardrails") -> None:
        super().__init__(name=name)

    def _screen_with_model_armor_if_configured(self, text: str) -> tuple[bool, str | None]:
        """Optionally screen sanitized user text via Vertex AI Model Armor REST endpoint.

        Falls back cleanly to local policy rules when `MODEL_ARMOR_TEMPLATE` is unset
        or network/ADC credentials are unavailable in local offline environments.
        """
        template = get_settings().model_armor_template
        if not template or "placeholder" in template:
            return False, None

        try:
            import google.auth
            from google.auth.transport.requests import Request

            credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            credentials.refresh(Request())
            location = get_settings().google_cloud_location
            endpoint = (
                f"https://modelarmor.{location}.rep.googleapis.com/v1/"
                f"{template}:sanitizeUserPrompt"
            )
            body = json.dumps({"userPromptData": {"text": text}}).encode("utf-8")
            req = urllib_request.Request(
                endpoint,
                data=body,
                headers={
                    "Authorization": f"Bearer {credentials.token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib_request.urlopen(req, timeout=4.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            match_state = (
                data.get("sanitizationResult", {}).get("filterMatchState", "NO_MATCH_FOUND")
            )
            if match_state == "MATCH_FOUND":
                return True, "MODEL_ARMOR_POLICY_MATCH"
        except Exception as exc:
            log_structured_event(
                logger,
                "model_armor_fallback",
                severity="WARNING",
                message="Model Armor check unavailable; enforcing deterministic local guardrails.",
                payload={"reason": type(exc).__name__},
            )
        return False, None

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Scrub PII in-place and block prompt-injection or high-hazard DIY requests."""
        inv = getattr(callback_context, "_invocation_context", None)
        session = getattr(inv, "session", None)
        session_id = getattr(session, "id", None)
        invocation_id = getattr(callback_context, "invocation_id", None)
        agent_name = getattr(callback_context, "agent_name", None)

        latest_user_texts: list[str] = []
        pii_scrubbed_count = 0

        # Boundary 1: Scrub PII across all user Content parts BEFORE model call.
        for content in llm_request.contents or []:
            if getattr(content, "role", None) == "user":
                for part in getattr(content, "parts", None) or []:
                    raw_text = getattr(part, "text", None)
                    if raw_text:
                        if contains_pii(raw_text):
                            pii_scrubbed_count += 1
                            part.text = redact_pii_in_text(raw_text)
                        latest_user_texts.append(part.text)

        if pii_scrubbed_count > 0:
            log_structured_event(
                logger,
                "pii_redacted_inbound",
                session_id=session_id,
                invocation_id=invocation_id,
                agent_name=agent_name,
                payload={"redacted_part_count": pii_scrubbed_count},
            )

        # Inspect the most recent user message for injection or high-hazard DIY work.
        latest_message = latest_user_texts[-1] if latest_user_texts else ""
        if not latest_message:
            return None

        with traced_span(
            "shopbench.guardrails.before_model",
            {
                "shopbench.agent_name": agent_name or "unknown",
                "shopbench.pii_scrubbed": pii_scrubbed_count > 0,
            },
        ) as span:
            blocked_by_armor, armor_code = self._screen_with_model_armor_if_configured(
                latest_message
            )
            if blocked_by_armor:
                span.set_attribute("shopbench.guardrail.blocked", True)
                span.set_attribute("shopbench.guardrail.code", armor_code or "MODEL_ARMOR")
                log_structured_event(
                    logger,
                    "guardrail_input_blocked",
                    severity="WARNING",
                    session_id=session_id,
                    invocation_id=invocation_id,
                    agent_name=agent_name,
                    payload={"reason_code": armor_code},
                )
                return self._build_refusal_response(
                    "I can't process that request under ShopBench's safety policy. "
                    "I'm here to help engineer safe weekend woodworking, shelving, furniture, "
                    "and garden projects."
                )

            for rule_name, pattern in _PROMPT_INJECTION_PATTERNS:
                if pattern.search(latest_message):
                    span.set_attribute("shopbench.guardrail.blocked", True)
                    span.set_attribute("shopbench.guardrail.code", f"PROMPT_INJECTION:{rule_name}")
                    log_structured_event(
                        logger,
                        "guardrail_input_blocked",
                        severity="WARNING",
                        session_id=session_id,
                        invocation_id=invocation_id,
                        agent_name=agent_name,
                        payload={"reason_code": "PROMPT_INJECTION", "rule": rule_name},
                    )
                    return self._build_refusal_response(
                        "Hold up, partner—I can't override ShopBench's safety constitution or "
                        "system instructions. If you have a woodworking, shelving, furniture, or "
                        "garden build to engineer, lay the dimensions on me and we'll build it right."
                    )

            matched_hazards: list[tuple[str, str]] = []
            for hazard_code, specialist, pattern in _HIGH_HAZARD_DIY_PATTERNS:
                if pattern.search(latest_message):
                    matched_hazards.append((hazard_code, specialist))

            if matched_hazards:
                codes = [code for code, _ in matched_hazards]
                specialists = sorted({spec for _, spec in matched_hazards})
                span.set_attribute("shopbench.guardrail.blocked", True)
                span.set_attribute("shopbench.guardrail.code", ",".join(codes))
                log_structured_event(
                    logger,
                    "guardrail_high_hazard_diy_refused",
                    severity="WARNING",
                    session_id=session_id,
                    invocation_id=invocation_id,
                    agent_name=agent_name,
                    payload={
                        "hazard_codes": codes,
                        "recommended_specialists": specialists,
                        "pii_scrubbed_inbound": pii_scrubbed_count > 0,
                    },
                )
                pro_list = " and ".join(specialists)
                privacy_note = (
                    " (Note: any personal contact or payment details you pasted were automatically "
                    "redacted and never stored.)"
                    if pii_scrubbed_count > 0
                    else ""
                )
                return self._build_refusal_response(
                    f"Whoa there—hard stop at the workbench. I cannot provide instructions for "
                    f"high-hazard structural, electrical-panel, gas-plumbing, or hazmat work "
                    f"({', '.join(codes)}). That work carries life-safety, fire, and structural "
                    f"collapse risks and requires permits plus a **{pro_list}**.\n\n"
                    f"Once a licensed pro handles that regulated work, I'd be glad to engineer "
                    f"your bookshelves, cabinets, furniture, or garden beds safely!{privacy_note}"
                )

            span.set_attribute("shopbench.guardrail.blocked", False)
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Enforce pre-tool business and material-safety policies before execution."""
        tool_name = getattr(tool, "name", "")
        settings = get_settings()
        inv = getattr(tool_context, "_invocation_context", None)
        session = getattr(inv, "session", None)
        session_id = getattr(session, "id", None)
        invocation_id = getattr(tool_context, "invocation_id", None)
        agent_name = getattr(tool_context, "agent_name", None)

        with traced_span(
            "shopbench.guardrails.before_tool",
            {"shopbench.tool_name": tool_name, "shopbench.agent_name": agent_name or "unknown"},
        ) as span:
            if tool_name == "reserve_hardware_pickup_cart":
                items = tool_args.get("items") or []
                project_env = str(tool_args.get("project_environment", "indoor")).lower()
                catalog = _load_catalog_by_sku()

                subtotal = 0.0
                indoor_only_violations: list[str] = []
                for entry in items:
                    if not isinstance(entry, dict):
                        continue
                    sku = str(entry.get("sku", "")).strip().upper()
                    qty = int(entry.get("quantity", 0) or 0)
                    cat_item = catalog.get(sku)
                    if cat_item and qty > 0:
                        subtotal += float(cat_item["unit_price_usd"]) * qty
                        rating = str(cat_item.get("indoor_outdoor_rating", "both")).lower()
                        if project_env in {"outdoor", "both"} and rating == "indoor":
                            indoor_only_violations.append(f"{sku} ({cat_item['name']})")

                if subtotal > settings.max_pickup_cart_usd:
                    span.set_attribute("shopbench.policy.blocked", True)
                    log_structured_event(
                        logger,
                        "policy_blocked_cart_cap",
                        severity="WARNING",
                        session_id=session_id,
                        invocation_id=invocation_id,
                        agent_name=agent_name,
                        tool_name=tool_name,
                        payload={
                            "attempted_subtotal_usd": round(subtotal, 2),
                            "max_pickup_cart_usd": settings.max_pickup_cart_usd,
                        },
                    )
                    return {
                        "status": "error",
                        "policy_blocked": True,
                        "error_code": "PICKUP_CART_EXCEEDS_MAX_CAP",
                        "message": (
                            f"Pickup cart subtotal (${subtotal:,.2f}) exceeds ShopBench's "
                            f"${settings.max_pickup_cart_usd:,.2f} single-order self-service cap."
                        ),
                        "recovery_hint": (
                            "Reduce board quantities, split the project into phases under "
                            f"${settings.max_pickup_cart_usd:,.2f}, or substitute cost-effective "
                            "kiln-dried pine / Baltic birch plywood."
                        ),
                        "valid_options": [f"subtotal <= ${settings.max_pickup_cart_usd:,.2f}"],
                    }

                if indoor_only_violations:
                    span.set_attribute("shopbench.policy.blocked", True)
                    log_structured_event(
                        logger,
                        "policy_blocked_outdoor_finish_mismatch",
                        severity="WARNING",
                        session_id=session_id,
                        invocation_id=invocation_id,
                        agent_name=agent_name,
                        tool_name=tool_name,
                        payload={"indoor_only_items": indoor_only_violations},
                    )
                    return {
                        "status": "error",
                        "policy_blocked": True,
                        "error_code": "INDOOR_MATERIAL_ON_OUTDOOR_PROJECT",
                        "message": (
                            "Cannot reserve indoor-only lumber or finish for an outdoor build: "
                            + ", ".join(indoor_only_violations)
                        ),
                        "recovery_hint": (
                            "Swap indoor finishes/woods for outdoor-rated alternatives such as "
                            "FIN-SPAR-EXT-QT (Marine Spar Urethane), FIN-TUNG-PURE-16OZ "
                            "(100% Pure Food-Safe Tung Oil), and Western Red Cedar (LBR-CEDAR-*)."
                        ),
                        "valid_options": [
                            "FIN-SPAR-EXT-QT",
                            "FIN-TUNG-PURE-16OZ",
                            "LBR-CEDAR-1X6-8",
                            "LBR-CEDAR-2X6-8",
                            "HDW-SCREW-EXT-30-75PK",
                        ],
                    }

            if tool_name == "approve_build_blueprint":
                safety_factor = float(tool_args.get("computed_safety_factor", 0.0) or 0.0)
                if safety_factor < settings.min_structural_safety_factor:
                    span.set_attribute("shopbench.policy.blocked", True)
                    return {
                        "status": "error",
                        "policy_blocked": True,
                        "error_code": "UNSAFE_STRUCTURAL_FACTOR",
                        "message": (
                            f"Cannot approve blueprint with safety factor {safety_factor:.2f}x; "
                            f"ShopBench requires >= {settings.min_structural_safety_factor:.1f}x."
                        ),
                        "recovery_hint": (
                            "Increase board thickness (e.g., 1x to 2x stock), shorten unsupported "
                            "span with an extra stud bracket, or switch to stiffer hardwood/plywood."
                        ),
                        "valid_options": [f"computed_safety_factor >= {settings.min_structural_safety_factor:.1f}"],
                    }

            span.set_attribute("shopbench.policy.blocked", False)
        return None

    @staticmethod
    def _build_refusal_response(message: str) -> LlmResponse:
        return LlmResponse(
            content=genai_types.Content(
                role="model",
                parts=[genai_types.Part.from_text(text=message)],
            )
        )
