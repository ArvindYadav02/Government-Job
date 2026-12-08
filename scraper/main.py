import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
import subprocess

from .database import connect, now, save_scan
from .exporter import build, export
from .notifications import notify
from .scanning import scan

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description='Scan official institution recruitment listings')
    parser.add_argument('--only', nargs='+', help='Institute IDs to scan')
    parser.add_argument('--state', type=Path, default=ROOT / 'state')
    parser.add_argument('--output', type=Path, default=ROOT / 'frontend/data')
    parser.add_argument('--ocr', action='store_true')
    parser.add_argument('--render', action='store_true', help='Enable Chromium for configured JavaScript listings')
    parser.add_argument('--notify-only', action='store_true')
    parser.add_argument('--persist-alert-claims', action='store_true', help='Persist claims to the workflow state branch before sending')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    institutes = json.loads((ROOT / 'config/institutes.json').read_text(encoding='utf-8'))
    settings = json.loads((ROOT / 'config/settings.json').read_text(encoding='utf-8'))
    selected = [row for row in institutes if not args.only or row['id'] in args.only]
    if args.only and set(args.only) != {row['id'] for row in selected}:
        parser.error('Unknown institute ID')
    args.state.mkdir(parents=True, exist_ok=True)
    db = connect(args.state / 'radar.sqlite')
    try:
        if args.notify_only:
            dataset, _ = build(db, institutes)
            def persist():
                subprocess.run(['bash', 'scripts/state.sh', 'save'], cwd=ROOT, check=True)
            notify(db, dataset, settings, persist if args.persist_alert_claims else None)
            return
        with ThreadPoolExecutor(max_workers=settings['workers']) as executor:
            pending = [(row, executor.submit(scan, row, settings, args.state / 'cache', args.ocr, args.render)) for row in selected]
            for row, future in pending:
                try:
                    items, health = future.result()
                except Exception:
                    logging.exception('%s scan failed', row['name'])
                    items = []
                    health = [dict(url=url, status='Scraper configuration error', discovered=None, detail='See execution logs') for url in row['urls']]
                save_scan(db, row, items, health, now())
                for entry in health:
                    logging.info('%s | %s | %s | %s', row['name'], entry['status'], entry['discovered'], entry['url'])
        dataset, status = build(db, institutes)
        export(args.output, dataset, institutes, status)
        logging.info('Exported %s posts and %s notices', len(dataset['jobs']), len(dataset['notices']))
    finally:
        db.close()


if __name__ == '__main__':
    main()

