"""Unit tests for the starter Turboism Python plugin lifecycle."""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import patch

from main import StarterPlugin

EXPECTED_INIT_MESSAGE = "StarterPlugin initialized"
EXPECTED_ACTION_ID = "com.example.my-python-plugin.bump-angle"


class _FakeRegistration:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _FakeLogger:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def info(self, message: str) -> None:
        self.messages.append(message)


class _FakeActions:
    def __init__(self) -> None:
        self.registered: dict[str, Any] = {}
        self.registration = _FakeRegistration()

    def register(self, action_id: str, action: Any) -> _FakeRegistration:
        self.registered[action_id] = action
        return self.registration


class _FakeContext:
    def __init__(self) -> None:
        self._logger = _FakeLogger()
        self._actions = _FakeActions()

    def logger(self) -> _FakeLogger:
        return self._logger

    def actions(self) -> _FakeActions:
        return self._actions


class StarterPluginTests(unittest.TestCase):
    """Verifies init, enable, disable, and shutdown lifecycle transitions."""

    def test_lifecycle_registers_and_closes_action(self) -> None:
        ctx = _FakeContext()
        plugin = StarterPlugin()
        plugin.init(ctx)  # type: ignore[arg-type]
        self.assertIn(EXPECTED_INIT_MESSAGE, ctx.logger().messages)

        with patch("main.Action.of", side_effect=lambda aid, label, fn: (aid, label, fn)):
            plugin.enable()

        self.assertIn(EXPECTED_ACTION_ID, ctx.actions().registered)
        plugin.disable()
        self.assertTrue(ctx.actions().registration.closed)
        plugin.shutdown()
        self.assertIsNone(plugin.ctx)


if __name__ == "__main__":
    unittest.main()
