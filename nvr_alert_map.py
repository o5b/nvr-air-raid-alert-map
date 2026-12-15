#!/usr/bin/env python3
"""Serve the alert map as a virtual ONVIF/RTSP camera on a trusted network."""

import argparse
import asyncio
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from contextlib import AsyncExitStack, suppress
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
HTTP, RTSP = 11984, 18554
STREAM = 'alert-map'
WIDTH, HEIGHT = 1280, 720
SOAP_ACTION = re.compile(rb'<(?:\w+:)?Body[^>]*>\s*<(?:\w+:)?([A-Za-z][A-Za-z0-9]{1,70})(?=[\s/>])')


@dataclass(frozen=True)
class StreamSettings:
    fps: int = 1
    gop_seconds: int = 2

    @property
    def keyint(self):
        return self.fps * self.gop_seconds

    @property
    def probe_frames(self):
        return min(20, max(4, self.fps * 4))


def read_config(path):
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or set(data) - {'fps', 'gop_seconds', 'lan', 'recorder', 'language'}:
        raise ValueError('expected an object with only lan, recorder, language, fps, gop_seconds')
    return data


def stream_settings(conf):
    fps = conf.get('fps', StreamSettings.fps)
    gop_seconds = conf.get('gop_seconds', StreamSettings.gop_seconds)
    if type(fps) is not int or not 1 <= fps <= 10:
        raise ValueError('fps must be an integer in 1..10')
    if type(gop_seconds) is not int or not 1 <= gop_seconds <= 5:
        raise ValueError('gop_seconds must be an integer in 1..5')
    return StreamSettings(fps, gop_seconds)


def lan_address(value):
    if not isinstance(value, str):
        raise TypeError('set both lan and recorder IPv4 addresses or use --bench')
    ip = IPv4Address(value)
    if not any(ip in IPv4Network(block) for block in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('use a private unicast IPv4 address on a trusted LAN or use --bench')
    return str(ip)


def go2rtc_binary():
    binary = os.environ.get('GO2RTC_BIN')
    if not binary:
        local = ROOT / '.tools' / 'go2rtc'
        binary = str(local) if local.exists() else 'go2rtc'
    executable = shutil.which(binary)
    if not executable:
        raise ValueError('install go2rtc in .tools/go2rtc or PATH, or set GO2RTC_BIN')
    return str(Path(executable).resolve())


def observe_http(direction, prefix):
    if direction == 'response':
        status = re.match(rb'HTTP/1\.[01] (\d{3}) ', prefix)
        return f'HTTP {status[1].decode()}' if status else None
    first_line, sep, _ = prefix.partition(b'\r\n')
    if not sep:
        return None
    match = re.fullmatch(rb'(POST|GET|HEAD|OPTIONS) (\S+) HTTP/1\.[01]', first_line)
    if not match:
        return 'unrecognized HTTP request'
    method = match[1].decode()
    path = match[2].split(b'?', 1)[0]
    # Don't log arbitrary URLs, credentials, request headers, or SOAP payloads.
    path = path.decode() if re.fullmatch(rb'/(?:onvif(?:/[a-zA-Z0-9_/-]{0,100})?)?', path) else '(other path)'
    _, sep, body = prefix.partition(b'\r\n\r\n')
    if not sep:
        return None
    if method != 'POST' or not re.search(rb'(?im)^Content-Length:\s*[1-9]', prefix.split(b'\r\n\r\n', 1)[0]):
        return f'{method} {path}'
    action = SOAP_ACTION.search(body)
    return f'{method} {path}: {action[1].decode()}' if action else None


async def relay(client_r, client_w, port, lan, recorder):
    peer, _ = client_w.get_extra_info('peername')
    backend_w = None
    if peer == recorder:
        print(f'NVR connection from {peer} on TCP {port}', flush=True)
    try:
        if peer not in (lan, recorder):
            return
        backend_r, backend_w = await asyncio.wait_for(asyncio.open_connection('127.0.0.1', port), timeout=3)

        async def copy(reader, writer, direction):
            prefix = bytearray() if peer == recorder and port == HTTP else None
            while data := await asyncio.wait_for(reader.read(65536), timeout=90):
                if prefix is not None:
                    prefix.extend(data[: 8192 - len(prefix)])
                    message = observe_http(direction, prefix)
                    if message or len(prefix) == 8192:
                        print(f'NVR {direction}: {message or "unrecognized HTTP message"}', flush=True)
                        prefix = None
                writer.write(data)
                await asyncio.wait_for(writer.drain(), timeout=10)
            if prefix:
                print(f'NVR {direction}: incomplete HTTP message', flush=True)
            writer.write_eof()

        tasks = (
            asyncio.create_task(copy(client_r, backend_w, 'request')),
            asyncio.create_task(copy(backend_r, client_w, 'response')),
        )
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (ConnectionError, OSError, asyncio.TimeoutError):
        pass
    finally:
        client_w.close()
        if backend_w is not None:
            backend_w.close()


async def stop_process(proc):
    if proc.returncode is None:
        with suppress(ProcessLookupError):
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=4)
        except asyncio.TimeoutError:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()


