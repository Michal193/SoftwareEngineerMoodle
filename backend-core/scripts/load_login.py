"""Measure concurrent logins with synthetic accounts and report aggregate timings."""
import argparse
import asyncio
from collections import Counter
import json
import math
import os
import socket
from statistics import mean
from time import perf_counter
from urllib.parse import urlsplit


def percentile(sorted_times, fraction):
    return sorted_times[math.ceil(len(sorted_times) * fraction) - 1]


async def measure(target, accounts, password, timeout):
    server = urlsplit(target)
    addresses = await asyncio.get_running_loop().getaddrinfo(
        server.hostname, server.port, family=socket.AF_INET, type=socket.SOCK_STREAM,
    )
    address = addresses[0][4][0]
    start = asyncio.Event()

    async def login(account_number):
        body = json.dumps({
            'username': f'load-{account_number}@example.invalid',
            'password': password,
        }).encode()
        headers = (
            'POST /api/core/auth/login HTTP/1.1\r\n'
            f'Host: {server.netloc}\r\n'
            'Content-Type: application/json\r\n'
            f'Content-Length: {len(body)}\r\n'
            'Connection: close\r\n\r\n'
        ).encode()
        await start.wait()
        began = perf_counter()
        try:
            async with asyncio.timeout(timeout):
                reader, writer = await asyncio.open_connection(address, server.port)
                try:
                    writer.write(headers + body)
                    await writer.drain()
                    status_line = (await reader.readline()).split()
                    await reader.read()
                    status = status_line[1].decode('ascii')
                finally:
                    writer.close()
                    await writer.wait_closed()
        except TimeoutError:
            status = 'timeout'
        except (OSError, IndexError, UnicodeError):
            status = 'transport_error'
        return status, perf_counter() - began

    requests = [asyncio.create_task(login(number)) for number in range(1, accounts + 1)]
    await asyncio.sleep(0)
    start.set()
    outcomes = await asyncio.gather(*requests)

    counts = Counter(status for status, _ in outcomes)
    times = sorted(elapsed for _, elapsed in outcomes)
    return {
        'requests': accounts,
        'outcomes': dict(sorted(counts.items())),
        'error_percent': round(100 * (accounts - counts['200']) / accounts, 2),
        'timeouts': counts['timeout'],
        'seconds': {
            'mean': round(mean(times), 4),
            'p95': round(percentile(times, .95), 4),
            'p99': round(percentile(times, .99), 4),
            'max': round(times[-1], 4),
        },
        'within_two_seconds': counts['200'] == accounts and times[-1] < 2,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--accounts', type=int, default=1000)
    parser.add_argument('--timeout', type=float, default=20)
    parser.add_argument('--strict', action='store_true', help='Exit 1 if any login fails or takes 2 seconds or more.')
    args = parser.parse_args()
    if not 1 <= args.accounts <= 1000 or args.timeout <= 0:
        parser.error('Use 1–1000 accounts and a positive timeout.')
    password = os.environ.get('LOGIN_LOAD_PASSWORD')
    target = os.environ.get('LOGIN_LOAD_TARGET', 'http://core:8000')
    if not password:
        parser.error('Set LOGIN_LOAD_PASSWORD through the test environment.')
    if target not in ('http://core:8000', 'http://127.0.0.1:8000'):
        parser.error('The target must be the isolated Core container or a local Core API.')
    report = asyncio.run(measure(target, args.accounts, password, args.timeout))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return int(args.strict and not report['within_two_seconds'])


if __name__ == '__main__':
    raise SystemExit(main())
