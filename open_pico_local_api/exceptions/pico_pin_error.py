from open_pico_local_api.exceptions.pico_device_error import PicoDeviceError


class PicoPinError(PicoDeviceError):
    """Raised when the device refuses a command because the PIN is wrong or missing"""
    pass
