"""The interface a dataset backend implements.

A payload is what follows the notation key: `sales`, `sales:schema`. A backend
also runs the SELECT in a ds:sql notation, read-only. It lists the handles it can resolve, expands one into text, and suggests close matches for one it
cannot. The SQLite backend is the only one so far; the interface is kept small so that another
(GraphQL, say) can be added without touching notation finding or the hooks.
"""

from __future__ import annotations

from typing import Protocol


class NotFound(Exception):
    """A payload the backend cannot resolve. `message` is shown to the model as the error."""

    def __init__(self, message: str, suggestions: list[str] | None = None):
        super().__init__(message)
        self.message = message
        self.suggestions = suggestions or []

    def text(self) -> str:
        """The message, with suggestions if there are any."""
        if not self.suggestions:
            return self.message
        return f"{self.message} Did you mean: {', '.join(self.suggestions)}?"


class Backend(Protocol):
    def list_handles(self) -> list[str]:
        """Every payload this backend can resolve."""
        ...

    def expand(self, payload: str) -> str:
        """The expanded form's text for a payload. Raises NotFound if it cannot be resolved."""
        ...

    def suggest(self, payload: str) -> list[str]:
        """Handles close to an unresolvable payload, best first; may be empty."""
        ...

    def query(self, sql: str) -> str:
        """The expanded form's text for a read-only SELECT. Raises NotFound if it cannot be run."""
        ...
