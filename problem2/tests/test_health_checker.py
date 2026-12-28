"""Tests for health_checker.py. They use small real servers on this computer."""
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import health_checker


class TestSite(BaseHTTPRequestHandler):
    """Answers /200 with status 200, /404 with 404, and so on."""
    __test__ = False  # this is a server, not a test class
    flaky = []  # status codes that /flaky gives, one after the other

    def do_GET(self):
        redirects = {"/moved": "/200", "/moved-to-nothing": "/404", "/loop": "/loop"}
        if self.path in redirects:
            self.send_response(302)
            self.send_header("Location", redirects[self.path])
        elif self.path == "/slow":
            time.sleep(1.5)
            self.send_response(200)
        elif self.path == "/flaky":
            self.send_response(self.flaky.pop(0))
        else:
            self.send_response(int(self.path.strip("/")))
        self.end_headers()

    def log_message(self, *args):
        pass  # keep the test output clean


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), TestSite)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def raw_server():
    """Starts a server that sends exactly these bytes and hangs up."""
    sockets = []

    def start(answer):
        listener = socket.create_server(("127.0.0.1", 0))
        sockets.append(listener)

        def serve():
            connection, _ = listener.accept()
            connection.recv(4096)
            connection.sendall(answer)
            connection.close()

        threading.Thread(target=serve, daemon=True).start()
        return f"http://127.0.0.1:{listener.getsockname()[1]}"

    yield start
    for listener in sockets:
        listener.close()


@pytest.fixture(autouse=True)
def no_waiting_between_checks(monkeypatch):
    """Skip the pauses of the script, but not the ones of the test server."""
    class FakeTime:
        sleep = staticmethod(lambda seconds: None)
        strftime = staticmethod(time.strftime)
        perf_counter = staticmethod(time.perf_counter)

    monkeypatch.setattr(health_checker, "time", FakeTime)


@pytest.mark.parametrize("code, expected", [
    (200, True), (204, True), (299, True), (300, False), (304, False),
    (400, False), (401, False), (404, False), (500, False), (503, False),
])
def test_status_code_decides_up_or_down(site, code, expected):
    assert health_checker.check_once(f"{site}/{code}") == (expected, f"HTTP {code}")


def test_redirect_to_a_good_page_is_up(site):
    assert health_checker.check_once(f"{site}/moved") == (True, "HTTP 200")


def test_redirect_to_a_missing_page_is_down(site):
    assert health_checker.check_once(f"{site}/moved-to-nothing") == (False, "HTTP 404")


def test_endless_redirect_is_down(site):
    # My first version said "up" here, because the last status code is a 302
    assert health_checker.check_once(f"{site}/loop") == (False, "HTTP 302")


def test_no_server_on_the_port_is_down():
    with socket.create_server(("127.0.0.1", 0)) as listener:
        free_port = listener.getsockname()[1]
    is_up, detail = health_checker.check_once(f"http://127.0.0.1:{free_port}")
    assert not is_up
    assert "ConnectionRefusedError" in detail


def test_unknown_host_is_down():
    assert health_checker.check_once("http://no-such-host.invalid")[0] is False


def test_too_slow_answer_is_down(site):
    start = time.perf_counter()
    is_up, detail = health_checker.check_once(f"{site}/slow", timeout=0.3)
    assert not is_up
    assert "timed out" in detail
    assert time.perf_counter() - start < 1.2  # it did not wait for the whole answer


@pytest.mark.parametrize("answer", [b"", b"this is not HTTP\r\n\r\n"])
def test_broken_answer_is_down(raw_server, answer):
    assert health_checker.check_once(raw_server(answer))[0] is False


def test_short_answer_of_wisecow_is_up(raw_server):
    # Wisecow sends no headers at all, only the status line
    assert health_checker.check_once(raw_server(b"HTTP/1.1 200\n\n\n<pre>moo</pre>\n")) == (True, "HTTP 200")


@pytest.mark.parametrize("address", ["http://", "http://a..b", "http://[::1", "http://127.0.0.1:port"])
def test_malformed_address_is_down_and_does_not_crash(address):
    assert health_checker.check_once(address)[0] is False


def test_allowed_code_counts_as_up(site):
    assert health_checker.check_once(f"{site}/401", allow=[401]) == (True, "HTTP 401")


def test_retry_hides_one_short_failure(site):
    TestSite.flaky[:] = [503, 200]
    assert health_checker.check(f"{site}/flaky", retries=1) == (True, "HTTP 200")


def test_without_retry_the_first_failure_counts(site):
    TestSite.flaky[:] = [503, 200]
    assert health_checker.check(f"{site}/flaky") == (False, "HTTP 503")


def test_still_down_after_all_retries(site):
    TestSite.flaky[:] = [503, 502, 500]
    assert health_checker.check(f"{site}/flaky", retries=2) == (False, "HTTP 500")
    assert TestSite.flaky == []  # it really asked three times


def test_uptime_summary(site, capsys):
    TestSite.flaky[:] = [200, 200, 503, 200]
    assert health_checker.main([f"{site}/flaky", "--count", "4"]) == 1
    output = capsys.readouterr().out
    assert output.count(" UP ") == 3
    assert output.count(" DOWN ") == 1
    assert "4 checks: 3 up, 1 down, uptime 75.0%" in output


@pytest.mark.parametrize("path, exit_code", [("/200", 0), ("/500", 1)])
def test_exit_code(site, path, exit_code):
    assert health_checker.main([site + path]) == exit_code


@pytest.mark.parametrize("arguments", [
    [], ["example.com"], ["file:///etc/passwd"], ["ftp://example.com"],
    ["http://a", "--count", "0"], ["http://a", "--timeout", "0"],
    ["http://a", "--retries", "-1"], ["http://a", "--interval", "-1"],
])
def test_wrong_usage_is_refused(arguments):
    with pytest.raises(SystemExit) as stop:
        health_checker.main(arguments)
    assert stop.value.code == 2
