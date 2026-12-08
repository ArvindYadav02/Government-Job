import re
from datetime import datetime
from urllib.parse import urljoin, urlsplit

import fitz
from bs4 import BeautifulSoup

DATE = r'\b(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{1,2}(?:st|nd|rd|th)?[- ]+[A-Za-z]{3,9}[- ,]+\d{4}|[A-Za-z]{3,9} \d{1,2}, \d{4}|\d{4}-\d\d-\d\d)\b'
ROLE = r'(?:advertisement|advt\.?|vacanc(?:y|ies)|recruitment|positions?|post of|walk.in|corrigendum|addendum|deadline extension|cancellation|shortlisted|interview schedule|examination schedule)'
NOTICE = {
    'Recruitment cancellation': r'\bcancell?ation\b|\brecruitment (?:is |has been )?cancelled\b',
    'Deadline extension': r'\bextension\b.{0,90}\b(?:deadline|last date|applications?|submission)\b|\b(?:deadline|last date)\b.{0,90}\bextend(?:ed|s)\b',
    'Additional vacancy': r'\badditional vacanc(?:y|ies)\b',
    'Eligibility modification': r'\b(?:revised|modified) (?:eligibility|qualification)',
    'Corrigendum': r'\bcorrigendum\b|\baddendum\b',
    'Examination scheduled': r'\b(?:examination|written test) (?:date|schedule)\b',
    'Interview scheduled': r'\binterview (?:date|schedule)\b',
}
RULES = {
    'Non-teaching': r'non[- ](?:teaching|faculty|academic)',
    'Administrative': r'administrat|registrar|superintendent|office assistant|junior assistant|senior assistant',
    'Technical': r'technical|technician|engineer',
    'Accounts and Finance': r'\baccounts?\b|accountant|financ|audit',
    'Computer and IT': r'\bcomputer\b|programmer|system administrator|information technology',
    'Faculty': r'(?<!non-)(?<!non )\bfaculty\b|\bprofessor\b',
    'Research': r'research|postdoctoral|\b[JS]RF\b',
    'Project Staff': r'\bproject\b',
    'Library': r'librar',
    'Medical': r'medical|nurse|physician',
    'Sports': r'sports|coach',
    'Contractual': r'contractual|on contract|temporary',
    'Deputation': r'deputation',
    'Permanent recruitment': r'permanent|regular basis',
}
CLEAN = re.compile(r'\s+')
AD_NUMBER = r'\b(?:advt\.?|advertisement)\s*(?:no\.?|number|#)\s*[:. -]*([A-Z0-9][A-Z0-9_()/.-]{2,60})'


def clean(value):
    return CLEAN.sub(' ', value).strip()


def parse_date(value):
    for match in re.finditer(DATE, value, re.I):
        raw = re.sub(r'(?<=\d)(st|nd|rd|th)\b', '', match[0], flags=re.I)
        candidates = (raw, re.sub(r'[-/,.\s]+', ' ', raw).strip())
        for candidate in candidates:
            for pattern in ('%Y-%m-%d', '%d %m %Y', '%d %b %Y', '%d %B %Y', '%b %d %Y', '%B %d %Y'):
                try:
                    return datetime.strptime(candidate, pattern).date().isoformat()
                except ValueError:
                    continue
    return None


def field(pattern, text):
    match = re.search(pattern, text, re.I | re.M)
    return clean(match[1])[:600] if match else None


def notice_type(title):
    return next((name for name, pattern in NOTICE.items() if re.search(pattern, title, re.I)), None)


def categories(title):
    return [name for name, pattern in RULES.items() if re.search(pattern, title, re.I)]


def employment_type(title, section=''):
    terms = re.findall(r'^\s*(?:employment type|type of appointment|nature of (?:the )?(?:post|appointment|employment))\s*[:–-]\s*([^\n]+)', section, re.I | re.M)
    appointment_terms = r'\b(?:for appointment|(?:to be|will be) filled|invites applications for appointment)\s+on\s+(?:a\s+)?(regular basis|permanent basis|contract(?:ual)? basis|fixed[- ]term basis)\b'
    terms.extend(re.findall(appointment_terms, clean(section), re.I))
    evidence = ' '.join([title, *terms])
    permanent = re.search(r'\b(?:permanent(?: basis| positions?| posts?)?|regular basis)\b', evidence, re.I)
    contract = re.search(r'\b(?:contractual|contract[- ]based|(?:on|under) (?:a )?contract\b|contract basis|fixed[- ]term|temporary)\b', evidence, re.I)
    deputation = re.search(r'\bdeputation\b', evidence, re.I)
    matches = [name for name, match in [('Permanent recruitment', permanent), ('Contractual', contract), ('Deputation', deputation)] if match]
    return matches[0] if len(matches) == 1 else None