async def wait_port(port):
    for _ in range(30):
        try:
            _, writer = await asyncio.open_connection('127.0.0.1', port)
            writer.close()
            return
        except OSError:
            await asyncio.sleep(0.1)
    raise RuntimeError(f'go2rtc did not open loopback port {port}')


async def serve(lan, recorder, minutes, config, video, language, demo, binary):
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with AsyncExitStack() as stack:
        # Reserve LAN endpoints before starting go2rtc; serve only after readiness.
        servers = []
        for port in (HTTP, RTSP):

            async def handler(reader, writer, dest=port):
                await relay(reader, writer, dest, lan, recorder)

            server = await asyncio.start_server(handler, lan, port, start_serving=False)
            await stack.enter_async_context(server)
            servers.append(server)
        # Do not relay to a different service if either backend port is already busy.
        for port in (HTTP, RTSP):
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind(('127.0.0.1', port))
        go = await asyncio.create_subprocess_exec(
            binary,
            '-config',
            str(config),
            cwd=ROOT,
        )
        stack.push_async_callback(stop_process, go)
        await wait_port(HTTP)
        await wait_port(RTSP)
        read_fd, write_fd = os.pipe()
        pipe_input = stack.enter_context(os.fdopen(read_fd, 'rb'))
        with os.fdopen(write_fd, 'wb') as sink:
            renderer = await asyncio.create_subprocess_exec(
                sys.executable,
                str(ROOT / 'alert_map.py'),
                '--language',
                language,
                '--demo-frames' if demo else '--frames',
                stdout=sink,
            )
        stack.push_async_callback(stop_process, renderer)
        inputs = (
            '-f',
            'image2pipe',
            '-framerate',
            '1',
            '-vcodec',
            'png',
            '-probesize',
            '32768',
            '-analyzeduration',
            '1000000',
            '-i',
            'pipe:0',
            '-vf',
            f'fps={video.fps}',
        )
        publisher = await asyncio.create_subprocess_exec(
            'ffmpeg',
            '-hide_banner',
            '-loglevel',
            'warning',
            '-nostdin',
            *inputs,
            '-an',
            '-c:v',
            'libx264',
            '-preset',
            'ultrafast',
            '-tune',
            'zerolatency',
            '-threads',
            '2',
            '-profile:v',
            'baseline',
            '-pix_fmt',
            'yuv420p',
            '-g',
            str(video.keyint),
            '-f',
            'rtsp',
            '-rtsp_transport',
            'tcp',
            f'rtsp://127.0.0.1:{RTSP}/{STREAM}',
            stdin=pipe_input,
        )
        pipe_input.close()
        stack.push_async_callback(stop_process, publisher)
        for server in servers:
            await server.start_serving()
        lifetime = 'until stopped' if minutes is None else f'{minutes} min'
        kind = 'offline demo' if demo else 'map'
        prefix = 'Continuous' if minutes is None else 'Temporary'
        print(
            f'{prefix} {kind}: ONVIF {lan}:{HTTP}; RTSP {lan}:{RTSP}; '
            f'NVR {recorder}; {video.fps} fps, GOP up to {video.gop_seconds} s; lifetime {lifetime}',
            flush=True,
        )
        jobs = [asyncio.create_task(call) for call in (stop.wait(), go.wait(), publisher.wait())]
        jobs.append(asyncio.create_task(renderer.wait()))
        try:
            timeout = None if minutes is None else minutes * 60
            done, _ = await asyncio.wait(jobs, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                print('Session ended', flush=True)
            elif jobs[0] not in done:
                raise RuntimeError(
                    f'publisher child exited: go2rtc={go.returncode}, ffmpeg={publisher.returncode}, '
                    f'renderer={renderer.returncode}'
                )
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)


