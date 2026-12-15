# Troubleshooting

[Setup](installation.md) · [English](../README.md) · [Українська](../README.ua.md) · [Русский](../README.ru.md)

Start with the [offline loopback test](installation.md#bench-test). It separates video problems from network and provider problems.

### No connection on the recorder

- Use the IP of the computer running the map, not the recorder’s own IP. Add a device manually: ONVIF port `11984`, **IP Channel 1**, no username or password. The source has one channel even if you select tile 4. Discovery is not required.
- Check `lan` and `recorder` in `config.json` against their current DHCP assignments. `--bench` is intentionally invisible on the LAN.
- Run `python3 nvr_alert_map.py --config config.json --check` on the host. A local pass does not prove the NVR connected. Verify the picture on the monitor. For a connection check on the host, use `ss -tn state established '( sport = :18554 )'` and compare the peer with the NVR address.
- Keep TCP ports `11984` and `18554` available between these two devices only. A recorder that requires credentials, UDP video or a different ONVIF profile may not work with this setup.

### `Address already in use` or a missing video stream

Check `ss -ltn` for listeners. Do not start a second instance if the systemd service is already active. The bench uses `12984` and `19554` on loopback. The first encoded frames may take several seconds. Repeat `--check` after the publisher is ready.

A slow board should start at `fps: 1` and `gop_seconds: 2`. If your NVR needs more frequent frames, try `fps: 5` and `gop_seconds: 1` and restart the source. Do not increase API polling.

### The clock moves but the map is grey

The clock comes from the Linux host, not the provider. Check system time, DNS, HTTPS connectivity and the provider timestamp. Run `python3 alert_map.py --preview preview.png`. Failed requests or stale snapshots hide statuses, not the clock. The last accepted timestamp may remain visible. Never interpret missing data as an all-clear.

An individual grey area may be outside the catalogue or have an ambiguous match. The counter indicates reports that could not be mapped reliably. Do not infer a location from the number.

### The service keeps restarting

Check `systemctl status nvr-alert-map.service` and `journalctl -u nvr-alert-map.service -n 60 --no-pager`. Verify that `/etc/nvr-alert-map/config.json` contains both addresses and the installed files are readable by the service. Test the system Python, not just a virtual environment. Check that go2rtc matches your CPU and FFmpeg includes libx264.

Before reporting an issue, redact IPs, camera images, tokens, serial numbers and device names. Include the model, OS, CPU architecture, program versions and whether the offline demo worked.
