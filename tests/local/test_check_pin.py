"""PicoClient.check_pin: command shape and reply handling."""
import unittest
from unittest.mock import AsyncMock

from open_pico_local_api.exceptions.pico_connection_error import PicoConnectionError
from open_pico_local_api.exceptions.pico_device_error import PicoDeviceError
from open_pico_local_api.exceptions.pico_timeout_error import PicoTimeoutError
from open_pico_local_api.pico_client import PicoClient


class TestCheckPin(unittest.IsolatedAsyncioTestCase):

    def _client(self, reply=None):
        client = PicoClient(ip="192.0.2.10", pin="1234", retry_delay=0)
        client._connected = True
        client._execute_command_with_retry = AsyncMock(return_value=reply)
        return client

    async def test_right_pin(self):
        client = self._client({"idp": 5, "frm": "mst", "cmd": "check_pin", "res": 1})
        self.assertIs(await client.check_pin(), True)

    async def test_wrong_pin(self):
        client = self._client({"idp": 5, "frm": "mst", "cmd": "check_pin", "res": 2})
        self.assertIs(await client.check_pin(), False)

    async def test_no_pin_is_false(self):
        # 7 is what the device answers when no PIN is sent
        client = self._client({"idp": 5, "frm": "mst", "cmd": "check_pin", "res": 7})
        self.assertIs(await client.check_pin(), False)

    async def test_unexpected_reply_raises(self):
        # a reply without res, or with an unknown res, is not a wrong PIN
        for reply in ({"idp": 5, "frm": "mst"}, {"idp": 5, "frm": "mst", "cmd": "check_pin", "res": 5}):
            with self.subTest(reply=reply):
                with self.assertRaises(PicoDeviceError) as ctx:
                    await self._client(reply).check_pin()
                self.assertNotIsInstance(ctx.exception, PicoTimeoutError)

    async def test_command_sent(self):
        client = self._client({"res": 1})
        await client.check_pin(retry=False)
        client._execute_command_with_retry.assert_awaited_once_with(
            {"cmd": "check_pin", "frm": "app", "pin": "1234"}, False)

    async def test_no_reply_raises_timeout(self):
        with self.assertRaises(PicoTimeoutError):
            await self._client(None).check_pin()

    async def test_not_connected(self):
        client = self._client({"res": 1})
        client._connected = False
        with self.assertRaises(PicoConnectionError):
            await client.check_pin()
        client._execute_command_with_retry.assert_not_awaited()

    async def test_refusal_reply_reaches_the_caller(self):
        """Through the real send/wait loop: the device ACKs, then replies res 2."""
        client = PicoClient(ip="192.0.2.10", pin="0000", timeout=1, retry_delay=0)
        client._connected = True
        sent = []

        async def fake_send(packet):
            sent.append(packet)
            if packet.get("cmd") == "check_pin":
                idp = packet["idp"]
                await client._response_queue.put(({"idp": idp, "frm": "mst", "res": 99}, None))
                await client._response_queue.put(({"idp": idp, "frm": "mst", "cmd": "check_pin", "res": 2}, None))
            return True

        client._send_udp_packet = fake_send
        self.assertIs(await client.check_pin(retry=False), False)
        self.assertEqual(sent[0]["cmd"], "check_pin")
        self.assertEqual(sent[0]["pin"], "0000")
        # the client ACKs the device's reply
        self.assertEqual(sent[-1], {"idp": sent[0]["idp"], "frm": "app", "res": 99})


if __name__ == "__main__":
    unittest.main()
