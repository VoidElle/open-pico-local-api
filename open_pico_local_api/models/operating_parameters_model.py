from dataclasses import dataclass
from typing import Optional

from open_pico_local_api.enums.device_mode_enum import DeviceModeEnum
from open_pico_local_api.enums.on_off_state_enum import OnOffStateEnum

# fan_dir value of the extraction phase for each verso (installation direction):
# verso swaps the fan_dir numbering.
_EXTRACTION_FAN_DIR = {1: 2, 2: 1}


@dataclass
class OperatingParametersModel:
    """Device operating parameters"""
    mode: DeviceModeEnum  # mod
    step_mode: int  # step_mod
    on_off: OnOffStateEnum  # on_off
    speed: int  # speed: level code, 1/2/3 = request 0/50/100, 4 = night mode, 0 = any other request
    speed_requested: int  # spd_rich: user setpoint 0..100 (what the app slider shows), -10 in night mode
    speed_row: int  # spd_row: motor drive value, not a percentage; differs per airflow phase
    fan_direction: int  # fan_dir
    direction: int  # verso

    delta_temp_cycle: int  # Delta_tmprCiclo
    delta_humidity_cycle: int  # Delta_umdCiclo

    night_mode: int  # night_mod
    led_on_off: int  # led_on_off
    led_on_off_short: int  # led_on_off_breve
    led_color: int  # led_color

    chrono_mode: int  # m_crono
    timer_active: int  # tw_active

    @property
    def is_on(self) -> bool:
        """Check if device is currently on."""
        return self.on_off == OnOffStateEnum.ON

    @property
    def fan_running(self) -> bool:
        """Check if fan is currently running."""
        return self.speed > 0

    @property
    def is_night_mode_active(self) -> bool:
        """Check if night mode is active."""
        return self.night_mode == 1

    @property
    def is_led_state_on(self) -> bool:
        """Check if LED is on (app reads led_on_off_breve; 2 = off, 0 seen on a lit device)."""
        return self.led_on_off_short != 2

    @property
    def is_extracting(self) -> Optional[bool]:
        """True while the fan extracts room air, False while it supplies air.

        Derived from fan_dir and verso only, because verso swaps the fan_dir
        numbering: extraction is fan_dir 2 with verso 1, fan_dir 1 with verso 2.
        None when either value is unknown (e.g. fan_dir 0).
        Around an airflow reversal it can lag the packet by a few seconds.
        """
        extraction = _EXTRACTION_FAN_DIR.get(self.direction)
        if extraction is None or self.fan_direction not in (1, 2):
            return None
        return self.fan_direction == extraction
