import hashlib
from itertools import zip_longest
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .adapters.kharagpur import scan_projects
from .fetch import Fetcher, FetchError, canonical
from .parsing import discover, extract, notice_type, pdf_text
from .render import render_listing


def scan(institute, settings, cache, ocr=False, render=False):
    fetch = Fetcher(institute['domains'], settings, cache / institute['id'])
    results, health = {}, []
    for source in institute['urls']:
        feeds = institute.get('project_feeds', {})
        if source in feeds:
            try:
                entries = scan_projects(fetch, source, feeds[source], settings['max_documents'])
                results.update((entry['url'], entry) for entry in entries)
                health.append(dict(url=source, status='Successful', discovered=len(entries), detail='Official project feed'))
            except FetchError as error:
                health.append(dict(url=source, status=error.status, discovered=None, detail=str(error)))
            continue
        queue = [source]
        seen, candidates, errors = set(), {}, []
        explicit_empty = False
        while queue and len(seen) < settings['max_pages']:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                raw, final, mime = fetch.get(url)
                if raw.startswith(b'%PDF'):
                    candidates[final] = dict(url=final, title='Recruitment advertisement', context='')
                    continue
                items, pages, empty = discover(raw, final, institute.get('selector', ''))
                if render and not items and not empty and source in institute.get('render_urls', []):
                    ready = institute.get('render_ready_selectors', {}).get(source)
                    raw = render_listing(fetch, final, raw, mime, ready)
                    items, pages, empty = discover(raw, final, institute.get('selector', ''))
                explicit_empty = explicit_empty or empty
                candidates.update((canonical(x['url']), x) for x in items if fetch.allowed(x['url']))
                queue.extend(p for p in pages if p not in seen and fetch.allowed(p))
            except FetchError as error:
                errors.append((error.status, str(error)))
        fresh = 0
        advertisements, notices = [], []
        for candidate in candidates.items():
            (notices if notice_type(candidate[1]['title']) else advertisements).append(candidate)
        documents = [entry for pair in zip_longest(advertisements, notices) for entry in pair if entry is not None]
        for url, item in documents[:settings['max_documents']]:
            if url in results:
                fresh += 1
                continue
            if url in seen and item['title'] != 'Recruitment advertisement':
                continue
            if re.fullmatch(r'(?:staff |non.teaching |faculty |project )?(?:recruitment|positions?|jobs|current openings)', item['title'], re.I):
                continue
            try:
                raw, final, content_type = fetch.get(url)
            except FetchError as error:
                errors.append((error.status, str(error)))
                continue
            pages, pdf, content_hash = [], None, None
            if raw.startswith(b'%PDF'):
                pdf = final
                content_hash = hashlib.sha256(raw).hexdigest()
                try:
                    pages = pdf_text(raw, ocr)
                except (RuntimeError, ValueError):
                    errors.append(('Manual verification required', 'Unreadable PDF'))
            elif 'html' in content_type or b'<html' in raw[:2000].lower() or b'<!doctype' in raw[:500].lower():
                soup = BeautifulSoup(raw, 'html.parser')
                links, _, _ = discover(raw, final, institute.get('selector', ''))
                likely = [x for x in links if fetch.allowed(x['url']) and re.search(r'\.pdf(?:$|[?#])|showAdvertisement', x['url'], re.I)
                          and not notice_type(x['title'])]
                if len(likely) == 1 and not notice_type(item['title']):
                    try:
                        document, pdf_url, _ = fetch.get(likely[0]['url'])
                        if document.startswith(b'%PDF'):
                            pdf = pdf_url
                            content_hash = hashlib.sha256(document).hexdigest()
                            pages = pdf_text(document, ocr)
                    except (FetchError, RuntimeError, ValueError):
                        errors.append(('Manual verification required', 'Linked PDF could not be analysed'))
                root = soup.select_one('main, article, #content') or soup.body or soup
                for node in root.select('nav, footer, script, style'):
                    node.decompose()
                body = root.get_text('\n', strip=True)[:24000]
                if not pdf and not (notice_type(item['title']) or re.search(r'last date|essential qualification|invites? (?:online )?applications', body, re.I)):
                    continue
            else:
                continue
            context = item['context'] + ('\n' + body if not pdf else '')
            if pdf and not notice_type(item['title']):
                listing = item['title'] + ' ' + item['context']
                document_text = ' '.join(' '.join(pages[:3]).split())
                listing_signal = re.search(r'advertisement|advt\.?|vacanc(?:y|ies)|recruitment|position|post of|walk.in|fellow|associate|assistant|operator|registrar|superintendent|technician|accountant|engineer|librar', listing, re.I)
                document_signal = re.search(r'invit(?:es?|ed|ing)\b.{0,100}\bapplications?\b|applications?\s+(?:are\s+)?invited|advertisement\s+(?:no|number)|recruitment (?:to|for) the post', document_text, re.I)
                disqualified = re.search(r'\b(?:list of (?:shortlisted |selected |eligible |ineligible )?candidates|answer key|call letter|result of)\b', listing, re.I)
                if disqualified or not (listing_signal or document_signal):
                    continue
            posts = extract(item['title'], context, pages)
            for post in posts:
                post['deadline'] = post['deadline'] or item.get('deadline')
                post['start'] = post['start'] or item.get('start')
                post['published'] = post['published'] or item.get('published')
            application = item.get('application')
            if not application:
                urls = re.findall(r'https://[^\s<>]+', '\n'.join(pages))
                application = next((x.rstrip('.,);') for x in urls if re.search(r'recruit|career|apply|/login', x, re.I) and fetch.allowed(x.rstrip('.,);'))), None)
            results[url] = dict(
                url=final, title=item['title'], pdf=pdf, hash=content_hash, posts=posts,
                application=application if application and fetch.allowed(application) else None,
                kind=notice_type(item['title']), source=source,
            )
            fresh += 1
        if fresh or explicit_empty:
            status = 'Successful' if not errors else 'Manual verification required'
        elif errors and not candidates:
            status = errors[0][0]
        else:
            status = 'Manual verification required'
        health.append(dict(url=source, status=status, discovered=fresh if fresh or explicit_empty and not errors else None,
                           detail='; '.join(dict.fromkeys(message for _, message in errors))[:500]
                           or ('No recognisable advertisements or explicit empty state' if not fresh and not explicit_empty else '')))
    fetch.session.close()
    return list(results.values()), health

