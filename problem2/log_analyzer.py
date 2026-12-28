#!/usr/bin/env python3
"""Reads an Apache or Nginx access log and prints a short report:
number of 404 errors, most requested pages, and the IP addresses
with the most requests.

Examples:
  python log_analyzer.py sample-logs/nginx-access.log
  python log_analyzer.py /var/log/apache2/access.log --top 10

Exit code: 0 = report printed, 1 = file not readable or no log lines in it,
2 = wrong usage
"""
import argparse
import re
import sys
from collections import Counter

# Apache and Nginx write the same start of a line by default:
# 10.0.0.1 - - [28/Dec/2026:09:00:00 +0000] "GET /page HTTP/1.1" 200 512 ...
LINE = re.compile(
    r'(?P<ip>\S+) \S+ .*?\[\d+/\w+/\d+:[^\[\]]+\] '  # IP address, user, [date:time]
    r'"(?P<request>(?:[^"\\]|\\.)*)" '  # "request", it may contain \" inside
    r'(?P<status>\d{3}) '  # status code
)
# GET /page?search=cow HTTP/1.1  ->  /page
REQUEST = re.compile(r"[A-Z]+ (?P<page>[^\s?]+)\S* HTTP/\d")


def analyze(lines):
    """Count everything we need in one pass through the lines."""
    result = {"requests": 0, "unreadable": 0, "statuses": Counter(),
              "pages": Counter(), "ips": Counter(), "pages_404": Counter()}
    for line in lines:
        if not line.strip():
            continue
        match = LINE.match(line)
        if not match:
            result["unreadable"] += 1
            continue

        result["requests"] += 1
        result["ips"][match["ip"]] += 1
        result["statuses"][match["status"]] += 1

        request = REQUEST.match(match["request"])
        if request:  # a broken request has no page, but it still counts above
            result["pages"][request["page"]] += 1
            if match["status"] == "404":
                result["pages_404"][request["page"]] += 1
    return result


def report(name, result, top=5):
    """Turn the numbers into text."""
    total = result["requests"]
    errors = result["statuses"]["404"]
    lines = [f"Log report for {name}",
             f"Requests:         {total}",
             f"404 errors:       {errors} ({100 * errors / total:.1f}%)",
             f"Unreadable lines: {result['unreadable']}",
             "", "Status codes"]
    lines += [f"  {count:>7}  {status}" for status, count in sorted(result["statuses"].items())]

    for title, counter in ((f"Top {top} most requested pages", result["pages"]),
                           (f"Top {top} IP addresses", result["ips"]),
                           (f"Top {top} pages with 404 errors", result["pages_404"])):
        lines += ["", title]
        lines += [f"  {count:>7}  {value}" for value, count in counter.most_common(top)] or ["  (none)"]
    return "\n".join(lines)


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Prints a short report about an Apache or Nginx access log.")
    parser.add_argument("logfile", help="path to the access log")
    parser.add_argument("--top", type=int, default=5, help="how many entries to show in each list (default 5)")
    args = parser.parse_args(arguments)
    if args.top < 1:
        parser.error("--top must be 1 or more")

    try:
        # Unusual characters become text like \xe9, so they can never stop the script
        with open(args.logfile, encoding="ascii", errors="backslashreplace") as lines:
            result = analyze(lines)
    except OSError as error:
        print(f"Cannot read {args.logfile}: {error}", file=sys.stderr)
        return 1
    if result["requests"] == 0:
        print(f"No access log lines found in {args.logfile}", file=sys.stderr)
        return 1

    print(report(args.logfile, result, args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
