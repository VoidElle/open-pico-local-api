"""PicoClient.get_serial: pico_info request shape and reply handling."""
import unittest
from unittest.mock import AsyncMock

from open_pico_local_api import PicoClient, PicoConnectionError, PicoDeviceError, PicoTimeoutError

# Real pico_info reply shape (fw 1.0.12), serial redacted.
PICO_INFO = {"cmd": "pico_info", "ser": "abc123", "wifi_sta": 4, "mqtt_sta": 10, "pico_st": 110,
             "ap_m": 2, "config_mod": 2, "id_slave": 0, "fw_ver": "1.0.12", "res": 1}


def connected_client(reply):
    client = PicoClient(ip="192.168.1.10", pin="1234")
    client._connected = True
    client._execute_command_with_retry = AsyncMock(return_value=reply)
    return client


class TestGetSerial(unittest.IsolatedAsyncioTestCase):
    async def test_returns_upper_serial_and_sends_pico_info_without_pin(self):
        client = connected_client(PICO_INFO)
        self.assertEqual(await client.get_serial(), "ABC123")
        client._execute_command_with_retry.assert_awaited_once_with({"cmd": "pico_info", "frm": "app"}, True)

    async def test_no_reply_raises_timeout(self):
        with self.assertRaises(PicoTimeoutError):
            await connected_client(None).get_serial()

    async def test_reply_without_serial_raises(self):
        with self.assertRaises(PicoDeviceError):
            await connected_client({"cmd": "pico_info", "res": 0}).get_serial()

    async def test_not_connected_raises(self):
        with self.assertRaises(PicoConnectionError):
            await PicoClient(ip="192.168.1.10", pin="1234").get_serial()
