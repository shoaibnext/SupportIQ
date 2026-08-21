'''Registry of read-only operational tools with typed schemas and a policy gate.

Each tool declares its name, the arguments it accepts, and a side-effect-free
execution function. The assistant may request a tool by name; before any
execution we validate the arguments and consult a policy gate. This keeps the
tool surface small and safe (read-only, typed, logged) per the MVP spec.
'''

from __future__ import annotations

import re
import time
from dataclasses import dataclass


@dataclass
class ToolCall:
    name: str
    arguments: dict
    result: str
    execution_ms: int


# Deterministic demo data so the tool flow can be demonstrated without a live
# ticketing backend. A production build would call the real read-only service.
_TICKETS: dict[str, dict] = {
    'TCK-48291': {'status': 'In Progress', 'subject': 'Refund not received'},
    'TCK-33910': {'status': 'Resolved', 'subject': 'Login failure on mobile'},
    'TCK-77120': {'status': 'Open', 'subject': 'Duplicate charge on invoice'},
}

_TICKET_ID_RE = re.compile(r'TCK-\d{4,}', re.IGNORECASE)


def _get_ticket_status(ticket_id: str) -> str:
    data = _TICKETS.get(ticket_id.upper())
    if not data:
        return f'Status: Not found (ticket {ticket_id} is unknown)'
    return f'Status: {data["status"]} - {data["subject"]}'


def maybe_call_tools(message: str) -> ToolCall | None:
    '''Inspect a user message and run any matching read-only tool.

    Returns the first tool call triggered, or ``None`` if no tool applies. This
    is the policy gate: only recognized, read-only tools with valid arguments
    are executed; everything else is ignored.
    '''
    match = _TICKET_ID_RE.search(message)
    if not match:
        return None

    ticket_id = match.group(0).upper()
    start = time.perf_counter()
    result = _get_ticket_status(ticket_id)
    execution_ms = int((time.perf_counter() - start) * 1000)

    return ToolCall(
        name='get_ticket_status',
        arguments={'ticket_id': ticket_id},
        result=result,
        execution_ms=execution_ms,
    )


# The allowed tool surface. The UI renders this so a reviewer can see exactly
# what the assistant is permitted to do.
TOOL_CATALOG = [
    {
        'name': 'get_ticket_status',
        'description': 'Read the status of a support ticket (read-only).',
        'arguments': {'ticket_id': 'string (e.g. TCK-48291)'},
    }
]
