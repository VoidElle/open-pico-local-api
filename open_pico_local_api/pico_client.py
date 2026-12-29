"""
Modified PicoClient that uses shared transport for multiple devices
"""

import logging
import asyncio
import json
import random
from typing import Optional, Dict, Any, Union, List

from open_pico_local_api.enums.device_mode_enum import DeviceModeEnum
from open_pico_local_api.enums.target_humidity_enum import TargetHumidityEnum
from open_pico_local_api.exceptions.not_supported_error import NotSupportedError
from open_pico_local_api.exceptions.pico_device_error import PicoDeviceError
from open_pico_local_api.exceptions.pico_pin_error import PicoPinError
from open_pico_local_api.exceptions.pico_connection_error import PicoConnectionError
from open_pico_local_api.exceptions.pico_timeout_error import PicoTimeoutError
from open_pico_local_api.models.command_response_model import CommandResponseModel
from open_pico_local_api.models.pico_device_model import PicoDeviceModel
from open_pico_local_api.shared_transport_manager import SharedTransportManager
from open_pico_local_api.utils.constants import (
    AP_MODE_AP_STA, AP_MODE_STA_ONLY, AP_MODES_WITH_SOFT_AP, CONFIG_MODE_ONLINE,
    HUMIDITY_SELECTOR_PRESET_MODES, MODULAR_FAN_SPEED_PRESET_MODES,
)

_LOGGER = logging.getLogger(__name__)
__version__ = "2.14.0"

