# Preset modes that support the fan speed control
from open_pico_local_api.enums.device_mode_enum import DeviceModeEnum

MODULAR_FAN_SPEED_PRESET_MODES = [
    DeviceModeEnum.HEAT_RECOVERY,
    DeviceModeEnum.EXTRACTION,
    DeviceModeEnum.IMMISSION,
    DeviceModeEnum.COMFORT_SUMMER,
    DeviceModeEnum.COMFORT_WINTER,
]

# Preset modes that support the selection of a desired level of humidity
HUMIDITY_SELECTOR_PRESET_MODES = [
    DeviceModeEnum.HUMIDITY_RECOVERY,
    DeviceModeEnum.HUMIDITY_EXTRACTION,
    DeviceModeEnum.HUMIDITY_CO2_RECOVERY,
    DeviceModeEnum.HUMIDITY_CO2_EXTRACTION,
]

# config_mod of a device joined to the home router (1 = offline master, 3 = slave)
CONFIG_MODE_ONLINE = 2

# ap_m of pico_ap and pico_info (docs/app/local-flows/03-provisioning.md, 5.2)
AP_MODE_AP_STA = 2
AP_MODE_STA_ONLY = 4
AP_MODES_WITH_SOFT_AP = (1, AP_MODE_AP_STA, 3, 6)