def discover(html, url, selector='main, article, #content, .main-content'):
    soup = BeautifulSoup(html, 'html.parser')
    nodes = soup.select(selector) if selector else []
    root = nodes[0] if nodes else soup
    for node in root.select('nav, footer, header, [role=navigation], script, style, noscript'):
        node.decompose()
    items, pages = {}, set()
    for row in root.select('tr, li, p, h2, h3, h4, h5, .views-row, .card, a[href]'):
        if row.name == 'a' and row.find_parent(['tr', 'li', 'p', 'h2', 'h3', 'h4', 'h5']):
            continue
        links = [row] if row.name == 'a' else row.select('a[href]')
        if not links:
            continue
        context = clean(row.get_text(' ', strip=True))
        application = next((urljoin(url, a['href']) for a in links if not re.search(r'\.pdf(?:$|[?#])', a['href'], re.I) and re.search(r'\bapply\b|\bapplication link\b', a.get_text(' ', strip=True), re.I)), None)
        cells = row.find_all('td', recursive=False) if row.name == 'tr' else []
        table = row.find_parent('table') if cells else None
        headers = table.select('thead th') if table else []
        if table and not headers:
            headers = table.select('tr:first-child th')
        dates = {}
        if len(headers) == len(cells):
            for header, cell in zip(headers, cells):
                key = clean(header.get_text(' ', strip=True)).lower()
                if key in ('end date', 'last date', 'closing date', 'deadline', 'application deadline'):
                    dates['deadline'] = parse_date(cell.get_text(' ', strip=True))
                elif key in ('start date', 'opening date', 'application start date'):
                    dates['start'] = parse_date(cell.get_text(' ', strip=True))
                elif key in ('advertisement date', 'published date', 'publication date', 'posted on'):
                    dates['published'] = parse_date(cell.get_text(' ', strip=True))
        for a in links:
            label = clean(a.get_text(' ', strip=True))
            link = urljoin(url, a['href'])
            if 'next' in a.get('rel', []) or re.fullmatch(r'next(?: page)?[ »›]*|[»›]', label, re.I):
                pages.add(link)
                continue
            if link == application or urlsplit(link).fragment and link.split('#')[0] == url.split('#')[0]:
                continue
            file_hint = re.search(r'\.pdf(?:$|[?#])|show(?:Advertisement|Notification)File|showAdvertisementDetails|/files/download/', link, re.I)
            if not re.search(ROLE + r'|fellow|postdoctoral|project associate|tempJobExternalDetails', label + ' ' + context + ' ' + link, re.I) and not file_hint:
                continue
            label_is_generic = re.match(r'^(?:click|download|view|details|read more|advertisement|advt)[ .]*(?:here|pdf|link|for (?:advt|advertisement))?[ .]*$', label, re.I)
            description = context if label_is_generic else label
            if re.search(r'privacy policy|recruitment rules|recruitment policy|question paper|syllabus|instructions for candidates|application form|list of (?:shortlisted |selected |eligible |ineligible )?candidates|results?\b|\badmission\b|convocation|gold medalist|statutes|brochure|pre.registration|issuance of noc', description, re.I) and not notice_type(description):
                continue
            descriptive = len(label) >= 18 and not label_is_generic and not re.match(r'click here|(?:detailed )?advertisement pdf link', label, re.I)
            title = label if descriptive else context
            if row.name == 'a' and not descriptive and row.parent:
                nearby = clean(row.parent.get_text(' ', strip=True))
                if len(nearby) <= 350:
                    title = nearby
            title = re.sub(r'^(?:\d{1,3}\s+|[•▪]\s*)|\s+(?:click|view|download|details)\s*$', '', title, flags=re.I)
            if len(title) < 12 or len(title) > 650:
                continue
            if not file_hint and not descriptive and not re.search(ROLE, title, re.I):
                continue
            items.setdefault(link, dict(url=link, title=title[:330], context=context[:1200], application=application, **dates))
    empty = bool(re.search(r'\bno (?:current |active )?(?:vacanc(?:y|ies)|openings|advertisements)\b', root.get_text(' ', strip=True), re.I))
    return list(items.values()), sorted(pages), empty


