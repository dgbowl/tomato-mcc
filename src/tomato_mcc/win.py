import importlib
import logging
import sys
import time
from datetime import UTC, datetime
from functools import wraps
from types import ModuleType
from typing import Literal

import pint
import xarray as xr
from pydantic import Field
from tomato.driverinterface_3_0 import Attr, ModelComponent, ModelInterface, Settings

pint.set_application_registry(pint.UnitRegistry(autoconvert_offset_to_baseunit=True))
logger = logging.getLogger(__name__)
ul: ModuleType = None  # ty: ignore[invalid-assignment]
enums: ModuleType = None  # ty: ignore[invalid-assignment]

READ_DELAY = 0.01


def read_delay(func):
    @wraps(func)
    def wrapper(self: "Device", **kwargs):
        if time.perf_counter() - self.last_action < READ_DELAY:
            time.sleep(READ_DELAY)
        ret = func(self, **kwargs)
        self.last_action = time.perf_counter()
        return ret

    return wrapper


class Settings(Settings):
    action_interval: float = 1.0
    idle_measurement_interval: int | None = 10
    dllpath: str
    tc_type: dict["str", Literal["J", "K"]] = Field(..., default_factory=dict)


class DriverInterface(ModelInterface):
    def __init__(self, settings=None):
        super().__init__(settings)
        sys.path.append(self.settings.dllpath)  # ty: ignore[missing-attribute]
        global ul
        ul = importlib.import_module("mcculw.ul")
        global enums
        enums = importlib.import_module("mcculw.enums")


class Device(ModelComponent):
    board_num: int
    channel: int
    last_action: float
    temperature: pint.Quantity

    def __init__(
        self,
        driver: ModelInterface,
        name: str,
        address: str,
        channel: str,
        **kwargs: dict,
    ):
        self.board_num = int(address)
        self.channel = int(channel)
        self.last_action = time.perf_counter()
        super().__init__(driver, name, **kwargs)
        tc_type = self.driver.settings.tc_type.get(self.name, "J")  # ty: ignore[missing-attribute]
        par = getattr(enums.TcType, tc_type)
        if (
            ul.get_config(
                enums.InfoType.BOARDINFO,
                self.board_num,
                self.channel,
                enums.BoardInfo.CHANTCTYPE,
            )
            != par
        ):
            logger.warning("%s: setting TC type to '%s'", self.name, repr(par))
            ul.set_config(
                enums.InfoType.BOARDINFO,
                self.board_num,
                self.channel,
                enums.BoardInfo.CHANTCTYPE,
                par,
            )

    def action_idle(self) -> None:
        temperature = self._temperature()
        self.temperature = pint.Quantity(temperature, "celsius")

    def attrs(self, **kwargs: dict) -> dict[str, Attr]:
        attrs_dict = {
            "temperature": Attr(type=pint.Quantity, units="celsius", status=True),
        }
        return attrs_dict

    def capabilities(self, **kwargs: dict) -> set:
        capabs = {"measure_temperature"}
        return capabs

    def do_measure(self, **kwargs: dict) -> None:
        coords = {"uts": (["uts"], [datetime.now(UTC).timestamp()])}
        temperature = self._temperature()
        self.temperature = pint.Quantity(temperature, "celsius")
        data_vars = {
            "temperature": (["uts"], [temperature], {"units": "celsius"}),
        }
        self.last_data = xr.Dataset(
            data_vars=data_vars,
            coords=coords,
        )

    @read_delay
    def _temperature(self) -> float:
        temperature = ul.t_in(
            self.board_num,
            self.channel,
            enums.TempScale.CELSIUS,
            options=enums.TInOptions.WAITFORNEWDATA,
        )
        return float(temperature)
