"""PicoClient.set_soft_ap and get_soft_ap: request shape, offline-device guard and reply handling."""
import unittest
from unittest.mock import AsyncMock, MagicMock

from open_pico_local_api import (
    CommandResponseModel, NotSupportedError, PicoClient, PicoConnectionError, PicoDeviceError,
    PicoPinError, PicoTimeoutError,
)

OK = {"idp": 7, "frm": "mst", "cmd": "pico_ap", "res": 1}


def connected_client(reply, config_mode=2):
    client = PicoClient(ip="192.0.2.10", pin="1234", retry_delay=0)
    client._connected = True
    client._execute_command_with_retry = AsyncMock(return_value=reply)
    status = MagicMock()
    status.device_info.config_mode = config_mode
    client.get_status = AsyncMock(return_value=status)
    return client


class TestSetSoftAp(unittest.IsolatedAsyncioTestCase):

    async def test_command_sent(self):
        # 4 = station only, 2 = SoftAP + station
        for enable, ap_m in ((False, 4), (True, 2)):
            with self.subTest(enable=enable):
                client = connected_client(OK)
                result = await client.set_soft_ap(enable, retry=False)
                self.assertIsInstance(result, CommandResponseModel)
                client._execute_command_with_retry.assert_awaited_once_with(
                    {"ap_m": ap_m, "cmd": "pico_ap", "frm": "app", "pin": "-1"}, False)

    async def test_off_is_not_sent_to_a_device_without_home_network(self):
        for config_mode in (0, 1, 3):
            with self.subTest(config_mode=config_mode):
                client = connected_client(OK, config_mode)
                with self.assertRaises(NotSupportedError):
                    await client.set_soft_ap(False)
                client._execute_command_with_retry.assert_not_awaited()

    async def test_force_and_on_skip_the_check(self):
        for enable, force in ((False, True), (True, False)):
            with self.subTest(enable=enable, force=force):
                client = connected_client(OK, config_mode=1)
                await client.set_soft_ap(enable, force=force)
                client.get_status.assert_not_awaited()
                client._execute_command_with_retry.assert_awaited_once()

    async def test_refusal_is_a_device_error_but_not_a_pin_error(self):
        for res in (2, 5, 7, None):
            with self.subTest(res=res):
                with self.assertRaises(PicoDeviceError) as ctx:
                    await connected_client({**OK, "res": res}).set_soft_ap(False)
                self.assertNotIsInstance(ctx.exception, (PicoPinError, PicoTimeoutError))

    async def test_no_reply_raises_timeout(self):
        with self.assertRaises(PicoTimeoutError):
            await connected_client(None).set_soft_ap(False)

    async def test_not_connected(self):
        client = connected_client(OK)
        client._connected = False
        with self.assertRaises(PicoConnectionError):
            await client.set_soft_ap(False)
        client._execute_command_with_retry.assert_not_awaited()


class TestGetSoftAp(unittest.IsolatedAsyncioTestCase):

    async def test_off(self):
        # Real reply after set_soft_ap(False)
        client = connected_client({"cmd": "pico_info", "ap_m": 4, "pico_st": 130, "wifi_sta": 14, "config_mod": 2})
        self.assertIs(await client.get_soft_ap(), False)
        client._execute_command_with_retry.assert_awaited_once_with({"cmd": "pico_info", "frm": "app"}, True)

    async def test_on(self):
        for ap_m in (1, 2, 3, 6):
            with self.subTest(ap_m=ap_m):
                self.assertIs(await connected_client({"cmd": "pico_info", "ap_m": ap_m}).get_soft_ap(), True)

    async def test_unknown_state_raises(self):
        for reply in ({"cmd": "pico_info"}, {"cmd": "pico_info", "ap_m": 5}):
            with self.subTest(reply=reply), self.assertRaises(PicoDeviceError):
                await connected_client(reply).get_soft_ap()

    async def test_no_reply_raises_timeout(self):
        with self.assertRaises(PicoTimeoutError):
            await connected_client(None).get_soft_ap()

    async def test_not_connected(self):
        with self.assertRaises(PicoConnectionError):
            await PicoClient(ip="192.0.2.10", pin="1234").get_soft_ap()


if __name__ == "__main__":
    unittest.main()
