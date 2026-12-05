from dataclasses import dataclass
from typing import List, Optional

# par_amb layout, raw values x100:
# [0] temperature, [1] humidity, [2] air quality index, [3] CO2, [4] unknown.
_AMB_TEMPERATURE = 0
_AMB_HUMIDITY = 1
_AMB_CO2 = 3
_NOT_AVAILABLE = -999

# Same validity range as the official app: outside it the CO2 value is not shown.
_CO2_RAW_MIN = 30000
_CO2_RAW_MAX = 300000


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

    def _ambient_raw(self, index: int) -> Optional[float]:
        """Return par_amb[index], or None when missing or not available (-999)."""
        if not isinstance(self.ambient, (list, tuple)) or len(self.ambient) <= index:
            return None
        raw = self.ambient[index]
        if not isinstance(raw, (int, float)) or raw == _NOT_AVAILABLE:
            return None
        return raw

    @property
    def room_temperature(self) -> Optional[float]:
        """Room temperature in °C (par_amb[0] / 100), or None when not available.

        The device refreshes par_amb while it extracts room air and holds it
        while it supplies outdoor air. Unlike v_tmpr, it does not swing with
        the airflow in the alternating modes. The value is the last extraction
        reading, not a live one.
        """
        raw = self._ambient_raw(_AMB_TEMPERATURE)
        # 0 with no humidity next to it is an array the device did not fill, not 0 °C.
        if raw is None or (raw == 0 and not self._ambient_raw(_AMB_HUMIDITY)):
            return None
        return round(raw / 100, 1)

    @property
    def room_humidity(self) -> Optional[float]:
        """Room relative humidity in % (par_amb[1] / 100), or None when not available.

        The value is the last extraction reading, not a live one.
        """
        raw = self._ambient_raw(_AMB_HUMIDITY)
        # 0 % is never a real reading: the device did not fill the field.
        if not raw:
            return None
        return round(raw / 100, 1)

    @property
    def room_co2(self) -> Optional[int]:
        """Room CO2 in ppm (par_amb[3] / 100), or None without a valid reading.

        Valid only when the raw value is in 30000..300000, like the official app.
        """
        raw = self._ambient_raw(_AMB_CO2)
        if raw is None or not _CO2_RAW_MIN <= raw <= _CO2_RAW_MAX:
            return None
        return round(raw / 100)
