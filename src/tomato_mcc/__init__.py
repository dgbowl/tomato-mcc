from typing import Literal

import psutil
from pydantic import Field
from tomato.driverinterface_3_0 import Settings

if psutil.WINDOWS:
    from .win import Component, DriverInterface
elif psutil.LINUX:
    from .lin import Component, DriverInterface


class Settings(Settings):
    action_interval: float = 1.0
    idle_measurement_interval: int | None = 10
    dllpath: str
    tc_type: dict["str", Literal["J", "K"]] = Field(..., default_factory=dict)


__all__ = ["Component", "DriverInterface", "Settings"]