def pdf_text(payload, ocr=False):
    with fitz.open(stream=payload, filetype='pdf') as document:
        pages = []
        for page in document.pages(0, min(len(document), 35)):
            value = page.get_text(sort=True)
            if ocr and len(value.strip()) < 25:
                try:
                    value = page.get_text(textpage=page.get_textpage_ocr(language='eng', dpi=150, full=True))
                except (RuntimeError, ValueError):
                    pass
            pages.append(value)
    return pages


def extract(title, context, pages):
    text = '\n'.join(pages)
    combined = title + '\n' + context + '\n' + text
    def dated(pattern):
        for match in re.finditer(pattern + r'[ \t]*[:–-]?[ \t]*([^\n]{1,130})', combined, re.I):
            date = parse_date(match[1])
            if date:
                return date
        return None

    headings = list(re.finditer(r'^\s*(?:name of (?:the )?post|post name|designation)\s*[:–-]\s*([^\n]{3,105})', text, re.I | re.M))
    sections = [(clean(m[1]), text[m.end():headings[i + 1].start() if i + 1 < len(headings) else len(text)])
                for i, m in enumerate(headings)]
    if not sections:
        named = field(r'(?:for (?:the )?(?:posts?|positions?) of|recruitment (?:to|for) the post of)\s+(.{3,115}?)(?=\s+(?:against (?:advt|advertisement)|in the department|at IIT|on (?:a )?contract)|\s*\(No\.|\s*\[Last Date|$)', title)
        sections = [(named or title, text)]
    result = []
    for name, section in sections:
        qualification = field(r'^\s*(?:essential (?:educational )?qualifications?|educational qualifications?|qualifications?)\s*[:–-]\s*([^\n]+)', section)
        evidence = {}
        if qualification:
            evidence['qualification'] = [i for i, p in enumerate(pages, 1) if qualification in clean(p)]
        result.append(dict(
            title=name, categories=categories(name + ' ' + title),
            advertisement_number=field(AD_NUMBER, combined),
            published=dated(r'\b(?:published on|posted on|uploaded on|dated|date of advertisement)\b') or
                (parse_date(field(r'^\s*date\s*:\s*([^\n]+)', text[:900]) or '') if text else None),
            deadline=dated(r'\bextended (?:up )?to\b(?![^\n]{0,85}hard cop(?:y|ies))') or
                dated(r'\b(?:last date|closing date|(?:submit(?:ted)? )?online latest by|application deadline)\b(?![^\n]{0,85}hard cop(?:y|ies))'),
            hard_copy=dated(r'\b(?:last date|deadline)[^\n]{0,75}hard cop(?:y|ies)\b'),
            exam=dated(r'\b(?:examination|written test) (?:date|schedule)\b'),
            interview=dated(r'\binterview (?:date|schedule)\b'),
            start=dated(r'\b(?:opening date|application start(?:ing)? date)\b'),
            qualification=qualification,
            desirable=field(r'^\s*desirable (?:qualifications?|experience)\s*[:–-]\s*([^\n]+)', section),
            experience=field(r'^\s*(?:essential )?experience\s*[:–-]\s*([^\n]+)', section),
            age=field(r'(?:upper age limit|maximum age(?: limit)?|age limit)\s*[:–-]?\s*(\d{2})\b', section),
            pay_level=field(r'\b(?:pay (?:matrix )?level|level)\s*[-– :]*(\d{1,2}[A-Z]?)\b', section),
            salary=field(r'((?:₹|Rs\.?|INR)\s*[\d,]+\s*[-–]\s*[\d,]+)', section),
            vacancies=field(r'^\s*(?:total vacancies|number of (?:vacancies|posts)|no\.? of (?:vacancies|posts))\s*[:–-]\s*(\d{1,4})\b', section),
            fee=field(r'(?:application|recruitment) fee\s*[:–-]\s*([^\n]+)', text),
            reservation=field(r'^\s*reservation\s*[:–-]\s*([^\n]+)', section),
            instructions=field(r'^\s*(?:application instructions|how to apply)\s*[:–-]\s*([^\n]+)', text),
            employment=employment_type(name + ' ' + title, section),
            evidence=evidence, confidence='Partial extraction' if text.strip() else 'Verification required',
        ))
    return result

