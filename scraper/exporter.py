import json
import os

from .database import encode, normalized


def build(db, institutes):
    ads, notices, jobs, status = {}, [], [], []
    numbers = {}
    for row in db.execute('SELECT * FROM advertisements ORDER BY first_seen DESC,id'):
        record = json.loads(row['record'])
        versions = [dict(x) for x in db.execute('SELECT sequence,stamp,kind FROM versions WHERE advertisement=? ORDER BY sequence DESC', (row['id'],))]
        base = dict(ad_id=row['id'], institute=row['institute'], advertisement=record['title'],
                    pdf=record['pdf'], url=record['url'], application=record['application'], verified=row['verified'],
                    first_seen=row['first_seen'], versions=versions)
        ads[row['id']] = base
        if record['kind']:
            first = record['posts'][0]
            notices.append({**base, **first, 'title': record['title'], 'kind': record['kind'], 'target': record.get('target')})
        elif row['number']:
            numbers.setdefault((row['institute'], row['number']), []).append(row['id'])
    by_target = {}
    for notice in notices:
        if not notice['target'] and notice['advertisement_number']:
            matches = numbers.get((notice['institute'], normalized(notice['advertisement_number'])), [])
            if len(matches) == 1:
                notice['target'] = matches[0]
        if notice['target']:
            by_target.setdefault(notice['target'], []).append(notice)
    for row in db.execute('SELECT * FROM posts WHERE retired=0 ORDER BY id'):
        base = ads[row['advertisement']]
        job = {**base, **json.loads(row['record']), 'id': row['id']}
        updates = by_target.get(job['ad_id'], [])
        job['updates'] = [update['ad_id'] for update in updates]
        job['cancelled'] = any(u['kind'] == 'Recruitment cancellation' for u in updates)
        extensions = [u['deadline'] for u in updates if u['kind'] == 'Deadline extension' and u['deadline']]
        if extensions and job['deadline'] and max(extensions) > job['deadline']:
            job['original_deadline'] = job['deadline']
            job['deadline'] = max(extensions)
        jobs.append(job)
    for institute in institutes:
        sources = [dict(x) for x in db.execute('SELECT * FROM sources WHERE institute=? ORDER BY url', (institute['id'],))
                   if x['url'] in institute['urls']]
        statuses = {s['status'] for s in sources}
        first = next(iter(statuses)) if len(statuses) == 1 else 'Manual verification required'
        status.append(dict(id=institute['id'], status=first, sources=sources,
                           successful=max((s['successful'] for s in sources if s['successful']), default=None),
                           detail='' if sources else 'Automated scan pending',
                           discovered=sum(s['discovered'] for s in sources) if sources and all(s['discovered'] is not None for s in sources) else None))
    return dict(updated_at=max((s['successful'] for s in status if s['successful']), default=None), jobs=jobs, notices=notices), status


def export(output, dataset, institutes, status):
    output.mkdir(parents=True, exist_ok=True)
    for name, value in [('jobs', dataset), ('institutes', institutes), ('status', status)]:
        destination = output / (name + '.json')
        temporary = destination.with_suffix('.tmp')
        temporary.write_text(encode(value) + '\n', encoding='utf-8')
        os.replace(temporary, destination)

