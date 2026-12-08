import hashlib
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import requests


class FetchError(Exception):
    def __init__(self, status, detail):
        self.status = status
        super().__init__(detail)


def canonical(url):
    p = urlsplit(url)
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or '/', p.query, ''))


class Fetcher:
    agent = 'IITJobRadar/1.0'

    def __init__(self, domains, settings, cache):
        self.domains = domains
        self.settings = settings
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers['User-Agent'] = self.agent
        self.robots = {}
        self.last_request = {}

    def allowed(self, url):
        try:
            p = urlsplit(url)
            return bool(p.scheme == 'https' and not p.username and not p.password and p.port in (None, 443)
                        and p.hostname and any(p.hostname == d or p.hostname.endswith('.' + d) for d in self.domains))
        except ValueError:
            return False

    def get(self, url, check_robots=True, accept=None):
        current = canonical(url)
        for _ in range(6):
            if not self.allowed(current):
                raise FetchError('Access restricted', 'URL or redirect is outside configured HTTPS domains')
            p = urlsplit(current)
            origin = f'{p.scheme}://{p.netloc}'
            if check_robots:
                if origin not in self.robots:
                    parser = RobotFileParser()
                    try:
                        raw, _, _ = self.get(origin + '/robots.txt', False)
                        parser.parse(raw.decode('utf-8', 'replace').splitlines())
                    except FetchError as error:
                        if str(error) not in ('HTTP 404', 'HTTP 410'):
                            raise
                        parser.parse([])
                    self.robots[origin] = parser
                if not self.robots[origin].can_fetch(self.agent, current):
                    raise FetchError('Access restricted', 'Disallowed by robots.txt')
            delay = self.settings['request_interval']
            if check_robots:
                delay = max(delay, self.robots[origin].crawl_delay(self.agent) or 0)
            cache_file = self.cache / hashlib.sha256(current.encode()).hexdigest()
            headers = {}
            if accept:
                headers['Accept'] = accept
            metadata = cache_file.with_suffix('.headers')
            try:
                mime, modified, tag = metadata.read_text(encoding='utf-8').splitlines()
                if cache_file.exists() and modified:
                    headers['If-Modified-Since'] = modified
                if cache_file.exists() and tag:
                    headers['If-None-Match'] = tag
            except (OSError, ValueError):
                mime = ''
            for attempt in range(2):
                wait = delay - (time.monotonic() - self.last_request.get(origin, 0))
                time.sleep(max(0, wait))
                self.last_request[origin] = time.monotonic()
                try:
                    with self.session.get(current, headers=headers, allow_redirects=False, stream=True,
                                          timeout=(self.settings['timeout'], self.settings['timeout'])) as response:
                        code = response.status_code
                        if code == 304 and cache_file.exists():
                            data = cache_file.read_bytes()
                            return data, current, response.headers.get('Content-Type', mime)
                        if code in (301, 302, 303, 307, 308) and response.headers.get('Location'):
                            current = urljoin(current, response.headers['Location'])
                            break
                        if code >= 500 and attempt == 0:
                            continue
                        if code != 200:
                            state = 'Access restricted' if code in (401, 403, 429, 451) else 'Website unavailable'
                            raise FetchError(state, f'HTTP {code}')
                        chunks = bytearray()
                        for chunk in response.iter_content(65536):
                            chunks.extend(chunk)
                            if len(chunks) > self.settings['max_bytes']:
                                raise FetchError('Manual verification required', 'Download exceeds configured limit')
                        if re.search(rb'<title[^>]*>\s*(?:just a moment|access denied|attention required)|\bcf-challenge\b', bytes(chunks[:6000]), re.I):
                            raise FetchError('Access restricted', 'Website returned an access challenge')
                        with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as output:
                            output.write(chunks)
                            tmp = output.name
                        os.replace(tmp, cache_file)
                        mime = response.headers.get('Content-Type', '')
                        metadata.write_text('\n'.join((mime, response.headers.get('Last-Modified', ''),
                                                       response.headers.get('ETag', ''), '')), encoding='utf-8')
                        return bytes(chunks), current, mime
                except requests.RequestException as error:
                    if attempt:
                        raise FetchError('Website unavailable', type(error).__name__) from error
        raise FetchError('Access restricted', 'Too many redirects')