class PicoClient:
    """
    Pico device client using shared UDP transport.

    Multiple instances can coexist without port conflicts by sharing
    a single UDP socket and routing responses via IDP ranges.
    """

    def __init__(
            self,
            ip: str,
            pin: str,
            device_id: Optional[str] = None,
            device_port: int = 40070,
            local_port: int = 40069,
            timeout: float = 5,
            retry_attempts: int = 3,
            retry_delay: float = 2.0,
            verbose: bool = False,
            poll_jitter: float = 0.0,
    ):
        self.ip = ip
        self.pin = pin
        self.device_port = device_port
        self.local_port = local_port
        self.timeout = timeout
        self.retry_attempts = retry_attempts
        self.retry_delay = retry_delay
        self.verbose = verbose
        self.poll_jitter = poll_jitter

        # Generate device_id if not provided
        self.device_id = device_id or f"{ip}:{device_port}"

        # Shared transport
        self._transport_manager = None

        # IDP management
        self._idp_counter = 1
        self._idp_range_start = 1
        self._idp_range_size = 10000

        self._response_queue = asyncio.Queue()
        self._lock = asyncio.Lock()
        self._command_lock = asyncio.Lock()  # Serializes _execute_command_with_retry calls
        self._connected = False
        self._event_callbacks = {}

    async def __aenter__(self):
        """Async context manager entry"""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.disconnect()
        return False

    @property
    def connected(self) -> bool:
        """Check if device is connected"""
        return self._connected

    async def reset_idp(self) -> None:
        """
        Manually reset IDP counter to start of range.

        Useful when device communication is stuck due to IDP mismatch.
        This can happen if the device was restarted or lost power.
        """
        await self._reset_idp_counter()
        if self.verbose:
            _LOGGER.debug(f"✓ [{self.device_id}] IDP counter manually reset")

    async def connect(self) -> None:
        """Connect to the Pico device via the shared UDP transport."""
        if self._connected:
            return

        try:
            self._transport_manager = await SharedTransportManager.get_instance()

            if not self._transport_manager.is_initialized:
                await self._transport_manager.initialize(
                    local_port=self.local_port,
                    verbose=self.verbose
                )

            self._idp_range_start, self._idp_range_size = await self._transport_manager.register_device(
                device_id=self.device_id,
                ip=self.ip,
                port=self.device_port,
                response_queue=self._response_queue,
                event_callbacks=self._event_callbacks
            )

            self._idp_counter = self._idp_range_start

            if self.verbose:
                _LOGGER.debug(f"✓ Connected '{self.device_id}' to {self.ip}:{self.device_port} (shared transport)")
                _LOGGER.debug(f"  IDP range: {self._idp_range_start} - {self._idp_range_start + self._idp_range_size - 1}")

            self._connected = True

        except Exception as e:
            raise PicoConnectionError(f"Failed to connect: {e}")

        # Spread concurrent polls across multiple devices to avoid thundering herd.
        # Set poll_jitter > 0 when managing many devices in parallel (e.g. Home Assistant).
        # Kept outside the try/except so CancelledError is not swallowed.
        if self.poll_jitter > 0:
            await asyncio.sleep(random.uniform(0, self.poll_jitter))

    async def disconnect(self) -> None:
        """Disconnect from the Pico"""
        if not self._connected:
            return

        if self._transport_manager:
            await self._transport_manager.unregister_device(self.device_id)

        self._connected = False

        if self.verbose:
            _LOGGER.debug(f"✓ Disconnected '{self.device_id}'")

    # ----------------------------
    # PUBLIC API METHODS
    # ----------------------------

    async def get_status(self, retry: bool = True) -> PicoDeviceModel:
        """Get device status"""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        cmd = {
            "cmd": "stato_sync",
            "frm": "app",
            "pin": self.pin
        }

        response = await self._execute_command_with_retry(cmd, retry)
        if not response:
            raise PicoTimeoutError("Failed to get device status")

        try:
            return PicoDeviceModel.from_dict(response)
        except Exception as e:
            raise PicoDeviceError(f"Failed to parse device status: {e}")

    async def get_serial(self, retry: bool = True) -> str:
        """Get the device serial number (`ser` of `pico_info`; `stato_sync` does not carry it)."""
        response = await self._get_pico_info(retry)
        serial = response.get("ser")
        if not serial:
            raise PicoDeviceError(f"pico_info reply has no serial: {response}")
        return str(serial).upper()

    async def get_soft_ap(self, retry: bool = True) -> bool:
        """
        Tell whether the device's own Wi-Fi access point (SoftAP) is on.

        Reads `ap_m` of `pico_info` (`stato_sync` does not carry it). Raises
        PicoDeviceError when `ap_m` is missing or is not a known Wi-Fi mode.
        """
        ap_m = (await self._get_pico_info(retry)).get("ap_m")
        if ap_m == AP_MODE_STA_ONLY:
            return False
        if ap_m in AP_MODES_WITH_SOFT_AP:
            return True
        raise PicoDeviceError(f"Unknown SoftAP state: ap_m={ap_m}")

    async def check_pin(self, retry: bool = True) -> bool:
        """
        Check whether the device accepts this client's PIN.

        get_status() cannot tell: the device answers stato_sync whatever the PIN.
        check_pin is the command the official app uses, and it changes nothing
        on the device.

        Returns True for res 1 (right PIN) and False for res 2 (wrong PIN) or
        res 7 (no PIN). Raises PicoTimeoutError when the device does not reply
        and PicoDeviceError for a reply without res or with any other value,
        so a network or protocol problem is not reported as a wrong PIN.
        """
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        cmd = {
            "cmd": "check_pin",
            "frm": "app",
            "pin": self.pin
        }

        response = await self._execute_command_with_retry(cmd, retry)
        if response is None:
            raise PicoTimeoutError("PIN check timed out")
        res = response.get("res")
        if res == 1:
            return True
        if res in (2, 7):
            return False
        raise PicoDeviceError(f"Unexpected reply to check_pin: res={res}")

    async def turn_on(self, retry: bool = True) -> CommandResponseModel:
        """Turn the device on"""
        return await self._set_on_off(True, retry)

    async def turn_off(self, retry: bool = True) -> CommandResponseModel:
        """Turn the device off"""
        return await self._set_on_off(False, retry)

    async def change_operating_mode(self, mode: Union[DeviceModeEnum, int], retry: bool = True) -> CommandResponseModel:
        """Change the device operating mode"""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        mode_value = int(mode)

        cmd = {
            "mod": mode_value,
            "on_off": 1,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)

    async def change_fan_speed(self, percentage: int, retry: bool = True, force=False) -> CommandResponseModel:
        """Change the fan speed.

        percentage is the requested speed, 0..100: 0 is the minimum speed, not off.
        """
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        # the device refuses a request above 100 with res 7, the code it also uses for a missing PIN
        if not 0 <= percentage <= 100:
            raise ValueError(f"Fan speed must be between 0 and 100, got {percentage}")

        if not force:
            current_status = await self.get_status(retry=retry)
            if current_status.operating.mode not in MODULAR_FAN_SPEED_PRESET_MODES and percentage != 100:
                raise NotSupportedError(
                    f"Current mode {current_status.operating.mode} does not support fan speed control! {percentage}")

        cmd = {
            "spd_row": percentage,
            "speed": 0,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)

    async def set_night_mode(self, enable: bool, retry: bool = True, force=False) -> CommandResponseModel:
        """Set night mode"""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        if not force:
            current_status = await self.get_status(retry=retry)
            if current_status.operating.mode not in MODULAR_FAN_SPEED_PRESET_MODES:
                raise NotSupportedError(f"Current mode {current_status.operating.mode} does not support night mode!")

        cmd = {
            "night_mod": 1 if enable else 2,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)

    async def set_led_status(self, enable: bool, retry: bool = True) -> CommandResponseModel:
        """Set LED status"""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        cmd = {
            "led_on_off_breve": 1 if enable else 2,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)

    async def set_target_humidity(self, target_humidity: TargetHumidityEnum, retry: bool = True,
                                  force=False) -> CommandResponseModel:
        """Set target humidity"""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        if not force:
            current_status = await self.get_status(retry=retry)
            if current_status.operating.mode not in HUMIDITY_SELECTOR_PRESET_MODES:
                raise NotSupportedError(
                    f"Current mode {current_status.operating.mode} does not support target humidity selection!")

        cmd = {
            "s_umd": target_humidity,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)

    async def reset_maintenance(self, retry: bool = True) -> CommandResponseModel:
        """
        Reset maintenance mode on the device.

        Clears the filter maintenance flag (index 0) by sending a reset command
        for that specific unit.
        """
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        # Get current status to get existing maintenance array
        current_status = await self.get_status(retry=retry)
        man_status = current_status.device_info.maintenance

        # If maintenance status is not available, we cannot proceed with reset
        if not man_status or len(man_status) == 0:
            raise PicoDeviceError("Maintenance status not available in device info")

        # Build man_reset: set to 1 for units that need reset
        # We only want to reset index 0 (filter maintenance)
        man_reset = [0] * len(man_status)
        if man_status[0] == 1:
            man_reset[0] = 1

        if self.verbose:
            _LOGGER.debug(f"→ [{self.device_id}] Resetting filter maintenance")
            _LOGGER.debug(f"  Current man: {man_status}")
            _LOGGER.debug(f"  Sending man_reset: {man_reset}")

        cmd = {
            "man_reset": man_reset,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)

    async def set_soft_ap(self, enable: bool, retry: bool = True, force=False) -> CommandResponseModel:
        """
        Turn the device's own Wi-Fi access point (SoftAP) on or off.

        Off keeps the device joined to the home network. The setting is not
        persistent: the SoftAP comes back when the device reboots, so send the
        command again after a reboot.

        The device restarts its Wi-Fi to apply the change, so its reply can get
        lost: PicoTimeoutError does not prove that the command was not applied.
        Use get_soft_ap() to check.

        Turning it off raises NotSupportedError on a device that is not set up
        on a home network (config_mod other than 2), because its SoftAP can be
        the only way to reach it. force skips this check.
        """
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        if not enable and not force:
            config_mode = (await self.get_status(retry=retry)).device_info.config_mode
            if config_mode != CONFIG_MODE_ONLINE:
                raise NotSupportedError(
                    f"SoftAP not turned off: the device is not set up on a home network (config_mod={config_mode})")

        # Never send any other ap_m from here: 7 is a factory reset.
        cmd = {
            "ap_m": AP_MODE_AP_STA if enable else AP_MODE_STA_ONLY,
            "cmd": "pico_ap",
            "frm": "app",
            "pin": "-1"  # same as the app: the device does not check the PIN of pico_ap
        }

        result = await self._execute_command_with_retry(cmd, retry)
        if result is None:
            raise PicoTimeoutError("Command timed out")
        # Not _command_result: with no PIN check, res 2 or 7 is not a PIN problem here.
        if result.get("res") != 1:
            raise PicoDeviceError(f"Command refused by the device: res={result.get('res')}")
        return CommandResponseModel.from_dict(result)

    # ----------------------------
    # DIAGNOSTICS
    # ----------------------------

    async def bruteforce_idp(
            self,
            start: Optional[int] = None,
            end: Optional[int] = None,
            per_idp_timeout: float = 0.3,
            stop_on_first: bool = True,
    ) -> Dict[str, Any]:
        """
        Diagnostic: sweep a range of IDP values to find which one the device responds to.

        The normal retry/sync logic only probes 5 consecutive IDP values before giving up.
        If a device's internal IDP counter has drifted far outside the client's expected
        range (e.g. after many lost packets or an out-of-band restart), that logic cannot
        recover it and every command silently times out. This method brute-forces the IDP
        by sending a lightweight ``stato_sync`` command with each candidate IDP and waiting
        a short time for a matching response.

        On the first hit the client's IDP counter is realigned to the next value, so normal
        commands work again afterwards.

        Args:
            start: First IDP to probe (inclusive). Defaults to the device's range start.
            end: Last IDP to probe (inclusive). Defaults to the end of the device's
                allocated range.
            per_idp_timeout: Seconds to wait for a response per IDP. Keep this small - a
                full sweep of a 10000-wide range at 0.3s each would take ~50 minutes, so
                narrow the range for large sweeps.
            stop_on_first: Stop at the first responsive IDP (default). Set to False to probe
                the entire range and collect every hit.

        Returns:
            A dict with:
              - ``found``: the first responsive IDP (or ``None`` if none responded)
              - ``responsive_idps``: list of every IDP that responded
              - ``probed``: number of IDPs actually probed
        """
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        if start is None:
            start = self._idp_range_start
        if end is None:
            end = self._idp_range_start + self._idp_range_size - 1

        if start > end:
            raise ValueError(f"start ({start}) must be <= end ({end})")

        cmd = {
            "cmd": "stato_sync",
            "frm": "app",
            "pin": self.pin,
        }

        responsive: List[int] = []
        probed = 0

        async with self._command_lock:
            if self.verbose:
                _LOGGER.debug(f"🔎 [{self.device_id}] Bruteforcing IDP range {start}-{end} "
                              f"({per_idp_timeout}s per IDP)")

            for idp in range(start, end + 1):
                # Drain stale responses from previous probes so they can't be
                # mistaken for a hit on the current IDP.
                while not self._response_queue.empty():
                    try:
                        self._response_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break

                probe = {**cmd, "idp": idp}
                if not await self._send_udp_packet(probe):
                    continue

                probed += 1
                response = await self._wait_for_response(idp, per_idp_timeout)

                if response:
                    responsive.append(idp)
                    if self.verbose:
                        _LOGGER.debug(f"✓ [{self.device_id}] Device responded to IDP {idp}")

                    # Realign the counter so subsequent normal commands resume from here.
                    async with self._lock:
                        self._idp_counter = idp + 1
                        if self._idp_counter >= (self._idp_range_start + self._idp_range_size):
                            self._idp_counter = self._idp_range_start

                    if stop_on_first:
                        break

        if self.verbose:
            if responsive:
                _LOGGER.debug(f"🔎 [{self.device_id}] Bruteforce done: responsive IDP(s) "
                              f"{responsive} after probing {probed}")
            else:
                _LOGGER.debug(f"🔎 [{self.device_id}] Bruteforce done: no response after "
                              f"probing {probed} IDP(s)")

        return {
            "found": responsive[0] if responsive else None,
            "responsive_idps": responsive,
            "probed": probed,
        }

    # ----------------------------
    # INTERNAL METHODS
    # ----------------------------

    async def _get_next_idp(self) -> int:
        """Get next IDP within allocated range"""
        async with self._lock:
            idp = self._idp_counter
            self._idp_counter += 1

            # Wrap around within allocated range
            if self._idp_counter >= (self._idp_range_start + self._idp_range_size):
                self._idp_counter = self._idp_range_start

            return idp

    async def _reset_idp_counter(self) -> None:
        """Reset IDP counter to start of allocated range"""
        async with self._lock:
            old_counter = self._idp_counter
            self._idp_counter = self._idp_range_start
            if self.verbose:
                _LOGGER.debug(f"  ✓ [{self.device_id}] IDP counter reset: {old_counter} → {self._idp_counter}")

    async def _send_udp_packet(self, cmd: Dict[str, Any]) -> bool:
        """Send a raw UDP packet to the device"""
        try:
            data = json.dumps(cmd).encode('utf-8')
            await self._transport_manager.send_to_device(self.device_id, data)

            if self.verbose:
                cmd_name = cmd.get('cmd', 'ACK' if cmd.get('res') == 99 else 'unknown')
                _LOGGER.debug(f"→ [{self.device_id}] SENT: {cmd_name} (idp:{cmd['idp']})")
                _LOGGER.debug(f"  → [{self.device_id}] Raw command: {data.decode('utf-8')}")

            return True

        except Exception as e:
            if self.verbose:
                _LOGGER.debug(f"✗ [{self.device_id}] Send error: {e}")
            raise

    async def _execute_command_with_retry(
            self,
            cmd_dict: Dict[str, Any],
            retry: bool = True
    ) -> Optional[Dict[str, Any]]:
        """Execute a command with IDP sync retry logic.

        Serialized via _command_lock to prevent concurrent callers (e.g. the
        coordinator poll and a user-triggered command) from consuming each
        other's responses off the shared _response_queue.
        """
        async with self._command_lock:
            max_attempts = self.retry_attempts if retry else 1
            max_idp_sync = 5

            # Drain any stale responses left over from previous timed-out
            # commands so they don't interfere with the new exchange.
            while not self._response_queue.empty():
                try:
                    self._response_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

            for attempt in range(1, max_attempts + 1):
                if attempt > 1:
                    if self.verbose:
                        _LOGGER.debug(f"↻ [{self.device_id}] Retry {attempt}/{max_attempts}")
                    await asyncio.sleep(self.retry_delay)

                for idp_sync_attempt in range(max_idp_sync):
                    if idp_sync_attempt > 0 and self.verbose:
                        _LOGGER.debug(f"  ↻ [{self.device_id}] IDP sync attempt {idp_sync_attempt}/{max_idp_sync}")

                    idp = await self._get_next_idp()
                    cmd = {**cmd_dict, "idp": idp}

                    if not await self._send_udp_packet(cmd):
                        continue

                    response = await self._wait_for_response(idp, self.timeout)

                    if response:
                        if idp_sync_attempt > 0 and self.verbose:
                            _LOGGER.debug(f"  ✓ [{self.device_id}] IDP synchronized after {idp_sync_attempt} increments")
                        return response

                    # If no response after timeout, IDP is likely out of sync
                    if self.verbose:
                        _LOGGER.debug(f"  ⚠ [{self.device_id}] No response for IDP {idp} - likely out of sync")

                # After all IDP sync attempts failed, reset IDP counter
                if attempt < max_attempts:
                    if self.verbose:
                        _LOGGER.debug(f"  ⟲ [{self.device_id}] Resetting IDP counter to range start")
                    await self._reset_idp_counter()

            return None

    async def _wait_for_response(self, idp: int, timeout: float) -> Optional[Dict[str, Any]]:
        """Wait for responses matching the given idp"""
        loop = asyncio.get_running_loop()
        got_ack = False
        end_time = loop.time() + timeout
        ack_timeout = 2.0
        ack_received_time: Optional[float] = None

        while loop.time() < end_time:
            remaining = end_time - loop.time()
            if remaining <= 0:
                break

            if got_ack and ack_received_time is not None:
                if loop.time() - ack_received_time > ack_timeout:
                    if self.verbose:
                        _LOGGER.debug(f"  ⚠ [{self.device_id}] ACK received but no status - IDP may be out of sync")
                    return None

            try:
                response, addr = await asyncio.wait_for(
                    self._response_queue.get(),
                    timeout=min(remaining, 0.5)
                )

                if response.get("idp") != idp:
                    continue

                if response.get("res") == 99 and response.get("frm") == "mst":
                    if self.verbose:
                        _LOGGER.debug(f"  ✓ [{self.device_id}] ACK received (idp:{idp})")
                    got_ack = True
                    ack_received_time = loop.time()

                elif response.get("res") != 99:
                    if self.verbose:
                        _LOGGER.debug(f"  ✓ [{self.device_id}] Response received (idp:{idp})")

                    ack = {"idp": idp, "frm": "app", "res": 99}
                    await self._send_udp_packet(ack)
                    return response

            except asyncio.TimeoutError:
                continue

        return None

    async def _get_pico_info(self, retry: bool) -> Dict[str, Any]:
        """Send pico_info and return the raw reply."""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        # Same shape as the app (CheckLedPICOActivity): pico_info is sent without a PIN.
        response = await self._execute_command_with_retry({"cmd": "pico_info", "frm": "app"}, retry)
        if not response:
            raise PicoTimeoutError("Failed to get device info")
        return response

    def _command_result(self, result: Optional[Dict[str, Any]]) -> CommandResponseModel:
        """
        Turn the device's reply to a command into a CommandResponseModel.

        The device answers every command, but only applies it when the reply has
        res 1 (the official app requires the same). A wrong PIN gives res 2 and a
        missing PIN res 7: both raise PicoPinError. Any other reply raises
        PicoDeviceError, and no reply raises PicoTimeoutError.
        """
        if result is None:
            raise PicoTimeoutError("Command timed out")
        res = result.get("res")
        if res in (2, 7):
            raise PicoPinError("Command refused: wrong PIN" if res == 2 else "Command refused: no PIN")
        if res != 1:
            raise PicoDeviceError(f"Command refused by the device: res={res}")
        return CommandResponseModel.from_dict(result)

    async def _set_on_off(self, turn_on: bool, retry: bool = True) -> CommandResponseModel:
        """Turn the device on or off"""
        if not self._connected:
            raise PicoConnectionError("Not connected to device")

        cmd = {
            "on_off": 1 if turn_on else 2,
            "cmd": "upd_pico",
            "frm": "app",
            "pin": self.pin
        }

        result = await self._execute_command_with_retry(cmd, retry)
        return self._command_result(result)