"""Opt-in Pixabay adapter. One search, max four downloads, no retries or scraping.
Search results are cached for 24h. API secrets never written into cache/logs.
Downloads remain pending review; only a separate rights+frame review promotes them.
"""
import hashlib,json,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
LICENSE='https://pixabay.com/service/license-summary/'

def query(subject,action,setting):
    parts=[' '.join(str(x).split()) for x in (subject,action,setting)]
    if not all(parts): raise ValueError('subject, action and setting required')
    return ' '.join(parts)[:100]

def search(q,key,cache,opener=urllib.request.urlopen,clock=time.time,min_width=0,min_height=0):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    name=hashlib.sha256(json.dumps([q,min_width,min_height]).encode()).hexdigest()+'.json';p=cache/name
    if p.exists():
        d=json.loads(p.read_text())
        if clock()-d['at']<86400: return d['data']
    # One endpoint call, no pagination or retry; per-run manual workflow only.
    url='https://pixabay.com/api/videos/?'+urllib.parse.urlencode(dict(key=key,q=q,per_page=10,safesearch='true',min_width=min_width,min_height=min_height))
    try:
        with opener(urllib.request.Request(url,headers={'User-Agent':'KhabarBrain/1.0','Accept':'application/json'}),timeout=30) as r: data=json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'Pixabay HTTP {int(e.code)}; stopped without retry') from None
    except urllib.error.URLError:
        raise RuntimeError('Pixabay network failure; stopped without retry') from None
    except Exception as e:
        raise RuntimeError(f'Pixabay response failure ({type(e).__name__}); stopped without retry') from None
    p.write_text(json.dumps(dict(at=clock(),data=data)))
    return data

def rank(data,q,reused=None):
    tokens=set(q.lower().split());reused=reused or {};out=[]
    for h in data.get('hits',[]):
        tags=set(h.get('tags','').lower().replace(',',' ').split());match=len(tokens&tags)
        versions=[v for v in h.get('videos',{}).values() if v.get('url') and v.get('width',0)>0 and v.get('height',0)>0]
        if not match or not versions: continue
        v=min(versions,key=lambda v:abs(v['width']/v['height']-9/16))
        crop=min((v['width']/v['height'])/(9/16),(9/16)/(v['width']/v['height']))
        out.append((match,crop,-float(reused.get(str(h['id']),0)),h,v))
    return [(h,v) for _,_,_,h,v in sorted(out,key=lambda x:x[:3],reverse=True)]

def download(h,v,outdir,opener=urllib.request.urlopen):
    u=urllib.parse.urlparse(v['url'])
    if u.scheme!='https' or u.hostname!='cdn.pixabay.com': raise ValueError('Unexpected video host')
    purl=urllib.parse.urlparse(h.get('pageURL',''))
    if purl.scheme!='https' or purl.hostname!='pixabay.com': raise ValueError('Unexpected source host')
    if v.get('size',0)>80000000: raise ValueError('Clip exceeds 80 MB cap')
    p=Path(outdir);p.mkdir(parents=True,exist_ok=True);dest=p/(str(int(h['id']))+'.mp4')
    if dest.exists() and dest.stat().st_size>0:
        # A clip already on disk (a re-run in the same workspace) is reused, and its bytes are still
        # hashed: the provenance record describes the file, not the download that first made it.
        raw=dest.read_bytes()
    else:
        try:
            with opener(urllib.request.Request(v['url'],headers={'User-Agent':'KhabarBrain/1.0'}),timeout=40) as r: raw=r.read(80000001)
        except urllib.error.HTTPError as e: raise RuntimeError(f'Clip download HTTP {int(e.code)}; stopped without retry') from None
        except Exception as e: raise RuntimeError(f'Clip download failed ({type(e).__name__}); stopped without retry') from None
        if len(raw)>80000000: raise ValueError('Clip exceeds 80 MB cap')
        dest.write_bytes(raw)
    return dict(id='pixabay-'+str(h['id']),path=str(dest.resolve()),source='Pixabay',source_url=h['pageURL'],license_url=LICENSE,credit='Pixabay / '+h.get('user','unknown contributor'),tags=h.get('tags','').split(', '),license_checked_at=time.strftime('%Y-%m-%d',time.gmtime()),downloaded_at=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),sha256=hashlib.sha256(raw).hexdigest(),cost=0,commercial_ok=False,rights_reviewed=False,frames_reviewed=False,illustrative=True)

def prepare(spec,key,outdir):
    p=Path(outdir);q=query(spec['subject'],spec['action'],spec['setting'])
    data=search(q,key,p/'cache')
    selected=rank(data,q,spec.get('last_used'))[:min(4,max(1,int(spec.get('max_clips',3))))]
    clips=[download(h,v,p/'downloads') for h,v in selected]
    (p/'review.json').write_text(json.dumps(dict(provider='Pixabay',query=q,notice='Pixabay footage. Pending item rights and sampled-frame review; not cleared for render.',clips=clips),indent=2))
    return clips
