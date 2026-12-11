"""Human-in-the-Loop (HITL) hardware-store pickup cart reservation tool (Pillar 3, Criterion 12)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from shopbench.config.settings import DEFAULT_CATALOG_PATH, get_settings
from shopbench.observability.tracing import traced_span
from shopbench.schemas import CartLineItemInput, HardwarePickupCartRequest, ToolErrorResponse
from shopbench.security.pii_redactor import redact_pii_in_mapping, redact_pii_in_text


def _load_catalog() -> tuple[str, float, dict[str, dict[str, Any]]]:
    configured = Path(get_settings().catalog_data_path)
    target = configured if configured.exists() else DEFAULT_CATALOG_PATH
    payload = json.loads(target.read_text(encoding="utf-8"))
    by_sku = {str(item["sku"]).upper(): item for item in payload.get("items", [])}
    return (
        str(payload.get("store_name", "ShopBench Local Lumber & Hardware Co-op")),
        float(payload.get("sales_tax_rate", 0.0825)),
        by_sku,
    )


def reserve_hardware_pickup_cart(
    project_title: str,
    items: list[dict[str, Any]],
    store_cut_instructions: list[str] | None = None,
    project_environment: str = "indoor",
    preferred_pickup_window: str = "Saturday 9:00 AM - 12:00 PM",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Reserve an itemized lumber, fastener, finish, and store-cut pickup cart (HITL-gated).

    Purpose:
        Places a 48-hour will-call lumber & hardware hold at the local co-op desk, including
        exact panel/crosscut instructions (`SVC-PANEL-SAW-CUT`), ONLY after explicit
        Human-in-the-Loop (HITL) user confirmation.

    When to call:
        - Call ONLY when the user explicitly asks to reserve, hold, or place the hardware
          pickup order for an engineered build sheet.
        - Wrapped with `FunctionTool(..., require_confirmation=True)` and
          `tool_context.request_confirmation(...)` so execution pauses and displays the full
          itemized BOM, store cuts, subtotal, estimated tax, and pickup terms for approval.

    When NOT to call:
        - NEVER call speculatively while still designing or critiquing a project.
        - NEVER invent SKUs—every `sku` in `items` must exist in `hardware_catalog.json`.

    Args:
        project_title: Label for the lumber-desk pickup tag (`2` to `120` chars).
        items: Non-empty list of `{ "sku": str, "quantity": int }` dicts referencing grounded
            catalog SKUs (e.g., `[{'sku': 'LBR-PINE-1X10-8', 'quantity': 1}, ...]`).
        store_cut_instructions: Optional list of exact panel/board cut lengths for the store
            saw operator (e.g., `['Cut LBR-PINE-1X10-8 into two 36.0-in shelf planks']`).
        project_environment: Project exposure (`'indoor'`, `'outdoor'`, or `'both'`), validated
            by `SafetyGuardrailsPlugin` so indoor finishes are never reserved for outdoor builds.
        preferred_pickup_window: Desired pickup window (`'Saturday 9:00 AM - 12:00 PM'` default).

    Returns:
        - While awaiting approval: `status='pending_confirmation'` with full BOM quote, tax,
          store cuts, and pickup terms.
        - If rejected by user: `status='cancelled'` acknowledging no hold or charge was placed.
        - Once confirmed by user: `status='confirmed'` with deterministic `reservation_id`,
          itemized receipt, store cut sheet, subtotal, tax, and total USD.
    """
    with traced_span(
        "shopbench.tools.reserve_hardware_pickup_cart",
        {
            "shopbench.project_title": redact_pii_in_text(project_title),
            "shopbench.item_count": len(items or []),
            "shopbench.environment": project_environment,
        },
    ):
        try:
            parsed_items = [
                CartLineItemInput(sku=str(it["sku"]).strip().upper(), quantity=int(it["quantity"]))
                for it in (items or [])
            ]
            req = HardwarePickupCartRequest(
                project_title=redact_pii_in_text(project_title),
                items=parsed_items,
                store_cut_instructions=[
                    redact_pii_in_text(s) for s in (store_cut_instructions or [])
                ],
                project_environment=project_environment.strip().lower(),  # type: ignore[arg-type]
                preferred_pickup_window=redact_pii_in_text(preferred_pickup_window),
            )
        except (ValidationError, KeyError, TypeError, ValueError) as exc:
            return ToolErrorResponse(
                error_code="INVALID_CART_REQUEST",
                message=f"Invalid pickup cart request: {exc}",
                recovery_hint="Pass valid `{ 'sku': '...', 'quantity': int }` items and exposure in {'indoor', 'outdoor', 'both'}.",
                valid_options=["indoor", "outdoor", "both"],
            ).model_dump()

        store_name, tax_rate, catalog = _load_catalog()
        unknown_skus = [line.sku for line in req.items if line.sku not in catalog]
        if unknown_skus:
            return ToolErrorResponse(
                error_code="UNKNOWN_SKU_IN_CART",
                message=f"Unknown SKU(s) in pickup cart: {', '.join(unknown_skus)}.",
                recovery_hint="Verify every SKU via `search_hardware_and_lumber_catalog` before reserving.",
                valid_options=sorted(catalog.keys())[:10],
            ).model_dump()

        line_summaries: list[dict[str, Any]] = []
        subtotal = 0.0
        for line in req.items:
            cat_item = catalog[line.sku]
            unit_price = float(cat_item["unit_price_usd"])
            ext_price = round(unit_price * line.quantity, 2)
            subtotal += ext_price
            line_summaries.append(
                {
                    "sku": line.sku,
                    "name": cat_item["name"],
                    "quantity": line.quantity,
                    "unit_price_usd": unit_price,
                    "line_total_usd": ext_price,
                }
            )

        subtotal = round(subtotal, 2)
        estimated_tax = round(subtotal * tax_rate, 2)
        estimated_total = round(subtotal + estimated_tax, 2)

        quote_summary = {
            "store_name": store_name,
            "project_title": req.project_title,
            "project_environment": req.project_environment,
            "preferred_pickup_window": req.preferred_pickup_window,
            "line_items": line_summaries,
            "store_cut_instructions": req.store_cut_instructions,
            "subtotal_usd": subtotal,
            "estimated_tax_usd": estimated_tax,
            "estimated_total_usd": estimated_total,
            "pickup_terms": "Pay at lumber counter upon inspection; 48-hour hold; $0 cancellation fee.",
        }

        if tool_context is not None:
            tool_context.state["temp:pending_cart"] = redact_pii_in_mapping(quote_summary)
            confirmation = getattr(tool_context, "tool_confirmation", None)
            if confirmation is None:
                hint = (
                    f"Approve hardware pickup reservation for '{req.project_title}' at {store_name}? "
                    f"({len(line_summaries)} SKUs, {len(req.store_cut_instructions)} store cut notes, "
                    f"Subtotal ${subtotal:.2f} + Est. Tax ${estimated_tax:.2f} = ${estimated_total:.2f}; "
                    f"Window: {req.preferred_pickup_window}; Pay at counter, 48-hr hold)."
                )
                tool_context.request_confirmation(hint=hint, payload=quote_summary)
                return {
                    "status": "pending_confirmation",
                    "message": "Awaiting explicit maker confirmation before placing hardware pickup hold.",
                    "quote": quote_summary,
                }

            if not getattr(confirmation, "confirmed", False):
                return {
                    "status": "cancelled",
                    "message": "Hardware pickup reservation cancelled by maker—no order or hold was placed.",
                    "quote": quote_summary,
                }

        digest = hashlib.sha256(
            f"{req.project_title}:{subtotal}:{len(line_summaries)}".encode()
        ).hexdigest()[:8].upper()
        reservation_id = f"SB-PICKUP-{digest}"

        confirmed_payload = {
            "status": "confirmed",
            "reservation_id": reservation_id,
            "message": (
                f"Will-call lumber & hardware pickup cart {reservation_id} reserved at {store_name} "
                f"for {req.preferred_pickup_window}."
            ),
            **quote_summary,
        }
        if tool_context is not None:
            tool_context.state["temp:pending_cart"] = redact_pii_in_mapping(confirmed_payload)
        return confirmed_payload


reserve_hardware_pickup_cart_tool = FunctionTool(
    reserve_hardware_pickup_cart,
    require_confirmation=True,
)
