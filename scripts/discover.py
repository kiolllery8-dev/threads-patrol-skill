"""Capture rendered Threads pages with a logged-in Agent Browser session."""

import argparse
import asyncio
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit


SNAPSHOT = """({
  url: location.href, text: document.body?.innerText || '',
  times: [...document.querySelectorAll('time')].map(t => ({
    time: t.dateTime, url: t.closest('a')?.href || null
  }))
})"""
RECENT = """(() => {
  const tab = [...document.querySelectorAll('a,[role=tab]')].find(el =>
    el.getClientRects().length && /^(最近|Recent|Latest)$/i.test(el.innerText.trim()));
  if (!tab) return null;
  tab.click();
  return tab.innerText.trim();
})()"""
SCROLL = """(() => {
  let el = [...document.querySelectorAll('time')].at(-1);
  while (el && !(el.scrollHeight > el.clientHeight && /auto|scroll/.test(getComputedStyle(el).overflowY))) {
    el = el.parentElement;
  }
  (el || document.scrollingElement).scrollBy(0, Math.round(innerHeight * 0.9));
  return true;
})()"""
STOP = re.compile(r"try again later|temporarily restricted|confirm you are human|log in to threads|we removed your comment|請稍後再試|暫時受到限制|登入 Threads", re.I)
SITE = {"threads.net", "www.threads.net", "threads.com", "www.threads.com"}


class Discovery:
    def __init__(self, options):
        self.options = options
        self.output = options.output
        self.labels = {side: f"{self.output.stem}-{side}" for side in ('home', 'search')}
        self.opened = []
        self.active = None
        self.lock = asyncio.Lock()
        self.state = dict(started_epoch=time.time(), home=[], search=[], targets={}, errors=[])

    def save(self):
        temporary = self.output.with_suffix(self.output.suffix + '.stage')
        temporary.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.output)

    async def cli(self, *args):
        process = await asyncio.create_subprocess_exec(
            self.options.agent_browser, '--session', self.options.session, '--json',
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), 25)
        except (TimeoutError, asyncio.CancelledError):
            if process.returncode is None:
                process.kill()
                await process.wait()
            raise
        reply = json.loads(stdout or b'{}')
        if process.returncode or not reply.get('success'):
            raise RuntimeError(str(reply.get('error') or stderr.decode(errors='replace'))[:300])
        return reply['data']

    async def evaluate(self, side, code):
        async with self.lock:
            if side != self.active:
                await self.cli('tab', self.labels[side])
                self.active = side
            return (await self.cli('eval', code))['result']

    async def navigate(self, side, path):
        destination = self.options.origin + path
        await self.evaluate(side, f"(setTimeout(() => location.assign({json.dumps(destination)}), 25), true)")
        expected = urlsplit(destination)
        for _ in range(24):
            await asyncio.sleep(0.4)
            info = await self.evaluate(side, "({url: location.href, ready: document.readyState})")
            actual = urlsplit(info['url'])
            if actual.hostname in SITE and actual.path == expected.path and parse_qs(actual.query).get('q') == parse_qs(expected.query).get('q') and info['ready'] != 'loading':
                return
        raise RuntimeError('Threads did not reach the requested page. Check the logged-in browser.')

    async def collect(self, side, out, limit):
        seen = set()
        stale = 0
        for step in range(limit + 1):
            snapshot = await self.evaluate(side, SNAPSHOT)
            url = urlsplit(snapshot['url'])
            if url.hostname not in SITE or '/login' in url.path or STOP.search(snapshot['text']):
                raise RuntimeError('Threads page requires login, moderation or platform review')
            if side == 'search' and parse_qs(url.query).get('filter') != ['recent']:
                raise RuntimeError('Recent search URL was not confirmed')
            links = {(row['url'].split('?')[0].rstrip('/')).rsplit('/', 1)[-1]
                     for row in snapshot['times'] if '/post/' in (row.get('url') or '')}
            new = links - seen
            seen.update(links)
            stale = 0 if new else stale + 1
            out.append(dict(snapshot, step=step, new_ids=sorted(new)))
            self.save()
            if stale == 3 or step == limit:
                return
            await self.evaluate(side, SCROLL)
            await asyncio.sleep(1.4)

    async def home(self):
        await self.navigate('home', '/')
        await asyncio.sleep(2)
        await self.collect('home', self.state['home'], 15)

    async def search(self):
        for term in self.options.terms:
            item = dict(keyword=term, completed=False, snapshots=[])
            self.state['search'].append(item)
            self.save()
            await self.navigate('search', '/search?' + urlencode({'q': term, 'serp_type': 'default', 'filter': 'recent'}))
            await asyncio.sleep(3)
            recent = await self.evaluate('search', RECENT)
            if not recent:
                raise RuntimeError('The visible Recent tab was not found')
            item['sort_evidence'] = {'label': recent, 'action': 'clicked_visible_recent'}
            await asyncio.sleep(5)
            await self.collect('search', item['snapshots'], 12)
            item['completed'] = True
            self.save()

    async def run(self):
        try:
            await self.cli('connect', self.options.cdp)
            for label in self.labels.values():
                await self.cli('tab', 'new', '--label', label)
                self.opened.append(label)
            tabs = (await self.cli('tab', 'list'))['tabs']
            self.state['targets'] = {side: next(t['targetId'] for t in tabs if t.get('label') == label)
                                     for side, label in self.labels.items()}
            if len(set(self.state['targets'].values())) != 2:
                raise RuntimeError('The Home and Recent tabs must have distinct targets')
            self.save()
            async with asyncio.timeout(570), asyncio.TaskGroup() as group:
                group.create_task(self.home())
                group.create_task(self.search())
        except (Exception, asyncio.CancelledError) as error:
            details = getattr(error, 'exceptions', (error,))
            self.state['errors'].extend(str(item) or type(item).__name__ for item in details)
            raise
        finally:
            for label in reversed(self.opened):
                try:
                    await self.cli('tab', 'close', label)
                except Exception as error:
                    self.state['errors'].append(f'Tab cleanup: {error}')
            self.state['finished_epoch'] = time.time()
            self.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cdp', default='http://127.0.0.1:9222')
    parser.add_argument('--origin', default='https://www.threads.net', choices=sorted('https://' + host for host in SITE))
    parser.add_argument('--agent-browser', default='agent-browser')
    parser.add_argument('--session', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('terms', nargs='+')
    options = parser.parse_args()
    if not 1 <= len(options.terms) <= 10 or len(set(options.terms)) != len(options.terms):
        parser.error('Supply 1–10 distinct search terms')
    if options.output.suffix != '.json' or not re.fullmatch(r'[A-Za-z0-9_-]+', options.output.stem):
        parser.error('Use a unique JSON output filename with a simple ASCII stem')
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with options.output.open('x', encoding='utf-8') as evidence:
        evidence.write('{}\n')
    asyncio.run(Discovery(options).run())


if __name__ == '__main__':
    main()
