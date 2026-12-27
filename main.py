"""Starter full-lifecycle Turboism Python plugin."""

from __future__ import annotations

from typing import Any

from turboism.action import Action
from turboism.cubism.id import ParameterId
from turboism.plugin import PluginContext

ACTION_ID = "com.example.my-python-plugin.bump-angle"
ACTION_LABEL = "Bump Angle X (+5)"
TARGET_PARAMETER_ID = "ParamAngleX"
ANGLE_DELTA = 5.0


class StarterPlugin:
    """Registers a sample action that nudges ParamAngleX on the active model."""

    def __init__(self) -> None:
        self.ctx: PluginContext | None = None
        self.registration: Any = None

    def init(self, ctx: PluginContext) -> None:
        self.ctx = ctx
        ctx.logger().info("StarterPlugin initialized")

    def enable(self) -> None:
        if self.ctx is None:
            return
        ctx = self.ctx

        def bump_angle(_action_context: Any) -> None:
            model = ctx.cubism().model().active()
            if model is None:
                return
            parameter = model.parameters().find_by_id(ParameterId(TARGET_PARAMETER_ID))
            if parameter is not None:
                parameter.set_value(parameter.get_value() + ANGLE_DELTA)

        self.registration = ctx.actions().register(
            ACTION_ID,
            Action.of(ACTION_ID, ACTION_LABEL, bump_angle),
        )

    def disable(self) -> None:
        if self.registration is not None:
            self.registration.close()
            self.registration = None

    def shutdown(self) -> None:
        self.disable()
        self.ctx = None
