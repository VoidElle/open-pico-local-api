"""PicoClient commands: the device's res decides whether a command was applied."""
import unittest
from unittest.mock import AsyncMock, MagicMock

from open_pico_local_api import (
    CommandResponseModel, DeviceModeEnum, PicoClient, PicoDeviceError, PicoPinError,
    PicoTimeoutError, TargetHumidityEnum,
)

# Every public command, called so that it sends exactly one upd_pico.
COMMANDS = {
    "turn_on": lambda c: c.turn_on(),
    "turn_off": lambda c: c.turn_off(),
    "change_operating_mode": lambda c: c.change_operating_mode(DeviceModeEnum.HEAT_RECOVERY),
    "change_fan_speed": lambda c: c.change_fan_speed(50, force=True),
    "set_night_mode": lambda c: c.set_night_mode(True, force=True),
    "set_led_status": lambda c: c.set_led_status(False),
    "set_target_humidity": lambda c: c.set_target_humidity(TargetHumidityEnum.FIFTY_PERCENT, force=True),
    "reset_maintenance": lambda c: c.reset_maintenance(),
}


def connected_client(reply):
    client = PicoClient(ip="192.0.2.10", pin="1234", retry_delay=0)
    client._connected = True
    client._execute_command_with_retry = AsyncMock(return_value=reply)
    # reset_maintenance reads the status first
    status = MagicMock()
    status.device_info.maintenance = [1, 0, 0, 0, 0]
    client.get_status = AsyncMock(return_value=status)
    return client


def reply(res):
    return {"idp": 7, "frm": "mst", "cmd": "upd_pico", "res": res}


class TestCommandResult(unittest.IsolatedAsyncioTestCase):

    async def test_accepted_command_returns_the_response(self):
        for name, call in COMMANDS.items():
            with self.subTest(command=name):
                result = await call(connected_client(reply(1)))
                self.assertIsInstance(result, CommandResponseModel)
                self.assertEqual((result.idp, result.command), (7, "upd_pico"))

    async def test_wrong_pin_raises_pin_error(self):
        for name, call in COMMANDS.items():
            with self.subTest(command=name), self.assertRaises(PicoPinError):
                await call(connected_client(reply(2)))

    async def test_no_pin_raises_pin_error(self):
        for name, call in COMMANDS.items():
            with self.subTest(command=name), self.assertRaises(PicoPinError):
                await call(connected_client(reply(7)))

    async def test_other_refusals_raise_device_error(self):
        # an unknown res, or a reply without res, is refused but is not a PIN problem
        for device_reply in (reply(5), {"idp": 7, "frm": "mst", "cmd": "upd_pico"}):
            for name, call in COMMANDS.items():
                with self.subTest(command=name, reply=device_reply):
                    with self.assertRaises(PicoDeviceError) as ctx:
                        await call(connected_client(device_reply))
                    self.assertNotIsInstance(ctx.exception, (PicoPinError, PicoTimeoutError))

    async def test_no_reply_raises_timeout(self):
        for name, call in COMMANDS.items():
            with self.subTest(command=name), self.assertRaises(PicoTimeoutError):
                await call(connected_client(None))

    async def test_command_is_sent_once(self):
        client = connected_client(reply(2))
        with self.assertRaises(PicoPinError):
            await client.set_led_status(True)
        client._execute_command_with_retry.assert_awaited_once()

    def test_pin_error_is_a_device_error(self):
        self.assertTrue(issubclass(PicoPinError, PicoDeviceError))


class TestFanSpeedRange(unittest.IsolatedAsyncioTestCase):
    """The request is 0..100: anything else is rejected before a packet is sent."""

    async def test_out_of_range_speed_is_rejected_and_not_sent(self):
        for percentage in (-1, 101, 255):
            for force in (False, True):
                with self.subTest(percentage=percentage, force=force):
                    client = connected_client(reply(1))
                    with self.assertRaises(ValueError):
                        await client.change_fan_speed(percentage, force=force)
                    client.get_status.assert_not_awaited()
                    client._execute_command_with_retry.assert_not_awaited()

    async def test_range_limits_are_sent(self):
        for percentage in (0, 100):
            with self.subTest(percentage=percentage):
                client = connected_client(reply(1))
                await client.change_fan_speed(percentage, force=True)
                sent = client._execute_command_with_retry.await_args.args[0]
                self.assertEqual((sent["spd_row"], sent["speed"]), (percentage, 0))


class TestStatusReadIsNotChecked(unittest.IsolatedAsyncioTestCase):
    """stato_sync and pico_info are answered whatever the PIN: their res is not checked."""

    async def test_get_status_ignores_res(self):
        client = PicoClient(ip="192.0.2.10", pin="1234", retry_delay=0)
        client._connected = True
        client._execute_command_with_retry = AsyncMock(
            return_value={"idp": 3, "cmd": "stato_sync", "on_off": 1, "s_umd": 2, "res": 2})
        await client.get_status()  # does not raise

    async def test_get_serial_ignores_res(self):
        client = PicoClient(ip="192.0.2.10", pin="1234", retry_delay=0)
        client._connected = True
        client._execute_command_with_retry = AsyncMock(return_value={"cmd": "pico_info", "ser": "abc123", "res": 7})
        self.assertEqual(await client.get_serial(), "ABC123")


if __name__ == "__main__":
    unittest.main()
