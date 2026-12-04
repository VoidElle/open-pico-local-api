from dataclasses import dataclass
from typing import List, Optional

# par_amb / par_ext layout, raw values x100:
# [0] temperature, [1] humidity, [2] air quality index, [3] CO2, [4] unknown.
_TEMPERATURE = 0
_HUMIDITY = 1
_CO2 = 3
_NOT_AVAILABLE = -999
# Same validity range as the official app: outside it the CO2 value is not shown.
_CO2_RAW_MIN = 30000
_CO2_RAW_MAX = 300000


def _raw(values: List[int], index: int) -> Optional[int]:
    """Return values[index], or None when missing, not a number or not available.

    0 also counts as missing: devices without the sensor, or right after a
    reboot, send 0 in the fields they do not fill.
    """
    if not isinstance(values, (list, tuple)) or len(values) <= index:
        return None
    raw = values[index]
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw in (0, _NOT_AVAILABLE):
        return None
    return raw


@dataclass
class ParameterArraysModel:
    """Device parameter arrays"""
    realtime: List[int]  # par_rt
    minmax: List[int]  # par_mm
    ambient: List[int]  # par_amb
    external: List[int]  # par_ext
    errors: List[List[int]]  # err
    manual: List[int]  # man

    @property
    def has_errors(self) -> bool:
        """Check if device has any errors."""
        return any(len(err_list) > 0 for err_list in self.errors)

    @property
    def active_errors(self) -> List[int]:
        """Get all active error codes."""
        errors = []
        for err_list in self.errors:
            errors.extend(err_list)
        return errors

    # The device refreshes par_amb while it extracts room air and holds it while
    # it supplies outdoor air, so these stay steady in the alternating modes,
    # unlike the live v_tmpr / v_umd readings.

    @property
    def room_temperature(self) -> Optional[float]:
        """Room temperature in °C from par_amb[0], or None when not available."""
        raw = _raw(self.ambient, _TEMPERATURE)
        return None if raw is None else round(raw / 100, 1)

    @property
    def room_humidity(self) -> Optional[float]:
        """Room relative humidity in % from par_amb[1], or None when not available."""
        raw = _raw(self.ambient, _HUMIDITY)
        return None if raw is None else round(raw / 100, 1)

    @property
    def room_co2(self) -> Optional[int]:
        """Room CO2 in ppm from par_amb[3], or None without a valid reading.

        The CO2 sensor runs only in the CO2 modes, so expect None in the others.
        """
        raw = _raw(self.ambient, _CO2)
        if raw is None or not _CO2_RAW_MIN <= raw <= _CO2_RAW_MAX:
            return None
        return round(raw / 100)
