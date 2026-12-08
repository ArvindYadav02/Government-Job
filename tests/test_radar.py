from pathlib import Path
import json

import fitz
import pytest
import requests

from scraper.database import connect, now, save_scan
from scraper.adapters.kharagpur import scan_projects
from scraper.exporter import build, export
from scraper.fetch import FetchError, Fetcher
from scraper.notifications import claim, notify
from scraper.parsing import categories, discover, employment_type, extract, parse_date, pdf_text
from scraper.scanning import scan

ROOT = Path(__file__).resolve().parents[1]
INSTITUTE = {'id': 'test', 'name': 'Test institute', 'domains': ['example.org'], 'urls': ['https://example.org/jobs']}
DATE = '2026-12-08T12:00:00+05:30'


def test_discovery():
    html = """<main><table><thead><tr><th>Start date</th><th>Advertisement</th><th>End date</th></tr></thead>
        <tr><td>01-Dec-2026</td><td>Advertisement for the post of Junior Assistant
        <a href="/ad.pdf">Download</a> <a href="/apply">Apply online</a></td><td>31-Dec-2026</td></tr></table>
        <a rel="next" href="?page=2">Next</a></main>"""
    items, pagination, empty = discover(html, INSTITUTE['urls'][0])
    assert len(items) == 1
    assert items[0]['url'] == 'https://example.org/ad.pdf'
    assert items[0]['application'] == 'https://example.org/apply'
    assert items[0]['deadline'] == '2026-12-31'
    assert pagination == ['https://example.org/jobs?page=2']
    assert not empty


@pytest.mark.parametrize('raw, expected', [('08.12.2026','2026-12-08'), ('8th December, 2026','2026-12-08'),
    ('Dec 8, 2026','2026-12-08'), ('31/02/2026',None)])
def test_dates(raw, expected):
    assert parse_date(raw) == expected


@pytest.mark.parametrize('title,section,expected', [
    ('Contract-based staff vacancies', '', 'Contractual'),
    ('Faculty recruitment', 'Type of appointment: fixed-term', 'Contractual'),
    ('Assistant Engineer', 'Invites applications for appointment on a REGULAR basis.', 'Permanent recruitment'),
    ('Assistant', 'Check the website on a regular basis.', None),
    ('Assistant', 'This post gives no right to claim a permanent position.', None),
    ('Permanent and contractual staff', '', None),
    ('Assistant on deputation', '', 'Deputation'),
])
def test_employment_type(title, section, expected):
    assert employment_type(title, section) == expected


def test_pdf_and_multiple_posts():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((40,40), "Advertisement No: TEST/2026/02\nLast date: 31 December 2026\n"
        "Post name: Junior Assistant\nEssential Qualifications: B.Sc. Computer Science\n"
        "Number of vacancies: 3\nPost name: Accountant\nPay Level: 6")
    data = doc.tobytes()
    doc.close()
    posts = extract('Non-teaching recruitment', '', pdf_text(data))
    assert [p['title'] for p in posts] == ['Junior Assistant','Accountant']
    assert posts[0]['evidence'] == {'qualification':[1]}
    assert posts[0]['vacancies'] == '3'
    assert posts[1]['pay_level'] == '6'
    assert posts[1]['vacancies'] is None
    assert posts[1]['deadline'] == '2026-12-31'
    assert 'Accounts and Finance' in categories('Accountant')
    assert 'Faculty' not in categories('Non-faculty positions')


def record(url='https://example.org/ad.pdf', deadline='2026-12-20', kind=None):
    posts = extract('Junior Assistant', '', ['Advertisement No: TEST/2026/02\nLast date: ' + deadline])
    return dict(url=url, title='Junior Assistant', pdf=url, hash=None, posts=posts, application=None,
                kind=kind, source=INSTITUTE['urls'][0])


def test_db_duplicate_extension_and_export(tmp_path):
    db = connect(tmp_path/'radar.sqlite')
    health = [dict(url=INSTITUTE['urls'][0], status='Successful', detail='', discovered=1)]
    save_scan(db, INSTITUTE, [record()], health, DATE)
    save_scan(db, INSTITUTE, [record()], health, DATE)
    dataset, status = build(db,[INSTITUTE])
    identifier = dataset['jobs'][0]['id']
    assert len(dataset['jobs'][0]['versions']) == 1
    save_scan(db, INSTITUTE, [record('https://example.org/alias.pdf','2026-12-25')], health, DATE)
    save_scan(db, INSTITUTE, [record('https://example.org/extension.pdf','2026-12-29','Deadline extension')], health, DATE)
    dataset, status = build(db,[INSTITUTE])
    assert len(dataset['jobs']) == 1
    assert dataset['jobs'][0]['id'] == identifier
    assert dataset['jobs'][0]['deadline'] == '2026-12-29'
    assert dataset['jobs'][0]['versions'][0]['kind'] == 'Deadline extension'
    export(tmp_path/'public',dataset,[INSTITUTE],status)
    assert (tmp_path/'public/jobs.json').is_file()
    assert status[0]['successful'] == DATE
    save_scan(db, INSTITUTE, [], [{**health[0], 'status':'Website unavailable', 'discovered':None}], DATE)
    dataset, status = build(db,[INSTITUTE])
    assert dataset['jobs'][0]['id'] == identifier
    assert status[0]['discovered'] is None and status[0]['successful'] == DATE
    assert claim(db,'example','telegram')
    assert not claim(db,'example','telegram')
    assert claim(db,'example','email')
    db.close()


