#!/usr/bin/env python3
"""Checks if a web application is up or down by looking at the HTTP status code.

UP    the page answered with a 2xx status code (redirects are followed)
DOWN  anything else: an error code (4xx or 5xx), a redirect that leads nowhere,
      or no answer at all

Examples:
  python health_checker.py https://github.com
  python health_checker.py https://github.com --count 10 --interval 30
  python health_checker.py https://wisecow.localhost:8443 --ca-file wisecow.crt

Exit code: 0 = up in every check, 1 = down at least once, 2 = wrong usage
"""
import argparse
import http.client
import ssl
import sys
import time
import urllib.error
import urllib.request


def check_once(url, timeout=5, allow=(), ca_file=None):
    """Ask for the page one time. Returns (is_up, detail)."""
    context = ssl.create_default_context(cafile=ca_file)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "health-checker"})
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            code = response.status
    except urllib.error.HTTPError as error:
        code = error.code  # the application did answer, but with an error code
    except (OSError, http.client.HTTPException, ValueError) as error:
        # No answer: refused, timed out, unknown host, bad certificate, ...
        cause = error.reason if isinstance(error, urllib.error.URLError) else error
        return False, f"{type(cause).__name__}: {cause}"

    is_up = 200 <= code < 300 or code in allow
    return is_up, f"HTTP {code}"


def check(url, retries=0, **options):
    """Like check_once, but try again before calling the application down."""
    for attempt in range(retries + 1):
        if attempt > 0:
            time.sleep(1)
        is_up, detail = check_once(url, **options)
        if is_up:
            break
    return is_up, detail


def parse_arguments(arguments=None):
    parser = argparse.ArgumentParser(
        description="Checks if a web application is up or down by its HTTP status code."
    )
    parser.add_argument("url", help="address to check, for example https://github.com")
    parser.add_argument("--timeout", type=float, default=5, help="seconds to wait for an answer (default 5)")
    parser.add_argument("--retries", type=int, default=0, help="extra tries before it counts as down (default 0)")
    parser.add_argument("--count", type=int, default=1, help="how many checks to make (default 1)")
    parser.add_argument("--interval", type=float, default=60, help="seconds between two checks (default 60)")
    parser.add_argument("--allow", type=int, action="append", default=[], metavar="CODE",
                        help="count this code as up too, for example 401 for a page with a login")
    parser.add_argument("--ca-file", help="trust this certificate file (for a self-signed certificate)")
    args = parser.parse_args(arguments)

    if not args.url.lower().startswith(("http://", "https://")):
        parser.error("the address must start with http:// or https://")
    if args.timeout <= 0 or args.count < 1 or args.retries < 0 or args.interval < 0:
        parser.error("timeout and count must be above 0, retries and interval 0 or more")
    return args


def main(arguments=None):
    args = parse_arguments(arguments)
    done = ups = 0
    try:
        while done < args.count:
            if done > 0:
                time.sleep(args.interval)
            start = time.perf_counter()
            is_up, detail = check(args.url, args.retries, timeout=args.timeout,
                                  allow=args.allow, ca_file=args.ca_file)
            milliseconds = (time.perf_counter() - start) * 1000
            done += 1
            ups += is_up
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {'UP' if is_up else 'DOWN':4}  "
                  f"{args.url}  {detail}  ({milliseconds:.0f} ms)", flush=True)
    except KeyboardInterrupt:
        print("Stopped.")

    if done > 1:
        print(f"{done} checks: {ups} up, {done - ups} down, uptime {100 * ups / done:.1f}%")
    return 0 if done and ups == done else 1


if __name__ == "__main__":
    sys.exit(main())
