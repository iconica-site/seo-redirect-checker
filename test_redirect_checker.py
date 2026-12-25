"""Deterministic fixtures: no public or private servers required."""
import io
import unittest
from email.message import Message
from urllib.error import HTTPError, URLError

from redirect_checker import inspect, main


class Fixture(io.BytesIO):
    def __init__(self, status, headers=None, body=b""):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for name, value in headers or []:
            self.headers[name] = value

    def getcode(self):
        return self.status


class FakeOpener:
    def __init__(self, fixtures):
        self.fixtures = fixtures
        self.requested = []

    def open(self, request, timeout):
        url = request.full_url
        self.requested.append(url)
        fixture = self.fixtures[url]
        if isinstance(fixture, Exception):
            raise fixture
        status, headers, body = fixture
        response = Fixture(status, headers, body)
        if status >= 300:
            raise HTTPError(url, status, "fixture", response.headers, response)
        return response


class CheckerTests(unittest.TestCase):
    def test_relative_chain_and_html_hints(self):
        opener = FakeOpener({
            "http://example.test/old": (301, [("Location", "https://example.test/new")], b""),
            "https://example.test/new": (302, [("Location", "/final")], b""),
            "https://example.test/final": (200, [
                ("Content-Type", "text/html; charset=utf-8"),
                ("X-Robots-Tag", "noindex"),
                ("X-Robots-Tag", "nofollow"),
            ], b'<LINK rel="alternate canonical" HREF="/preferred">'
               b'<meta name="robots" content="index, follow">'
               b'<meta name="Yandex" content="noindex">'),
        })
        result = inspect("http://example.test/old#fragment", opener=opener)
        self.assertEqual([hop.status for hop in result.hops], [301, 302, 200])
        self.assertEqual(result.final_url, "https://example.test/final")
        self.assertEqual(result.canonical, ["https://example.test/preferred"])
        self.assertEqual(result.meta_robots, {"robots": ["index, follow"], "yandex": ["noindex"]})
        self.assertEqual(result.hops[-1].x_robots_tag, ["noindex", "nofollow"])
        self.assertIsNone(result.error)

    def test_loop_stops(self):
        opener = FakeOpener({
            "https://example.test/a": (301, [("Location", "/b")], b""),
            "https://example.test/b": (302, [("Location", "/a")], b""),
        })
        result = inspect("https://example.test/a", opener=opener)
        self.assertEqual(len(result.hops), 2)
        self.assertIn("loop", result.error.lower())

    def test_limit_and_missing_location(self):
        opener = FakeOpener({"https://example.test/a": (301, [("Location", "/b")], b"")})
        self.assertIn("maximum", inspect("https://example.test/a", opener=opener,
                                         max_redirects=0).error.lower())
        opener = FakeOpener({"https://example.test/a": (301, [], b"")})
        self.assertIn("no Location", inspect("https://example.test/a", opener=opener).error)

    def test_http_error_is_reported(self):
        opener = FakeOpener({"https://example.test/a": (404, [
            ("Content-Type", "text/plain")], b"not found")})
        result = inspect("https://example.test/a", opener=opener)
        self.assertEqual(result.final_status, 404)
        self.assertIsNone(result.error)
        self.assertTrue(result.warnings)

    def test_non_http_redirect_rejected(self):
        opener = FakeOpener({"https://example.test/a": (301, [
            ("Location", "file:///etc/passwd")], b"")})
        result = inspect("https://example.test/a", opener=opener)
        self.assertIn("HTTP or HTTPS", result.error)
        self.assertEqual(len(opener.requested), 1)

    def test_url_and_transport_errors(self):
        self.assertIn("credentials", inspect("https://user:pass@example.test").error)
        opener = FakeOpener({"https://example.test/a": URLError("fixture timeout")})
        self.assertIn("timeout", inspect("https://example.test/a", opener=opener).error)

    def test_truncation(self):
        opener = FakeOpener({"https://example.test/a": (200, [
            ("Content-Type", "text/html")], b"<html>" + b"x" * 40)})
        result = inspect("https://example.test/a", opener=opener, body_limit=16)
        self.assertTrue(result.body_truncated)
        self.assertTrue(result.warnings)

    def test_base_and_multiple_canonical(self):
        opener = FakeOpener({"https://example.test/a": (200, [
            ("Content-Type", "text/html")], b'<base href="/docs/">'
            b'<link rel="canonical" href="one"><link rel="canonical" href="two">')})
        result = inspect("https://example.test/a", opener=opener)
        self.assertEqual(result.canonical, ["https://example.test/docs/one",
                                            "https://example.test/docs/two"])
        self.assertTrue(result.warnings)

    def test_cli_invalid_timeout(self):
        with self.assertRaises(SystemExit) as result:
            main(["https://example.test/", "--timeout", "nan"])
        self.assertEqual(result.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