SETTINGS = dict(request_interval=0,timeout=1,max_bytes=4096,max_pages=2,max_documents=2)


class Response:
    def __init__(self, status=200, body=b'', location=None):
        self.status_code = status
        self.body = body
        self.headers = {'Content-Type':'text/html'}
        if location:
            self.headers['Location'] = location

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size):
        yield self.body


@pytest.mark.parametrize('mode, expected, count', [('empty','Successful',0),('broken','Website unavailable',None),
    ('network','Website unavailable',None),('redirect','Access restricted',None),('layout','Manual verification required',None)])
def test_source_health(mode, expected, count, tmp_path, monkeypatch):
    def get(self,url,**kwargs):
        if url.endswith('robots.txt'):
            return Response(404)
        if mode == 'broken':
            return Response(404)
        if mode == 'network':
            raise requests.ConnectionError('simulated')
        if mode == 'redirect':
            return Response(302,location='https://elsewhere.example/jobs')
        return Response(body=b'<main>No current vacancies</main>' if mode=='empty' else b'<main>Unknown structure</main>')
    monkeypatch.setattr(requests.Session,'get',get)
    _, statuses = scan(INSTITUTE,SETTINGS,tmp_path)
    assert statuses[0]['status'] == expected
    assert statuses[0]['discovered'] == count


def test_robots_restriction(tmp_path, monkeypatch):
    fetcher = Fetcher(INSTITUTE['domains'],SETTINGS,tmp_path)
    monkeypatch.setattr(fetcher.session,'get',lambda url, **kw: Response(body=b'User-agent: *\nDisallow: /jobs\n'))
    with pytest.raises(FetchError, match='robots.txt'):
        fetcher.get(INSTITUTE['urls'][0])


def test_notification_claims_persist_before_delivery(tmp_path, monkeypatch):
    db = connect(tmp_path / 'radar.sqlite')
    stamp = now()
    save_scan(db, INSTITUTE, [record(deadline=stamp[:10])], [], stamp)
    dataset, _ = build(db, [INSTITUTE])
    order = []
    monkeypatch.setattr('scraper.notifications.channels', lambda: [('telegram', lambda message: order.append('send'))])
    settings = dict(notify_categories=[], reminder_days=2, daily_summary_hour_ist=24)
    for _ in range(2):
        notify(db, dataset, settings, lambda: order.append('persist'))
    assert order == ['persist', 'send', 'send']
    assert db.execute("SELECT count(*) FROM notification_history WHERE status='sent'").fetchone()[0] == 2
    db.close()


def test_generic_pdf_links_skip_admissions_and_keep_apply_document():
    html = """<main><table><tr><td>List of Shortlisted Candidates for Ph.D. Admission</td>
        <td><a href="/admission.pdf">Click</a></td></tr>
        <tr><td>Recruitment for Junior Assistant</td><td><a href="/notice.pdf">APPLY</a></td></tr></table></main>"""
    rows, _, _ = discover(html, INSTITUTE['urls'][0])
    assert [row['url'] for row in rows] == ['https://example.org/notice.pdf']
    assert rows[0]['application'] is None


def test_deadline_skips_reference_without_date():
    result = extract('Junior Assistant', 'See the last date in the official PDF.',
                     ['Application is required to be submitted online latest by 20.12.2026'])[0]
    assert result['deadline'] == '2026-12-20'


def test_structured_project_feed_groups_posts():
    data = [dict(ref_no='TEST/123', designation='Junior assistant', desg_code=code, adv_last_date='2026-12-10',
                 adv_link='https://elsewhere.example/apply', no_of_vacancy='2') for code in ('D1','D2')]

    class Feed:
        def get(self, url, accept):
            assert accept == 'application/json'
            return json.dumps(data).encode(), url, accept

        def allowed(self, url):
            return url.startswith('https://example.org/')

    items = scan_projects(Feed(), 'https://example.org/sric/list', 'https://example.org/sric/feed', 35)
    assert len(items) == 1
    assert [(p['post_code'], p['deadline'], p['vacancies']) for p in items[0]['posts']] == [
        ('D1', '2026-12-10', '2'), ('D2', '2026-12-10', '2')]
    assert items[0]['application'] is None


def test_equal_title_keeps_distinct_official_references(tmp_path):
    first = record()
    second = record('https://example.org/new.pdf')
    second['posts'][0]['advertisement_number'] = 'TEST/2026/03'
    with connect(tmp_path / 'radar.sqlite') as db:
        save_scan(db, INSTITUTE, [first, second], [], DATE)
        dataset, _ = build(db, [INSTITUTE])
        assert len(dataset['jobs']) == 2

