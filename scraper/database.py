import hashlib
import json
import re
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')


def now():
    return datetime.now(IST).isoformat(timespec='seconds')


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def stable(*parts):
    return hashlib.sha256('\0'.join(parts).encode()).hexdigest()[:24]


def normalized(value):
    return re.sub(r'\W+', '', value.casefold())


def post_identity(post):
    return normalized(post.get('post_code') or post['title'])


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS institutes(id TEXT PRIMARY KEY, name TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS sources(url TEXT PRIMARY KEY, institute TEXT REFERENCES institutes(id),
      status TEXT, detail TEXT, discovered INTEGER, checked TEXT, successful TEXT);
    CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, source TEXT REFERENCES sources(url),
      status TEXT, detail TEXT, discovered INTEGER, checked TEXT);
    CREATE TABLE IF NOT EXISTS advertisements(id TEXT PRIMARY KEY, institute TEXT REFERENCES institutes(id),
      number TEXT, url TEXT, digest TEXT, title_key TEXT, record TEXT, first_seen TEXT, verified TEXT);
    CREATE INDEX IF NOT EXISTS advertisement_identity ON advertisements(institute, number, url, digest, title_key);
    CREATE TABLE IF NOT EXISTS advertisement_urls(institute TEXT REFERENCES institutes(id), url TEXT,
      advertisement TEXT REFERENCES advertisements(id), PRIMARY KEY(institute,url));
    CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY, advertisement TEXT REFERENCES advertisements(id),
      record TEXT, retired INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS posts_advertisement ON posts(advertisement);
    CREATE TABLE IF NOT EXISTS versions(advertisement TEXT REFERENCES advertisements(id), sequence INTEGER,
      stamp TEXT, kind TEXT, record TEXT, PRIMARY KEY(advertisement, sequence));
    CREATE TABLE IF NOT EXISTS deadlines(post TEXT REFERENCES posts(id), kind TEXT, date TEXT,
      PRIMARY KEY(post,kind));
    CREATE INDEX IF NOT EXISTS deadlines_date ON deadlines(date);
    CREATE TABLE IF NOT EXISTS notification_history(event TEXT, channel TEXT, claimed TEXT,
      status TEXT, PRIMARY KEY(event, channel));
    """)
    return db


def classify_change(old, new):
    keys = ('deadline', 'vacancies', 'qualification', 'age', 'experience')
    before = {post_identity(post): post for post in old['posts']}
    if before and any(post_identity(post) not in before for post in new['posts']) and len(new['posts']) > len(old['posts']):
        return 'Additional vacancy'
    for post in new['posts']:
        previous = before.get(post_identity(post))
        if not previous:
            continue
        if previous.get('deadline') and post.get('deadline') and post['deadline'] > previous['deadline']:
            return 'Deadline extension'
        if previous.get('vacancies') and post.get('vacancies') and int(post['vacancies']) > int(previous['vacancies']):
            return 'Additional vacancy'
        if any(previous.get(k) and post.get(k) and previous[k] != post[k] for k in keys[2:]):
            return 'Eligibility modification'
    return 'Advertisement updated'


def upsert(db, institute, item, stamp):
    number = next((p['advertisement_number'] for p in item['posts'] if p['advertisement_number']), None)
    number_key = normalized(number) if number else None
    url = item['url']
    title_key = normalized(item['title'])
    url_match = db.execute('SELECT advertisement FROM advertisement_urls WHERE institute=? AND url=?', (institute, url)).fetchone()
    candidates = db.execute('SELECT * FROM advertisements WHERE institute=? AND (number=? OR digest=? OR title_key=? OR url=?)',
                            (institute, number_key, item['hash'], title_key, url)).fetchall()
    previous, target = None, None
    if url_match:
        previous = db.execute('SELECT * FROM advertisements WHERE id=?', (url_match[0],)).fetchone()
    for candidate in candidates:
        record = json.loads(candidate['record'])
        if item['kind'] and not record['kind'] and number_key and candidate['number'] == number_key:
            target = candidate['id']
        elif not previous and item['kind'] == record['kind'] and (
            item['hash'] and item['hash'] == candidate['digest'] or
            not item['kind'] and number_key and number_key == candidate['number'] or
            not item['kind'] and not number_key and not candidate['number'] and not item['hash'] and
            not candidate['digest'] and title_key == candidate['title_key']
        ):
            previous = candidate
    identifier = previous['id'] if previous else stable(institute, url)
    item['target'] = target or (json.loads(previous['record']).get('target') if previous else None)
    old = json.loads(previous['record']) if previous else None
    # An alternate listing of the same PDF keeps the established source and fills in missing links.
    if old and old['url'] != url and old.get('hash') and old['hash'] == item['hash']:
        item = {**old, 'application': old.get('application') or item.get('application')}
    elif old and not item['kind'] and old['url'] != url:
        old_publication = max((post['published'] or '' for post in old['posts']), default='')
        new_publication = max((post['published'] or '' for post in item['posts']), default='')
        if (old.get('pdf') and not item.get('pdf') or old_publication > new_publication or
                old_publication == new_publication and old.get('hash') and item.get('hash')):
            item = {**old, 'application': old.get('application') or item.get('application')}
    signature = encode(item)
    db.execute("""INSERT INTO advertisements VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET number=COALESCE(excluded.number,number),url=excluded.url,
        digest=excluded.digest,title_key=excluded.title_key,record=excluded.record,verified=excluded.verified""",
               (identifier, institute, number_key, item['url'], item['hash'], normalized(item['title']), signature,
                previous['first_seen'] if previous else stamp, stamp))
    db.execute('INSERT OR REPLACE INTO advertisement_urls VALUES(?,?,?)', (institute, url, identifier))
    if not old or old != item:
        kind = item['kind'] or (classify_change(old, item) if old else 'New advertisement')
        sequence = db.execute('SELECT COALESCE(MAX(sequence),0)+1 FROM versions WHERE advertisement=?', (identifier,)).fetchone()[0]
        db.execute('INSERT INTO versions VALUES(?,?,?,?,?)', (identifier, sequence, stamp, kind, signature))
    if item['kind']:
        return
    db.execute('UPDATE posts SET retired=1 WHERE advertisement=?', (identifier,))
    for post in item['posts']:
        key = stable(identifier, post_identity(post))
        db.execute("""INSERT INTO posts VALUES(?,?,?,0) ON CONFLICT(id)
                   DO UPDATE SET record=excluded.record, retired=0""", (key, identifier, encode(post)))
        db.execute('DELETE FROM deadlines WHERE post=?', (key,))
        db.executemany('INSERT INTO deadlines VALUES(?,?,?)', [(key, k, post[k]) for k in ('deadline', 'hard_copy', 'exam', 'interview') if post.get(k)])


def save_scan(db, institute, items, health, stamp):
    with db:
        db.execute('INSERT OR IGNORE INTO institutes VALUES(?,?)', (institute['id'], institute['name']))
        for result in health:
            status = result['status']
            values = (result['url'], institute['id'], status, result['detail'], result['discovered'], stamp,
                      stamp if status == 'Successful' else None)
            db.execute("""INSERT INTO sources VALUES(?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET
                status=excluded.status,detail=excluded.detail,discovered=excluded.discovered,
                checked=excluded.checked,successful=COALESCE(excluded.successful, successful)""", values)
            db.execute('INSERT INTO scans(source,status,detail,discovered,checked) VALUES(?,?,?,?,?)',
                       (result['url'], status, result['detail'], result['discovered'], stamp))
        for item in sorted(items, key=lambda entry: bool(entry['kind'])):
            upsert(db, institute['id'], item, stamp)

