import os

from .fetch import FetchError, canonical


def render_listing(fetch, url, initial, content_type, ready_selector=None):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise FetchError('Scraper configuration error', 'Install optional Playwright dependencies') from error
    request_count = 0

    def serve(route):
        nonlocal request_count
        request_count += 1
        request = route.request
        target = canonical(request.url)
        if request_count > 25 or request.method != 'GET' or request.resource_type in ('image', 'font', 'media', 'stylesheet') or not fetch.allowed(target):
            route.abort()
            return
        try:
            raw, final, mime = (initial, url, content_type or 'text/html') if target == url else fetch.get(target)
            if final != target:
                route.fulfill(status=302, headers={'location': final})
            else:
                route.fulfill(body=raw, content_type=mime or 'application/octet-stream')
        except FetchError:
            route.abort()

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=os.getenv('RADAR_BROWSER_CHANNEL'))
            context = browser.new_context(service_workers='block', user_agent=fetch.agent, accept_downloads=False)
            try:
                context.route('**/*', serve)
                context.route_web_socket('**/*', lambda socket: socket.close())
                page = context.new_page()
                page.goto(url, wait_until='domcontentloaded', timeout=15000)
                if ready_selector:
                    page.locator(ready_selector).first.wait_for(timeout=6000)
                else:
                    page.wait_for_load_state('networkidle', timeout=8000)
                return page.content()
            finally:
                browser.close()
    except Error as error:
        raise FetchError('Manual verification required', 'Browser rendering failed or recruitment selector did not appear') from error

