import json
import re
from urllib.parse import urlencode, urljoin

from ..fetch import FetchError
from ..parsing import categories, clean, extract, parse_date


def scan_projects(fetch, source, endpoint, limit):
    raw, _, content_type = fetch.get(endpoint, accept='application/json')
    try:
        try:
            entries = json.loads(raw)
        except UnicodeDecodeError:
            if 'charset=iso-8859-1' not in content_type.lower():
                raise
            entries = json.loads(raw.decode('windows-1252', errors='replace'))
        if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
            raise ValueError('Expected a list of project records')
    except (UnicodeError, ValueError) as error:
        raise FetchError('Manual verification required', 'The official project feed did not return a recruitment list') from error

    records = {}
    for entry in entries[:limit]:
        def get(key):
            value = entry.get(key)
            return clean(str(value))[:900] if isinstance(value, (str, int)) and not isinstance(value, bool) and clean(str(value)) else None

        number, designation = get('ref_no'), get('designation')
        if not number or not designation:
            continue
        url = urljoin(source, 'tempJobExternalDetails.htm?' + urlencode({'ref_no': number}))
        application = get('adv_link')
        age, count = get('age_limit'), get('no_of_vacancy')
        post = extract(designation, '', [])[0]
        post.update(
            post_code=get('desg_code'),
            advertisement_number=number,
            published=parse_date(get('ref_date') or ''),
            deadline=parse_date(get('adv_last_date') or get('last_date') or ''),
            interview=parse_date(get('walking_interview_date') or ''),
            salary=get('consolidated_amount'),
            qualification=get('essential_qualification'),
            desirable=get('desiarable_criteria'),
            age=age if age and re.fullmatch(r'\d{2}', age) else None,
            vacancies=count if count and re.fullmatch(r'\d{1,4}', count) else None,
            fee=get('application_fee'),
            confidence='Official structured listing',
            categories=categories(designation + ' project staff'),
            evidence={'qualification': []},
        )
        record = records.setdefault(number, dict(url=url, title=designation, pdf=None, hash=None, posts=[],
                                                  application=application if application and fetch.allowed(application) else None,
                                                  kind=None, source=source))
        record['posts'].append(post)
    if entries and not records:
        raise FetchError('Manual verification required', 'Official project records have an unfamiliar structure')
    return list(records.values())

