# `stato_sync` field coverage

Report for [hass-open-tecnosystemi#43](https://github.com/VoidElle/hass-open-tecnosystemi/issues/43) (expose WiFi signal strength, `w_rssi`).
It answers two questions:

1. Does the local UDP `stato_sync` reply carry `w_rssi`?
2. Which fields of that reply does the Home Assistant integration not expose?

## Method

- Capture: `examples/local/capture_air_arrays.py --interval 5 --out rssi.jsonl`, run on 2026-12-09.
  The script writes `status.to_dict()`, which is the full decoded UDP reply (`PicoDeviceModel.raw_data`), minus `pin`.
- Sample: 42 polls (22:19:50 to 22:30:47, 657 s), one device, firmware `1.0.12` (`fw_note` `RC00 EI AS`), `modello` 7, `vr` 2, mode `mod` 1, running.
- Integration checked: `custom_components/` of hass-open-tecnosystemi (Pico platforms: `sensor`, `binary_sensor`, `fan`, `switch`, `select`, `button`).

## Result 1: `w_rssi` is not in the local reply

None of the 42 packets contains `w_rssi`, nor any other RSSI or WiFi field.
`ip` is `192.168.4.1`, the device's own access-point address, not its LAN address.

`w_rssi` is known only from the cloud `frm:"db"` record (`docs/app/http-flows/04-pico-cloud-runtime.md`).
Consequences for #43:

- A model field such as `device_info.wifi_rssi` stays `None` on a local-only device.
- The integration sensor has a value only where cloud data is available.
  The other option is to read `w_rssi` from the cloud for every device.

In cloud mode the value already reaches the library: `PicoCloudClient.get_status` merges the flat `db` fields into the decoded `lastpk`, so `w_rssi` ends up in `raw_data` (`to_dict()`).
Exposing it would only need a model field and, in the integration, a sensor created for entries with `connection: cloud`.
Whether the backend keeps the value current was not checked.

### Decision

2026-12-09: #43 closed as not planned. The value is cloud-only, so the sensor would stay empty on local entries; low priority.
Reopen if a firmware version sends `w_rssi` in the local reply.

## Result 2: fields the integration does not expose

### Not parsed by the library

`PicoDeviceModel.from_dict` ignores these keys. They are reachable only through `to_dict()`.

| Key | Sample value | Notes |
|---|---|---|
| `EXT_tmpr` | 14.98 to 18.19 (25 polls) | Scalar float. Outdoor-air temperature, present only in the supply phase (`docs/app/local-flows/02-pico-runtime.md`). |
| `AMB_tmpr` | 14.83 to 17.76 (17 polls) | Scalar float. Room temperature, present only in the extraction phase. Never in the same packet as `EXT_tmpr`. `EXT_tmpr` and `AMB_tmpr` are not parsed on purpose: the integration reads `par_ext` / `par_amb`, which follow these values and hold them across phases. |
| `AMB_tmprCiclo` | 18.31 | Probably the room temperature of the current cycle. Unverified. |

### Parsed by the library, not exposed as an entity

| Key | Model attribute | Sample value | Notes |
|---|---|---|---|
| `par_rt` | `parameters.realtime` | `[1765, 6625, 0, 0, 0]` (varies) | Realtime temperature ×100, humidity ×100, CO2 |
| `par_mm` | `parameters.minmax` | `[1784, 6796, 0, 0, 0]` (varies) | |
| `spd_row` | `operating.speed_row` | 19 to 84 (varies) | Motor drive value, not a percentage: see [02-pico-runtime.md](app/local-flows/02-pico-runtime.md#34-fan-speed-fields-observed-on-live-devices). The coordinator only logs it. |
| `speed` | `operating.speed` | 3 | Level code derived from `spd_rich` (1 / 2 / 3 = request 0 / 50 / 100, 4 = night, 0 = other). The fan entity uses `spd_rich`. |
| `Delta_tmprCiclo` | `operating.delta_temp_cycle` | 2 | |
| `Delta_umdCiclo` | `operating.delta_humidity_cycle` | 5 | |
| `s_co2` | `sensors.co2_setpoint` | 1000 | |
| `umd_raw` | `sensors.humidity_raw` | 50 | |
| `led_color` | `operating.led_color` | 1 | The LED switch handles on/off only. |
| `led_on_off_breve` | `operating.led_on_off_short` | 2 | |
| `step_mod` | `operating.step_mode` | 15 | |
| `config_mod` | `device_info.config_mode` | 2 | |
| `BaseTop` | `device_info.base_top` | 2 | |
| `Grd_DM` | `device_info.grid_datamatrix` | `NoDataMatrix!!` | |
| `has_slave`, `id_slave`, `bmp_slave` | `device_info.*` | 0 | |
| `up_time` | `system.uptime` | 3318984505 to 3319641031 | Milliseconds: +656526 in 657 s (999.3/s), about 38.4 days. `SystemInfoModel.uptime_hours` / `uptime_days` assume seconds and are off by 1000. A 32-bit counter would wrap after about 49.7 days (not observed). Fixed in [#7](https://github.com/VoidElle/open-pico-local-api/issues/7). Planned as a diagnostic sensor, [hass-open-tecnosystemi#45](https://github.com/VoidElle/hass-open-tecnosystemi/issues/45). |
| `memfree` | `system.memory_free` | 96272 to 97384 (varies) | Planned as a diagnostic sensor, #45. |
| `cntr` | `system.counter` | 43 | |
| `date`, `time`, `week` | `system.*` | `NO RTC`, -1 | No RTC on this device; not useful here |
| `ip` | `device_info.ip` | `192.168.4.1` | AP address, see result 1 |

### Used only indirectly

| Key | Where |
|---|---|
| `v_tmpr`, `v_umd` | Fallback of the temperature and humidity sensors when `par_amb` has no value |
| `fan_dir`, `verso` | Airflow phase sensor (`operating.is_extracting`) |
| `man` | Filter maintenance binary sensor and button |
| `err` | Device error binary sensor |
| `m_crono`, `tw_active` | Chronothermostat and time slot binary sensors |

### Exposed, but always 0 in the sample

`v_AirQ`, `v_Tvoc`, `v_ECo2`. This device probably has no VOC sensor.

## Limits

- 42 polls in 11 minutes, one device, one mode (`mod` 1). Fields that stayed constant (`Delta_*`, `step_mod`, `s_co2`, `AMB_tmprCiclo`, `cntr`) may change in other modes, over longer runs or on other models.
- The meaning of `AMB_tmprCiclo` is inferred from the values, not from the app or firmware.
- Another firmware version might add `w_rssi` to the local reply. Repeat the capture on other firmware before closing the question.
