# SEO Redirect Checker

A small, dependency-free Python CLI for investigating redirects, response codes and basic indexability hints. Built by ICONICA for site migration and SEO acceptance checks.

## Run

Requires Python 3.10 or newer. No pip installation is needed.

```sh
python3 redirect_checker.py https://example.com/
python3 redirect_checker.py https://example.com/old --max-redirects 5 --timeout 8 --json
python3 -m unittest -v
```

The output shows each hop's URL, HTTP status, Location and X-Robots-Tag (when present). It then reports the final URL, HTML canonical links and recognized robots meta directives. Redirect loops, missing Location and an exhausted redirect limit return errors. A final HTTP 4xx/5xx or transport error produces a nonzero exit code. The timeout applies per socket operation.

Example output from synthetic URLs:

```text
 1. 301  http://example.test/old
    Location: https://example.test/new
 2. 200  https://example.test/new
Final URL: https://example.test/new
Canonical: https://example.test/new
Meta robots: index, follow
```

**Limitations:** Only HTTP/HTTPS GET and server-rendered HTML are supported. TLS certificates are verified, redirects are followed up to the configured limit, and up to 1 MiB of final HTML is inspected. The tool does not execute JavaScript, parse robots.txt, simulate a search crawler or prove indexing. HTML directives are reported as evidence, not interpreted as an SEO guarantee. Use from your own workstation and only against URLs you are authorized to inspect. Do not expose this script as a public URL-fetch service: it has no server-side network allowlist or SSRF protection. The CLI makes requests directly using Python's standard HTTP client and environment proxy settings; it does not transmit results to an analytics service.

For a more extensive site audit and implementation support, see [ICONICA SEO services](https://iconica.site/services/prodvinutoe-seo).

## На русском

**SEO Redirect Checker** — простой инструмент для приёмки изменений сайта: проверить переход с HTTP на HTTPS, сохранение пути адреса, цепочку 301/302, конечный ответ, canonical и ограничения индексации в HTTP-заголовках и HTML. Нужен только Python 3.10+.

```sh
python3 redirect_checker.py https://example.com/ --json
python3 -m unittest -v
```

Сначала проверьте старый и новый URL отдельно. Если в цепочке лишние переходы или цикл, проверьте правила сервера. Если canonical указывает на другой адрес или присутствует `noindex`, уточните, какой URL должен попасть в поиск.

Ограничения: инструмент не исполняет JavaScript, не анализирует robots.txt и не сообщает, находится ли страница в индексе Яндекса или Google. Проверка HTML ограничена 1 МиБ, а TLS проверяется обычным способом. Это локальный CLI, а не сервис для приёма произвольных URL от посетителей. Запускайте только для адресов, которые вы вправе проверять.

[SEO-аудит и продвижение сайтов от ICONICA](https://iconica.site/services/prodvinutoe-seo).

MIT License.
