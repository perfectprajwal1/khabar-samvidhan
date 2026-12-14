"""Opt-in Pexels video adapter, used only when Pixabay yields no candidates.
One search, max two downloads, no retries or scraping. Search results cached 24h.
API secrets never written into cache/logs. Downloads stay pending review; only a
separate rights+frame review promotes them.
"""
import hashlib,json,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
LICENSE='https://www.pexels.com/license/'

def search(q,key,cache,opener=urllib.request.urlopen,clock=time.time,min_height=0):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    name=hashlib.sha256(json.dumps(['pexels',q,min_height]).encode()).hexdigest()+'.json';p=cache/name
    if p.exists():
        d=json.loads(p.read_text())
        if clock()-d['at']<86400:return d['data']
    url='https://api.pexels.com/videos/search?'+urllib.parse.urlencode(dict(query=q,per_page=10))
    try:
        with opener(urllib.request.Request(url,headers={'User-Agent':'KhabarBrain/1.0','Accept':'application/json','Authorization':key}),timeout=30) as r:data=json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'Pexels HTTP {int(e.code)}; stopped without retry') from None
    except urllib.error.URLError:
        raise RuntimeError('Pexels network failure; stopped without retry') from None
    except Exception as e:
        raise RuntimeError(f'Pexels response failure ({type(e).__name__}); stopped without retry') from None
    p.write_text(json.dumps(dict(at=clock(),data=data)))
    return data

def _tags(v):
    # Pexels has no tag field; the page slug is the only literal subject text.
    slug=urllib.parse.urlparse(v.get('url','')).path.strip('/').split('/')[-1]
    return ' '.join(x for x in slug.split('-') if x and not x.isdigit())

def rank(data,q):
    tokens=set(q.lower().split());out=[]
    for h in data.get('videos',[]):
        tags=set(_tags(h).lower().split());match=len(tokens&tags)
        versions=[f for f in h.get('video_files',[]) if f.get('link') and f.get('width',0)>0 and f.get('height',0)>0 and f.get('file_type')=='video/mp4']
        if not match or not versions:continue
        v=min(versions,key=lambda f:abs(f['width']/f['height']-9/16))
        hit={'id':h['id'],'type':'film','user':h.get('user',{}).get('name'),'pageURL':h.get('url'),'duration':h.get('duration'),'tags':_tags(h)}
        out.append((match,hit,{'url':v['link'],'width':v['width'],'height':v['height'],'size':0}))
    return [(h,v) for _,h,v in sorted(out,key=lambda x:-x[0])]

def download(h,v,outdir,opener=urllib.request.urlopen):
    u=urllib.parse.urlparse(v['url'])
    if u.scheme!='https' or not (u.hostname or '').endswith('.pexels.com'):raise ValueError('Unexpected video host')
    purl=urllib.parse.urlparse(h.get('pageURL',''))
    if purl.scheme!='https' or not (purl.hostname or '').endswith('.pexels.com'):raise ValueError('Unexpected source host')
    p=Path(outdir);p.mkdir(parents=True,exist_ok=True);dest=p/('pexels-'+str(int(h['id']))+'.mp4')
    if not dest.exists():
        with opener(urllib.request.Request(v['url'],headers={'User-Agent':'KhabarBrain/1.0'}),timeout=60) as response:
            data=response.read(80_000_001)
        if len(data)>80_000_000:raise ValueError('Clip exceeds 80 MB cap')
        dest.write_bytes(data)
    return {'path':str(dest),'source_url':h.get('pageURL')}
