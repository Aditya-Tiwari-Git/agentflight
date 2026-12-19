"""Deterministic invoice workflow; provider outputs are injectable and recordable."""
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.services.replay import RecordedProvider

GRAPH_REVISION = "invoice-demo-v1"
FIXED_GRAPH_REVISION = "invoice-demo-v2-fixed-selector"
CUSTOMER = {"id": "C-104", "name": "Casey Example", "tier": "standard"}
INVOICES = [
    {"id": "INV-001", "issued_at": "2025-01-10", "payment_status": "paid", "total": 120.0},
    {"id": "INV-009", "issued_at": "2025-03-02", "payment_status": "pending", "total": 245.0},
]
NODE_NAMES = {"get_customer", "get_invoices", "select_invoice", "read_status", "format_answer"}
CUSTOMER_TOOL_SCHEMA = {
    "type": "object", "properties": {"customer_id": {"type": "string", "const": "C-104"}},
    "required": ["customer_id"], "additionalProperties": False,
}
CUSTOMER_RESULT_SCHEMA = {
    "type": "object", "properties": {
        "id": {"type": "string"}, "name": {"type": "string"},
        "tier": {"type": "string"},
    }, "required": ["id", "name", "tier"], "additionalProperties": False,
}
INVOICE_TOOL_SCHEMA = {
    "type": "object", "properties": {"customer_id": {"type": "string", "const": "C-104"}},
    "required": ["customer_id"], "additionalProperties": False,
}
INVOICE_RESULT_SCHEMA = {
    "type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string", "pattern": "^INV-[0-9]{3}$"},
        "issued_at": {"type": "string", "format": "date"},
        "payment_status": {"enum": ["paid", "pending", "failed"]},
        "total": {"type": "number", "exclusiveMinimum": 0},
    }, "required": ["id", "issued_at", "payment_status", "total"],
        "additionalProperties": False},
}
STATUS_TOOL_SCHEMA = {
    "type": "object", "properties": {
        "invoice_id": {"type": "string", "pattern": "^INV-[0-9]{3}$"},
    }, "required": ["invoice_id"], "additionalProperties": False,
}
STATUS_RESULT_SCHEMA = {
    "type": "object", "properties": {
        "payment_status": {"enum": ["paid", "pending", "failed"]},
    }, "required": ["payment_status"], "additionalProperties": False,
}


class InvoiceState(TypedDict, total=False):
    customer_id: str
    question: str
    customer: dict
    invoices: list[dict]
    selected_invoice: dict
    payment_status: str
    answer: str
    evidence: list[dict]
    tool_calls: list[dict]


def _with_evidence(state: InvoiceState, entry: dict) -> list[dict]:
    return [*state.get("evidence", []), entry]


def _with_call(state: InvoiceState, call: dict) -> list[dict]:
    return [*state.get("tool_calls", []), call]


def _recorded_tool(provider: RecordedProvider, state: InvoiceState, *, operation: str,
                   arguments: dict[str, Any], node: str, handler: Any,
                   schema: dict | None = None,
                   response_schema: dict | None = None) -> tuple[Any, dict]:
    return provider.call_tool(
        operation, arguments, span_context=node, handler=handler,
        schema=schema, response_schema=response_schema,
    )


def build_invoice_graph(
    provider: RecordedProvider | None = None, *, start_node: str = "get_customer",
    selector: str = "first", invoice_fixture: list[dict] | None = None,
):
    if start_node not in NODE_NAMES:
        raise ValueError(f"unsupported graph start node: {start_node}")
    if selector not in {"first", "latest"}:
        raise ValueError(f"unsupported invoice selection policy: {selector}")
    provider = provider or RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    invoice_data = invoice_fixture if invoice_fixture is not None else INVOICES

    def get_customer(state: InvoiceState) -> InvoiceState:
        customer, call = _recorded_tool(
            provider, state, operation="customer.lookup",
            arguments={"customer_id": state["customer_id"]},
            node="get_customer", handler=lambda: CUSTOMER,
            schema=CUSTOMER_TOOL_SCHEMA, response_schema=CUSTOMER_RESULT_SCHEMA,
        )
        entry = {"step": "customer.lookup", "customer_id": state["customer_id"], "result": customer}
        return {"customer": customer, "evidence": _with_evidence(state, entry),
                "tool_calls": _with_call(state, call)}

    def get_invoices(state: InvoiceState) -> InvoiceState:
        invoices, call = _recorded_tool(
            provider, state, operation="invoices.list",
            arguments={"customer_id": state["customer_id"]},
            node="get_invoices", handler=lambda: invoice_data,
            schema=INVOICE_TOOL_SCHEMA, response_schema=INVOICE_RESULT_SCHEMA,
        )
        entry = {"step": "invoices.list", "customer_id": state["customer_id"], "result": invoices}
        return {"invoices": invoices, "evidence": _with_evidence(state, entry),
                "tool_calls": _with_call(state, call)}

    def select_first_invoice(state: InvoiceState) -> InvoiceState:
        # Intentional demo fault: oldest is first, but the selector assumes newest.
        if selector == "latest":
            selected = max(state["invoices"], key=lambda invoice: invoice["issued_at"])
        else:
            selected = state["invoices"][0]
        entry = {
            "step": "invoice.select", "selected": selected["id"],
            "policy": "latest issued_at" if selector == "latest" else "first item",
        }
        return {"selected_invoice": selected, "evidence": _with_evidence(state, entry)}

    def read_status(state: InvoiceState) -> InvoiceState:
        invoice = state["selected_invoice"]
        status, call = _recorded_tool(
            provider, state, operation="invoice.status", arguments={"invoice_id": invoice["id"]},
            node="read_status", handler=lambda: {"payment_status": invoice["payment_status"]},
            schema=STATUS_TOOL_SCHEMA, response_schema=STATUS_RESULT_SCHEMA,
        )
        entry = {"step": "invoice.status", "invoice_id": invoice["id"],
                 "status": status["payment_status"]}
        return {
            "payment_status": status["payment_status"],
            "evidence": _with_evidence(state, entry),
            "tool_calls": _with_call(state, call),
        }

    def format_answer(state: InvoiceState) -> InvoiceState:
        invoice = state["selected_invoice"]
        answer = (
            f"Invoice {invoice['id']} issued {invoice['issued_at']} "
            f"is {state['payment_status']}."
        )
        entry = {"step": "answer.format", "answer": answer}
        return {"answer": answer, "evidence": _with_evidence(state, entry)}

    nodes = {
        "get_customer": get_customer,
        "get_invoices": get_invoices,
        "select_invoice": select_first_invoice,
        "read_status": read_status,
        "format_answer": format_answer,
    }
    order = list(nodes)
    graph = StateGraph(InvoiceState)
    for name, function in nodes.items():
        graph.add_node(name, function)
    start_index = order.index(start_node)
    graph.add_edge(START, start_node)
    for name, next_name in zip(order[start_index:], order[start_index + 1:], strict=False):
        graph.add_edge(name, next_name)
    graph.add_edge(order[-1], END)
    return graph.compile()


invoice_graph = build_invoice_graph()
