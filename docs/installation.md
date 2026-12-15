# Installation and operation

[English](../README.md) · [Українська](../README.ua.md) · [Русский](../README.ru.md)

Run the examples in Bash from the root of the extracted project. Use a Linux PC or single-board computer on the same trusted LAN as the NVR. No desktop session or HDMI output from the computer is needed.

## Linux dependencies

On Debian or Ubuntu, use the system Python 3.10+ and distribution packages:

```bash
sudo apt update
sudo apt install python3 python3-pil fonts-dejavu-core tzdata ffmpeg curl ca-certificates
python3 -c 'from PIL import ImageFont; from zoneinfo import ZoneInfo; print(ZoneInfo("Europe/Kyiv"), ImageFont.truetype("DejaVuSans.ttf", 20).getname())'
ffmpeg -hide_banner -h encoder=libx264
```

If using a virtual environment instead, run `python3 -m pip install -r requirements.txt` inside it. Fonts, time zone data, FFmpeg and go2rtc are still system or standalone dependencies. The service example below uses the system Python.

## go2rtc

Use [go2rtc v1.9.15](https://github.com/AlexxIT/go2rtc/releases/tag/v1.9.15). The following optional installer verifies a Linux build against the SHA-256 digest in the [release metadata][6] before installing it locally. It does not install a service. On mixed 32/64-bit systems, check the userspace architecture first.

```bash
(
  set -eu
  case "$(uname -m)" in
    x86_64)  arch=amd64; sha=20b46c6910734cb05ecefb234066f36868ff19b42ba1418a7a32e13a3e035712 ;;
    armv7l)  arch=arm;   sha=cbffe4075a004e2015fd9d7e324800ab7968b52f49e9ce803361879d5e246028 ;;
    aarch64) arch=arm64; sha=af416f22b21a24ab83b8d78642190b4932ae695b4e386853f11d1b0319781763 ;;
    *) printf '%s\n' 'Select the correct go2rtc build manually.' >&2; exit 1 ;;
  esac
  mkdir -p .tools
  file=$(mktemp .tools/go2rtc.XXXXXX)
  trap 'rm -f "$file"' EXIT
  curl -fLsS --proto '=https' --proto-redir '=https' \
    "https://github.com/AlexxIT/go2rtc/releases/download/v1.9.15/go2rtc_linux_$arch" -o "$file"
  printf '%s  %s\n' "$sha" "$file" | sha256sum -c -
  install -m 0755 "$file" .tools/go2rtc
  .tools/go2rtc -v
)
```

Alternatively, place a verified executable at `.tools/go2rtc`, install it in `PATH` or set `GO2RTC_BIN` to an absolute executable path. The environment variable takes precedence. The project starts its own instance, with the [LAN](../config/go2rtc.yml) or [loopback](../config/go2rtc-bench.yml) configuration. Do not start a separate go2rtc daemon on these ports.

## Bench test

1. Run `python3 nvr_alert_map.py --bench --demo --minutes 2`. No API requests or LAN listeners are needed. The demo watermark stays visible throughout. `--demo` cannot be used on the LAN.
2. From a second terminal, run `python3 nvr_alert_map.py --bench --check`. Expect `PASS` after the first frames arrive. For a visual check, open `rtsp://127.0.0.2:19554/alert-map` using RTSP over TCP.
3. Stop the demo with Ctrl+C. For a separate data check run `python3 alert_map.py --preview preview.png`. Exit code 2 means a no-data image was written. `--no-data offline.png` draws that state without any requests.
4. `python3 nvr_alert_map.py --bench --minutes 2` uses live data but still serves only on loopback. Repeat the check above. Test the clock and the data timestamp separately.

## LAN settings

```bash
cp -n config.example.json config.json
```

Edit the new file. It is not read automatically: pass `--config config.json` when starting and checking the stream. Command-line addresses and language override the file.

| Key | Meaning |
| --- | --- |
| `lan` | Private IPv4 address assigned to the Linux host. Reserve it in DHCP. |
| `recorder` | Different private IPv4 address of the recorder. Reserve it too. |
| `language` | HUD labels: `en` (default), `uk` or `ru`. |
| `fps` | Integer from 1 to 10, default 1. Higher values repeat frames, not API calls. |
| `gop_seconds` | Maximum keyframe interval in seconds, integer from 1 to 5, default 2. |

Use address strings from RFC 1918 networks. `--lan` and `--recorder` can be supplied together instead of a file. Run a bounded trial first:

```bash
python3 nvr_alert_map.py --config config.json --minutes 30
```

In another terminal on the same host:

```bash
python3 nvr_alert_map.py --config config.json --check
```

Manually add an ONVIF camera to an unused tile: Linux host IP, TCP port `11984`, source channel `1`, blank credentials. The media URI is `rtsp://HOST_IP:18554/alert-map` (replace `HOST_IP`). Use RTSP over TCP. Only the configured NVR and the host can use the relay. Anyone on the host can access loopback services. **This is not authentication.** Keep the LAN isolated, restrict inbound access with a firewall and never forward these ports to the internet.

Default lifetime is 60 minutes. `--minutes` accepts 1–120; `--forever` runs until stopped. The application does not change recorder settings. If you remove the source, remove only its tile from the recorder.

## Optional systemd service

Only after confirming that the manual trial works, stop it. These commands are for a **new** installation with system Python and a local `.tools/go2rtc`. Inspect existing paths and unit files first; do not overwrite a working setup. The service uses a temporary unprivileged system account (`DynamicUser=yes`).

```bash
sudo install -d -m 0755 /opt/nvr-alert-map/{data,config,.tools} /etc/nvr-alert-map
sudo install -m 0644 alert_map.py district_render.py nvr_alert_map.py /opt/nvr-alert-map/
sudo install -m 0644 data/ukraine-raion-map.json /opt/nvr-alert-map/data/
sudo install -m 0644 config/go2rtc*.yml /opt/nvr-alert-map/config/
sudo install -m 0755 .tools/go2rtc /opt/nvr-alert-map/.tools/
sudo install -m 0644 config.json /etc/nvr-alert-map/config.json
sudo install -m 0644 deploy/nvr-alert-map.service.example /etc/systemd/system/nvr-alert-map.service
sudo systemctl daemon-reload
sudo systemctl enable --now nvr-alert-map.service
systemctl status nvr-alert-map.service
```

The service uses the installed copy of the config. After changing it, run `sudo systemctl restart nvr-alert-map.service`. To stop it and disable autostart:

```bash
sudo systemctl disable --now nvr-alert-map.service
```

## Development

Run `python3 -m unittest discover -s tests -v` offline. See [data provenance](data.md) for the optional geometry builder and [troubleshooting](troubleshooting.md) for connection checks.

<!--
Sources:
-->

[6]: https://api.github.com/repos/AlexxIT/go2rtc/releases/tags/v1.9.15
