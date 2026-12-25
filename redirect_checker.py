#!/usr/bin/env python3
"""Inspect HTTP redirect chains and indexability hints without dependencies."""
import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REDIRECTS = {301, 302, 303, 307, 308}
DEFAULT_LIMIT = 1024 * 1024
USER_AGENT = "SEO-Redirect-Checker/1.0"


class NoRedirect(HTTPRedirectHandler):
    """Expose redirect responses rather than automatically following them."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SEOHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonical = []
        self.robots = {}
        self.base = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "base" and self.base is None and attrs.get("href"):
            self.base = attrs["href"]
        if tag == "link" and "canonical" in (attrs.get("rel") or "").lower().split():
            if attrs.get("href"):
                self.canonical.append(attrs["href"].strip())
        if tag == "meta":
            name = (attrs.get("name") or "").lower().strip()
            if name in {"robots", "googlebot", "googlebot-news", "yandex", "yandexbot",
                        "bingbot", "duckduckbot"}:
                self.robots.setdefault(name, []).append(attrs.get("content") or "")


@dataclass
class Hop:
    url: str
    status: int
    location: str | None
    x_robots_tag: list[str]


@dataclass
class Result:
    requested_url: str
    hops: list[Hop] = field(default_factory=list)
    final_url: str | None = None
    final_status: int | None = None
    canonical: list[str] = field(default_factory=list)
    meta_robots: dict[str, list[str]] = field(default_factory=dict)
    body_truncated: bool = False
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def validate_url(url):
    if not url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        raise ValueError("URL must be nonempty and contain no unencoded whitespace")
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("Use an absolute HTTP or HTTPS URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL credentials are not supported")
    _ = parts.port  # validate malformed ports
    return urldefrag(url)[0]


def inspect(url, *, timeout=10.0, max_redirects=10, body_limit=DEFAULT_LIMIT,
            opener=None):
    result = Result(requested_url=url)
    opener = opener or build_opener(NoRedirect())
    seen = set()
    try:
        current = validate_url(url)
        for redirects_followed in range(max_redirects + 1):
            if current in seen:
                result.error = "Redirect loop detected"
                break
            seen.add(current)
            request = Request(current, method="GET", headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.5",
                "Accept-Encoding": "identity",
            })
            try:
                response = opener.open(request, timeout=timeout)
            except HTTPError as exc:
                response = exc  # includes redirects and ordinary HTTP errors
            with response:
                code = response.getcode()
                location = response.headers.get("Location")
                result.hops.append(Hop(current, code, location,
                                       response.headers.get_all("X-Robots-Tag") or []))
                if code in REDIRECTS:
                    if not location:
                        result.error = "Redirect response has no Location header"
                        break
                    if redirects_followed >= max_redirects:
                        result.error = "Maximum redirect count reached"
                        break
                    current = validate_url(urljoin(current, location))
                    continue
                result.final_url = current
                result.final_status = code
                content_type = response.headers.get_content_type()
                if content_type not in {"text/html", "application/xhtml+xml"}:
                    result.warnings.append("Final response is not declared HTML")
                    break
                encoding = (response.headers.get("Content-Encoding") or "identity").lower()
                if encoding != "identity":
                    result.warnings.append("Compressed HTML was not parsed")
                    break
                body = response.read(body_limit + 1)
                result.body_truncated = len(body) > body_limit
                if result.body_truncated:
                    result.warnings.append("HTML truncated; indexability hints may be incomplete")
                charset = response.headers.get_content_charset() or "utf-8"
                try:
                    html = body[:body_limit].decode(charset, errors="replace")
                except LookupError:
                    html = body[:body_limit].decode("utf-8", errors="replace")
                parser = SEOHTML()
                parser.feed(html)
                parser.close()
                base = urljoin(current, parser.base) if parser.base else current
                result.canonical = [urljoin(base, href) for href in parser.canonical]
                result.meta_robots = parser.robots
                if len(result.canonical) > 1:
                    result.warnings.append("Multiple HTML canonical links found")
                break
        return result
    except (URLError, OSError, ValueError, UnicodeError) as exc:
        result.error = str(exc)
        return result


def print_result(result):
    for index, hop in enumerate(result.hops, 1):
        print(f"{index:2}. {hop.status}  {hop.url}")
        if hop.location:
            print(f"    Location: {hop.location}")
        for directive in hop.x_robots_tag:
            print(f"    X-Robots-Tag: {directive}")
    if result.final_url is not None:
        print(f"Final URL: {result.final_url}")
        print("Canonical:", ", ".join(result.canonical) or "(not found)")
        for name, values in result.meta_robots.items():
            print(f"Meta {name}: {', '.join(values)}")
    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if result.error:
        print(f"Error: {result.error}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Absolute URL, e.g. https://example.com/")
    parser.add_argument("--timeout", type=float, default=10.0, help="Per socket timeout (seconds)")
    parser.add_argument("--max-redirects", type=int, default=10)
    parser.add_argument("--json", action="store_true", help="Machine-readable output")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or not (0 < args.timeout <= 120):
        parser.error("--timeout must be greater than 0 and at most 120")
    if not 0 <= args.max_redirects <= 50:
        parser.error("--max-redirects must be between 0 and 50")
    result = inspect(args.url, timeout=args.timeout, max_redirects=args.max_redirects)
    if args.json:
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
    else:
        print_result(result)
    return 1 if result.error or result.final_status is None or result.final_status >= 400 else 0


if __name__ == "__main__":
    sys.exit(main())