def decode_probe(actual, want, timeout):
    command = [
        'ffmpeg',
        '-hide_banner',
        '-loglevel',
        'error',
        '-nostdin',
        '-xerror',
        '-rtsp_transport',
        'tcp',
        '-i',
        actual,
        '-map',
        '0:v:0',
        '-frames:v',
        str(want),
        '-f',
        'framemd5',
        '-',
    ]
    # ONVIF may be ready before the encoder has published its first keyframe.
    for attempt in range(5):
        try:
            return subprocess.check_output(command, text=True, timeout=timeout, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as exc:
            if attempt == 4 or '404' not in exc.stderr:
                raise RuntimeError(f'RTSP check failed: {exc.stderr.strip()}') from exc
            time.sleep(2)


def check(lan, video):
    def soap(operation, payload='', device=False):
        ns = 'device' if device else 'media'
        service = f'http://www.onvif.org/ver10/{ns}/wsdl'
        body = (
            f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
            f'xmlns:{ns}="{service}"><s:Body><{ns}:{operation}>{payload}'
            f'</{ns}:{operation}></s:Body></s:Envelope>'
        )
        conn = http.client.HTTPConnection(lan, HTTP, timeout=4)
        try:
            path = '/onvif/device_service' if device else '/onvif/media_service'
            conn.request('POST', path, body, {'Content-Type': 'application/soap+xml'})
            res = conn.getresponse()
            if res.status != 200:
                raise RuntimeError(f'{operation}: HTTP {res.status}: {res.read(300)!r}')
            return ET.fromstring(res.read())
        finally:
            conn.close()

    caps = soap('GetCapabilities', device=True)
    media = caps.find('.//{*}Media/{*}XAddr')
    if media is None or not media.text or not media.text.startswith(f'http://{lan}:{HTTP}/'):
        raise RuntimeError(f'unexpected Media XAddr: {ET.tostring(caps)!r}')
    profiles = soap('GetProfiles').findall('.//{*}Profiles')
    tokens = [profile.get('token') for profile in profiles]
    if tokens != [STREAM]:
        raise RuntimeError(f'unexpected ONVIF profiles: {tokens}')
    uri = soap('GetStreamUri', f'<media:ProfileToken>{STREAM}</media:ProfileToken>')
    actual = uri.findtext('.//{*}Uri')
    if actual != f'rtsp://{lan}:{RTSP}/{STREAM}':
        raise RuntimeError(f'unexpected RTSP URI: {actual}')
    print(f'ONVIF media endpoint {media.text}; profile {STREAM}; {actual}', flush=True)

    conn = http.client.HTTPConnection(lan, HTTP, timeout=4)
    try:
        conn.request('GET', '/api/config')
        res = conn.getresponse()
        if res.status != 404:
            raise RuntimeError(f'unexpected status for blocked management route: {res.status}')
    finally:
        conn.close()

    want = video.probe_frames
    # Bound the check by sample duration plus startup/first-keyframe slack.
    timeout = max(15, want / video.fps + 10 + video.gop_seconds)
    data = decode_probe(actual, want, timeout)
    frames = [line.split(',')[-1].strip() for line in data.splitlines() if line and not line.startswith('#')]
    distinct = len(set(frames))
    if f'#dimensions 0: {WIDTH}x{HEIGHT}' not in data or len(frames) != want or distinct < 2:
        raise RuntimeError(f'unexpected decoded output: {data}')
    print(
        f'PASS: {len(frames)} frames ({distinct} distinct) decoded over RTSP/TCP '
        f'at {WIDTH}x{HEIGHT}; management API disabled'
    )


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='settings JSON (see config.example.json)')
    parser.add_argument('--lan', help='IPv4 address of the map host')
    parser.add_argument('--recorder', help='only allow this NVR and the host itself')
    parser.add_argument('--language', choices=('en', 'uk', 'ru'), help='map labels (default: en)')
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument('--minutes', type=int, choices=range(1, 121), default=60, metavar='1..120')
    duration.add_argument('--forever', action='store_true', help='publish until stopped')
    parser.add_argument('--check', action='store_true', help='verify an already running source')
    parser.add_argument('--bench', action='store_true', help='bind on loopback only')
    parser.add_argument('--demo', action='store_true', help='synthetic offline frames (bench only)')
    opts = parser.parse_args(argv)
    if opts.demo and not opts.bench:
        parser.error('--demo requires --bench')
    if opts.bench and (opts.lan is not None or opts.recorder is not None):
        parser.error('do not combine --bench with LAN addresses')
    try:
        config = read_config(opts.config)
        opts.video = stream_settings(config)
        opts.language = opts.language or config.get('language', 'en')
        if opts.language not in ('en', 'uk', 'ru'):
            raise ValueError('language must be en, uk or ru')
        if opts.bench:
            opts.lan, opts.recorder = '127.0.0.2', '127.0.0.1'
        else:
            opts.lan = lan_address(opts.lan if opts.lan is not None else config.get('lan'))
            opts.recorder = lan_address(
                opts.recorder if opts.recorder is not None else config.get('recorder')
            )
            if opts.lan == opts.recorder:
                raise ValueError('lan and recorder must be distinct')
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    return opts


def main():
    global HTTP, RTSP
    opts = options()
    if opts.bench:
        HTTP, RTSP = 12984, 19554
    config = ROOT / 'config' / ('go2rtc-bench.yml' if opts.bench else 'go2rtc.yml')
    try:
        if opts.check:
            check(opts.lan, opts.video)
        else:
            minutes = None if opts.forever else opts.minutes
            asyncio.run(
                serve(
                    opts.lan,
                    opts.recorder,
                    minutes,
                    config,
                    opts.video,
                    opts.language,
                    opts.demo,
                    go2rtc_binary(),
                )
            )
    except (
        ValueError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        ET.ParseError,
        http.client.HTTPException,
    ) as exc:
        sys.exit(f'Error: {exc}')


if __name__ == '__main__':
    main()
