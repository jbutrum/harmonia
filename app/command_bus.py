"""Internal Command Bus for Harmonia live VJ, MIDI, and DMX-ready dispatch."""

from __future__ import annotations

from typing import Any, Callable


CommandHandler = Callable[[Any], Any]
CommandListener = Callable[[str, Any], None]


class CommandBus:
    """Single dispatch(action_id, value) hub for UI, MIDI, and DMX triggers."""

    def __init__(self) -> None:
        self._handlers: dict[str, CommandHandler] = {}
        self._listeners: list[CommandListener] = []

    def register(self, action_id: str, handler: CommandHandler) -> None:
        key = str(action_id or "").strip()
        if key:
            self._handlers[key] = handler

    def unregister(self, action_id: str) -> None:
        self._handlers.pop(str(action_id or "").strip(), None)

    def subscribe(self, listener: CommandListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def list_actions(self) -> list[str]:
        return sorted(self._handlers.keys())

    def dispatch(self, action_id: str, value: Any = None) -> Any:
        key = str(action_id or "").strip()
        handler = self._handlers.get(key)
        if handler is None:
            return None
        result = handler(value)
        for listener in list(self._listeners):
            try:
                listener(key, value)
            except Exception:
                pass
        return result
