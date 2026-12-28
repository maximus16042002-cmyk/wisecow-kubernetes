"""Tests for log_analyzer.py.

The two sample logs come from a real Nginx and a real Apache server. I sent
37 requests with a fixed plan to each of them, so the right numbers below are
known from the plan and not from the output of the script.
"""
from pathlib import Path

import pytest

import log_analyzer

SAMPLES = Path(__file__).parent.parent / "sample-logs"
GOOD = '10.0.0.1 - - [28/Dec/2026:09:00:00 +0000] "GET /cow HTTP/1.1" 200 12 "-" "browser"'


@pytest.fixture
def log(tmp_path):
    """Writes the given lines into a file and returns its path."""
    def write(*lines):
        path = tmp_path / "access.log"
        path.write_bytes(b"".join((x if isinstance(x, bytes) else x.encode()) + b"\n" for x in lines))
        return str(path)
    return write


@pytest.mark.parametrize("name, page_with_quote", [
    ("nginx-access.log", r"/a\x22b.html"),
    ("apache-access.log", r"/a\"b.html"),
])
def test_numbers_match_the_requests_that_were_sent(name, page_with_quote):
    with open(SAMPLES / name) as lines:
        result = log_analyzer.analyze(lines)
    assert result["requests"] == 37
    assert result["unreadable"] == 0
    assert result["statuses"] == {"200": 24, "404": 12, "400": 1}
    assert result["pages"] == {"/": 18, "/about.html": 6, "/old-page.html": 6,
                               "/missing.html": 4, "/admin": 1, page_with_quote: 1}
    assert result["pages_404"] == {"/old-page.html": 6, "/missing.html": 4,
                                   "/admin": 1, page_with_quote: 1}
    assert result["ips"] == {"172.31.250.11": 16, "172.31.250.12": 11,
                             "172.31.250.13": 7, "172.31.250.14": 3}


def test_report_has_the_three_things_the_task_asks_for(capsys):
    assert log_analyzer.main([str(SAMPLES / "nginx-access.log")]) == 0
    output = capsys.readouterr().out
    assert "404 errors:       12 (32.4%)" in output
    assert "     18  /\n" in output
    assert "     16  172.31.250.11\n" in output


def test_damaged_lines_are_counted_and_do_not_stop_the_report():
    result = log_analyzer.analyze([GOOD, "no log line at all", GOOD[:60], "", GOOD])
    assert result["requests"] == 2
    assert result["unreadable"] == 2


def test_the_part_after_the_question_mark_is_the_same_page():
    lines = [GOOD.replace("/cow", page) for page in ("/cow", "/cow?a=1", "/cow?b=2&c=3")]
    assert log_analyzer.analyze(lines)["pages"] == {"/cow": 3}


def test_404_only_counts_the_status_code():
    lines = [GOOD.replace("/cow", "/404"), GOOD.replace("200 12", "200 404"),
             GOOD.replace("200 12", "500 12"), GOOD.replace("200 12", "404 12")]
    result = log_analyzer.analyze(lines)
    assert result["statuses"] == {"200": 2, "404": 1, "500": 1}
    assert result["pages_404"] == {"/cow": 1}


def test_ipv6_address_and_user_name():
    result = log_analyzer.analyze([GOOD.replace("10.0.0.1 - -", "2001:db8::1 - john")])
    assert result["ips"] == {"2001:db8::1": 1}
    assert result["pages"] == {"/cow": 1}


def test_other_log_format_is_reported_and_not_misread():
    # Apache can also write the host name first. My first version counted
    # "example.com:80" as an IP address here, without any warning.
    result = log_analyzer.analyze(["example.com:80 " + GOOD])
    assert result["requests"] == 0
    assert result["unreadable"] == 1


def test_broken_request_counts_but_has_no_page():
    line = r'10.0.0.9 - - [28/Dec/2026:09:00:00 +0000] "\x16\x03\x01" 400 157 "-" "-"'
    result = log_analyzer.analyze([line])
    assert result["statuses"] == {"400": 1}
    assert result["ips"] == {"10.0.0.9": 1}
    assert result["pages"] == {}


def test_no_404_errors(log, capsys):
    assert log_analyzer.main([log(GOOD)]) == 0
    output = capsys.readouterr().out
    assert "404 errors:       0 (0.0%)" in output
    assert "(none)" in output


def test_top_limits_the_lists(log, capsys):
    lines = [GOOD.replace("/cow", f"/page{number}") for number in range(9)]
    log_analyzer.main([log(*lines), "--top", "2"])
    output = capsys.readouterr().out
    assert output.count("/page") == 2


def test_unusual_characters_do_not_stop_the_script(log, capsys):
    path = log(GOOD.replace("/cow", "/café"), GOOD.encode().replace(b"/cow", b"/\xff\xfe"))
    assert log_analyzer.main([path]) == 0
    assert r"/caf\xc3\xa9" in capsys.readouterr().out


@pytest.mark.parametrize("lines", [[], ["just some text", "more text"]])
def test_file_without_log_lines(log, capsys, lines):
    assert log_analyzer.main([log(*lines)]) == 1
    assert "No access log lines found" in capsys.readouterr().err


def test_missing_file(capsys):
    assert log_analyzer.main(["no-such-file.log"]) == 1
    assert "Cannot read" in capsys.readouterr().err


@pytest.mark.parametrize("arguments", [[], ["x.log", "--top", "0"], ["x.log", "--top", "many"]])
def test_wrong_usage_is_refused(arguments):
    with pytest.raises(SystemExit) as stop:
        log_analyzer.main(arguments)
    assert stop.value.code == 2
