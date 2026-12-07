import logging
import time
from datetime import UTC, datetime
from functools import wraps

import pint
import uldaq
import xarray as xr
from tomato.driverinterface_3_0 import Attr, ModelComponent, ModelInterface

pint.set_application_registry(pint.UnitRegistry(autoconvert_offset_to_baseunit=True))
logger = logging.getLogger(__name__)

READ_DELAY = 0.05


def read_delay(func):
    @wraps(func)
    def wrapper(self: "Component", **kwargs):
        if time.perf_counter() - self.last_action < READ_DELAY:
            time.sleep(READ_DELAY)
        ret = func(self, **kwargs)
        self.last_action = time.perf_counter()
        return ret

    return wrapper


class DriverInterface(ModelInterface):
    def __init__(self, settings=None):
        super().__init__(settings)


class Component(ModelComponent):
    board_num: int
    channel: int
    last_action: float
    daq: uldaq.DaqDevice
    temperature: pint.Quantity

    def __init__(
        self,
        driver: DriverInterface,
        name: str,
        address: str,
        channel: str,
        **kwargs: dict,
    ):
        self.board_num = int(address)
        self.channel = int(channel)
        self.last_action = time.perf_counter()
        super().__init__(driver, name, **kwargs)
        devices = uldaq.get_daq_device_inventory(uldaq.InterfaceType.USB)
        self.daq = uldaq.DaqDevice(devices[self.board_num])
        self.daq.connect()
        cfg = self.daq.get_ai_device().get_config()
        tc_type = self.driver.settings.tc_type.get(self.name, "J")  # ty: ignore[missing-attribute]
        par = getattr(uldaq.TcType, tc_type)
        c_par = cfg.get_chan_tc_type(self.channel)
        if c_par != par:
            logger.warning("%s: setting TC type to '%s'", self.name, repr(par))
            cfg.set_chan_tc_type(self.channel, par)
        super().__init__(driver, name, **kwargs)
        self.task_list.put("measure")

    @property
    @read_delay
    def _temperature(self) -> float:
        assert self.daq is not None
        ai = self.daq.get_ai_device()
        t = ai.t_in(self.channel, uldaq.TempScale.CELSIUS)
        return float(t)

    def action_idle(self) -> None:
        temperature = self._temperature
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
        temperature = self._temperature
        self.temperature = pint.Quantity(temperature, "celsius")
        data_vars = {
            "temperature": (["uts"], [temperature], {"units": "celsius"}),
        }
        self.last_data = xr.Dataset(
            data_vars=data_vars,
            coords=coords,
        )

    def quit(self, **kwargs) -> None:
        super().quit()
        try:
            self.daq.disconnect()
        except uldaq.ul_exception.ULException:
            pass
