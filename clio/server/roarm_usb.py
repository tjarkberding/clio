"""Read-only USB discovery, based on the Waveshare RoArm branch's serial-port scan."""

import os


def _serial_ports():
    from serial.tools.list_ports import comports

    return comports()


def usb_status() -> dict:
    """List USB serial devices without opening a serial connection."""
    try:
        devices = _serial_ports()
    except (ImportError, OSError):
        return {"status": "unavailable", "ports": []}

    expected = os.environ.get("CLIO_ROARM_PORT", "").strip()
    ports = []
    matches = []
    for device in devices:
        if device.vid is None or device.pid is None:
            continue
        name = device.device
        ports.append(name)
        if expected:
            match = os.path.normcase(os.path.realpath(name)) == os.path.normcase(os.path.realpath(expected))
        else:
            labels = " ".join(value for value in (device.manufacturer, device.product, device.description) if value)
            match = "roarm" in labels.casefold()
        if match:
            matches.append(name)

    if len(matches) == 1:
        return {"status": "detected", "port": matches[0], "ports": sorted(ports)}
    return {"status": "missing" if expected or not ports else "unidentified", "ports": sorted(ports)}
