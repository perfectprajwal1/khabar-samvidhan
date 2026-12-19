#!/usr/bin/env python3
"""Build the channel's one page: every article covered so far, newest first.

    python3 scripts/site.py            # writes site/index.html

main 2026-12-19: this page is the link in the channel bio. It carries, for every article the
chain has covered, the article's own text, the plain meaning the reel gave it, the steps the
article provides where it provides any, and a link to the reel when one is hosted.

The entries live in assets/covered.json and the chain appends one each time it makes a reel.
Nothing here is typed by hand into the HTML: the page is rebuilt from that file every time.
"""
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COVERED = ROOT / 'assets' / 'covered.json'
OUT = ROOT / 'site' / 'index.html'
CHANNEL = 'संविधान, सजिलो भाषामा'
SERIES = 'खबर मिनेटको एउटा श्रृंखला'   # main 2026-12-19: this runs inside Khabar Minute

PAGE = """<!doctype html>
<html lang="ne">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #0d0d0f; color: #f3ede3;
         font-family: "Mukta", "Noto Sans Devanagari", system-ui, sans-serif;
         line-height: 1.55; }}
  main {{ max-width: 720px; margin: 0 auto; padding: 28px 20px 64px; }}
  header {{ padding-bottom: 18px; border-bottom: 1px solid #2a2a30; margin-bottom: 8px; }}
  h1 {{ font-size: 1.6rem; margin: 0 0 6px; }}
  .sub {{ color: #a9a49c; font-size: .95rem; margin: 0; }}
  article {{ padding: 26px 0; border-bottom: 1px solid #23232a; }}
  .num {{ color: #d8483f; font-weight: 700; font-size: .95rem; letter-spacing: .02em; }}
  h2 {{ font-size: 1.15rem; margin: 4px 0 12px; }}
  blockquote {{ margin: 0 0 14px; padding: 12px 14px; background: #17171c;
                border-left: 3px solid #d8483f; border-radius: 4px; }}
  .mean {{ margin: 0 0 10px; }}
  .steps {{ margin: 10px 0 0; padding: 0; list-style: none; }}
  .steps li {{ margin: 0 0 6px; padding-left: 18px; position: relative; }}
  .steps li::before {{ content: "→"; position: absolute; left: 0; color: #d8483f; }}
  .steps-title {{ color: #d8483f; font-weight: 700; margin: 14px 0 6px; }}
  a {{ color: #f3ede3; }}
  .reel {{ display: inline-block; margin-top: 12px; padding: 8px 14px; border-radius: 999px;
           background: #d8483f; color: #fff; text-decoration: none; font-weight: 600; }}
  footer {{ margin-top: 34px; color: #7d7973; font-size: .85rem; }}
</style>
</head>
<body>
<main>
<header>
  <h1>{title}</h1>
  <p class="sub">{series} · {count} धारा · नयाँ माथि · हरेक दिन दुई</p>
</header>
{entries}
<footer>खबर मिनेटको श्रृंखला · स्रोत: नेपालको संविधान, भाग ३ (मौलिक हक), नेपाल कानून आयोग।</footer>
</main>
</body>
</html>
"""

ENTRY = """<article>
  <div class="num">{clause}</div>
  <h2>{heading}</h2>
  <blockquote>{quote}</blockquote>
  <p class="mean">{meaning}</p>
{steps}{reel}
</article>"""


def load(path=None):
    path = Path(path or COVERED)
    if not path.is_file():
        return {'entries': []}
    return json.loads(path.read_text(encoding='utf-8'))


def ordered(entries):
    """Newest first. The date is the day the reel was made, and the article number breaks ties
    so a rebuild never shuffles the page."""
    def key(e):
        return (str(e.get('date') or ''), str(e.get('number') or ''))
    return sorted(entries, key=key, reverse=True)


def render(data):
    entries = []
    for e in ordered(data.get('entries') or []):
        steps = ''
        if e.get('steps'):
            items = '\n'.join('    <li>%s</li>' % html.escape(s['text'], quote=False)
                              for s in e['steps'])
            steps = ('  <p class="steps-title">अब के गर्ने?</p>\n'
                     '  <ul class="steps">\n%s\n  </ul>\n' % items)
        reel = ''
        if e.get('reel'):
            reel = '\n  <a class="reel" href="%s">रिल हेर्नु</a>' % html.escape(e['reel'],
                                                                              quote=True)
        entries.append(ENTRY.format(
            clause=html.escape(str(e.get('clause') or ''), quote=False),
            heading=html.escape(str(e.get('heading') or ''), quote=False),
            quote=html.escape(str(e.get('quote') or ''), quote=False),
            meaning=html.escape(str(e.get('meaning') or ''), quote=False),
            steps=steps, reel=reel))
    body = '\n'.join(entries) or '<p class="sub">अझै कुनै धारा छैन।</p>'
    return PAGE.format(title=html.escape(CHANNEL, quote=False),
                       series=html.escape(SERIES, quote=False),
                       count=len(entries), entries=body)


def main(argv=None):
    data = load()
    page = render(data)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding='utf-8')
    print('wrote %s: %d entries' % (OUT, len(data.get('entries') or [])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
