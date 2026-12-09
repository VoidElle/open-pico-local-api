from dataclasses import dataclass
from typing import List, Optional

# par_amb and par_ext layout, raw values x100:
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
        return bool(self.active_errors)

    @property
    def active_errors(self) -> List[int]:
        """Get the active error codes of this Pico.

        err holds one list per unit: index 0 is this Pico, the others are cascaded
        units, which this library does not support (like man, only index 0 is read).
        Like the official app, a code of 0 means no error and is skipped.
        """
        own = self.errors[0] if self.errors else []
        return [code for code in own if code]

    @staticmethod
    def _raw(values: List[int], index: int) -> Optional[float]:
        """Return values[index], or None when missing or not available (-999)."""
        if not isinstance(values, (list, tuple)) or len(values) <= index:
            return None
        raw = values[index]
        if not isinstance(raw, (int, float)) or raw == _NOT_AVAILABLE:
            return None
        return raw

    @classmethod
    def _temperature(cls, values: List[int]) -> Optional[float]:
        raw = cls._raw(values, _AMB_TEMPERATURE)
        # 0 with no humidity next to it is an array the device did not fill, not 0 °C.
        if raw is None or (raw == 0 and not cls._raw(values, _AMB_HUMIDITY)):
            return None
        return round(raw / 100, 1)

    @classmethod
    def _humidity(cls, values: List[int]) -> Optional[float]:
        raw = cls._raw(values, _AMB_HUMIDITY)
        # 0 % is never a real reading: the device did not fill the field.
        if not raw:
            return None
        return round(raw / 100, 1)

    @classmethod
    def _co2(cls, values: List[int]) -> Optional[int]:
        raw = cls._raw(values, _AMB_CO2)
        if raw is None or not _CO2_RAW_MIN <= raw <= _CO2_RAW_MAX:
            return None
        return round(raw / 100)

    @property
    def room_temperature(self) -> Optional[float]:
        """Room temperature in °C (par_amb[0] / 100), or None when not available.

        The device refreshes par_amb while it extracts room air and holds it
        while it supplies outdoor air. Unlike v_tmpr, it does not swing with
        the airflow in the alternating modes. The value is the last extraction
        reading, not a live one.
        """
        return self._temperature(self.ambient)

    @property
    def room_humidity(self) -> Optional[float]:
        """Room relative humidity in % (par_amb[1] / 100), or None when not available.

        The value is the last extraction reading, not a live one.
        """
        return self._humidity(self.ambient)

    @property
    def room_co2(self) -> Optional[int]:
        """Room CO2 in ppm (par_amb[3] / 100), or None without a valid reading.

        Valid only when the raw value is in 30000..300000, like the official app.
        """
        return self._co2(self.ambient)

    @property
    def supply_temperature(self) -> Optional[float]:
        """Supply air temperature in °C (par_ext[0] / 100), or None when not available.

        par_ext is measured on incoming air after the heat exchanger: this is
        not the outdoor temperature. The device refreshes it while it supplies
        air and holds it while it extracts. Same rules as room_temperature.
        """
        return self._temperature(self.external)

    @property
    def supply_humidity(self) -> Optional[float]:
        """Supply air relative humidity in % (par_ext[1] / 100), or None when not available.

        Relative to the supply air temperature, so not the outdoor humidity.
        """
        return self._humidity(self.external)

    @property
    def supply_co2(self) -> Optional[int]:
        """Supply air CO2 in ppm (par_ext[3] / 100), or None without a valid reading.

        Close to outdoor CO2: the heat exchanger does not change it.
        Valid only when the raw value is in 30000..300000, like the official app.
        """
        return self._co2(self.external)
