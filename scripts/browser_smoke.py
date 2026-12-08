"""Exercise the static site in Chromium using the current public export."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--channel', default=None)
    opts = parser.parse_args()
    frontend = Path(__file__).resolve().parents[1] / 'frontend'
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(frontend)))
    Thread(target=server.serve_forever, daemon=True).start()
    root = f'http://127.0.0.1:{server.server_port}/'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=opts.channel)
            page = browser.new_page(viewport={'width':1440, 'height':900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            for name in ('index','jobs','institutes','eligibility','saved','calendar','status','settings'):
                page.goto(root + name + '.html')
                page.locator('main:not([aria-busy]) h1').wait_for()
                assert 'unavailable' not in page.locator('h1').inner_text().lower()
            page.goto(root + 'jobs.html')
            page.get_by_role('button', name='☆ Save', exact=True).first.click()
            page.goto(root + 'saved.html')
            page.get_by_label('Application status').first.select_option('Applied')
            page.reload()
            assert page.get_by_label('Application status').first.input_value() == 'Applied'
            page.goto(root + 'jobs.html')
            page.get_by_label('Search', exact=True).fill('xx-no-vacancy-xx')
            assert '0 matching listings' in page.locator('main').inner_text()
            page.get_by_label('Search', exact=True).fill('')
            for job_type in ('Permanent', 'Contract-based'):
                page.get_by_label('Job type', exact=True).select_option(job_type)
                cards = page.locator('.card').all_text_contents()
                assert cards and all('Job type · '+job_type in card for card in cards)
            page.get_by_label('Job type', exact=True).select_option('')
            page.get_by_label('View', exact=True).select_option('Table')
            assert page.get_by_role('table').is_visible()
            page.goto(root + 'jobs.html?type=NIT')
            assert page.get_by_label('Institution type', exact=True).input_value() == 'NIT'
            nit_names = page.locator('.card > p.meta:first-of-type').all_text_contents()
            assert nit_names
            for name in nit_names:
                assert name.startswith('NIT'), name
            page.goto(root + 'institutes.html')
            for group in ('Central University', 'State University', 'NIT', 'IIIT'):
                assert page.get_by_role('heading', name=group, exact=True).is_visible()
            page.set_viewport_size({'width':390, 'height':844})
            page.goto(root + 'index.html')
            page.get_by_role('button', name='Menu').click()
            assert page.get_by_role('navigation').is_visible()
            page.keyboard.press('Escape')
            assert not page.get_by_role('navigation').is_visible()
            assert page.evaluate('document.documentElement.scrollWidth === innerWidth')
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()

