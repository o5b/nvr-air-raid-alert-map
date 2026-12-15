# Ukraine Air Raid Alert Map for NVRs

**English** · [Українська](README.ua.md) · [Русский](README.ru.md)

Use a spare channel on your network video recorder to display a map of Ukraine alongside your cameras. A Linux computer presents the map as an ONVIF camera. No firmware changes, browser or second monitor required.

![An NVR monitor with the alert map in the bottom-right tile](docs/images/monitor.jpg)

*Photo of a working setup. The map shows a past snapshot, not current alerts. The three camera feeds were replaced with illustrations for privacy.*

> This is a supplementary display. Follow sirens and official alerts. A missing report does not mean that an area is safe.

## What you see

The map shows regional and district alerts. A dot represents a report for a community, not the location of a threat. Grey means the status is unknown. The Kyiv clock runs every second; **Data** shows the time of the last accepted snapshot.

[Full-size demo](docs/images/demo-en.png) · [Loss of data](docs/images/no-data-en.png)

<details>
<summary>Compare the two display states</summary>

![English demo with simulated alerts](docs/images/demo-en.png)

If the request fails, the provider marks its data stale or the snapshot is more than 120 seconds old, the map hides the old statuses. It checks again after about 35 seconds.

![Grey map with a no-current-data warning](docs/images/no-data-en.png)

</details>

## Try it without a recorder

Run these commands from the project directory on Debian or Ubuntu with Python 3.10+. The first command installs dependencies. Rendering the demo itself works offline.

```bash
sudo apt install python3 python3-pil fonts-dejavu-core tzdata ffmpeg curl ca-certificates
python3 alert_map.py --language en --demo demo.png
```

Open `demo.png`. To test video, [install go2rtc](docs/installation.md#go2rtc) for your CPU. In one terminal run:

```bash
python3 nvr_alert_map.py --bench --demo --language en --minutes 2
```

After a few seconds, in another terminal in the same directory:

```bash
python3 nvr_alert_map.py --bench --check
```

`PASS` means the ONVIF profile and changing RTSP frames were verified. It does not verify data freshness or NVR playback. Stop the demo with Ctrl+C. Run without `--demo` to try the live feed locally.

## Connect the NVR

The Linux host needs internet access to [Tryvoha.online](https://tryvoha.online/) and a stable private IPv4 address. The stream has no password or encryption. Use a trusted LAN only and **do not forward the ports**.

Copy `config.example.json` to `config.json`. Replace both `null` values with the host and recorder addresses in quotes. The addresses below are examples only:

```json
{
  "lan": "10.23.0.10",
  "recorder": "10.23.0.20",
  "language": "en",
  "fps": 1,
  "gop_seconds": 2
}
```

Set `language` to `en` (default), `uk` or `ru`.

```bash
python3 nvr_alert_map.py --config config.json --minutes 30
```

Add the source manually to a free tile:

| NVR field | Value |
| --- | --- |
| Protocol | ONVIF |
| Host | IP of the Linux computer, not the recorder |
| ONVIF port | `11984` |
| IP Channel | `1` even in tile 4: the virtual camera has one channel |
| Username and password | Leave both empty |

Video uses H.264 at 1280×720 over RTSP/TCP on port `18554`. Check that the clock advances and the data timestamp updates. The original setup used an Orange Pi PC running Armbian and an NBD8008R-PL recorder. Other recorders may handle ONVIF differently.

[Configuration and systemd](docs/installation.md) · [Troubleshooting](docs/troubleshooting.md) · [Data sources and attribution](docs/data.md)

Code: [MIT](LICENSE). Alert data: [Tryvoha.online](https://tryvoha.online/). Boundaries: Kartographia / OCHA Ukraine. Third-party data has separate terms.
