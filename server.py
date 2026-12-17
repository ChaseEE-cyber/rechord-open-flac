"""ReChord Open FLAC: independent implementation of BitChord's HTTP protocol."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import struct
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
MUSIC = Path(os.getenv('MUSIC_DIR', ROOT / 'music')).resolve()
DEMO = ROOT / 'demo'
ONLINE = os.getenv('ARCHIVE_ENABLED', '1') == '1'
PUBLIC_BASE = os.getenv('PUBLIC_BASE_URL', os.getenv('RENDER_EXTERNAL_URL', '')).rstrip('/')
MANIFEST = {'id':'org.rechord.openflac.starter','name':'ReChord Open FLAC','version':'1.0.0',
            'description':'Original FLAC files and public-domain/CC0 archive recordings',
            'resources':['search','stream'], 'allowDownloads':0, 'checkValidLossless':0,
            'settings':[{'key':'quality','type':'select','default':'lossless',
                         'options':[{'label':'Original FLAC','value':'lossless'}]}]}


def words(s):
    return re.findall(r'[^\W_]+', str(s).casefold(), re.UNICODE)


def matches(q, *values):
    return set(words(q)).issubset(set(words(' '.join(str(v) for v in values))))


def local_info(path):
    tags = {}
    with path.open('rb') as f:
        if f.read(4) != b'fLaC':
            raise ValueError('Not native FLAC')
        rate = depth = samples = 0
        for _ in range(128):
            h = f.read(4)
            if len(h) != 4: raise ValueError('Truncated metadata')
            kind = h[0] & 127
            size = int.from_bytes(h[1:], 'big')
            if kind in (0, 4) and size <= 2_000_000:
                data = f.read(size)
                if len(data) != size: raise ValueError('Truncated metadata')
                if kind == 0 and size == 34:
                    packed = int.from_bytes(data[10:18], 'big')
                    rate = packed >> 44
                    depth = ((packed >> 36) & 31) + 1
                    samples = packed & ((1 << 36) - 1)
                elif kind == 4:
                    try:
                        offset = 4 + struct.unpack_from('<I', data, 0)[0]
                        count = struct.unpack_from('<I', data, offset)[0]; offset += 4
                        for _ in range(min(count, 10000)):
                            n = struct.unpack_from('<I', data, offset)[0]; offset += 4
                            k, sep, v = data[offset:offset+n].decode('utf-8', 'replace').partition('='); offset += n
                            if sep: tags.setdefault(k.upper(), v)
                    except (struct.error, ValueError): pass
            else: f.seek(size, 1)
            if h[0] & 128: break
    if not rate or not samples or not depth: raise ValueError('Missing FLAC stream info')
    duration = samples / rate
    return {'title':tags.get('TITLE') or path.stem,'artist':tags.get('ARTIST',''),
            'album':tags.get('ALBUM',''),'duration':round(duration,3),'format':'flac',
            'audioQuality':'LOSSLESS','sampleRate':rate,'bitDepth':depth,
            'bitrate':round(path.stat().st_size * 8 / duration)}


def local_catalog():
    items = {}
    for folder in (MUSIC, DEMO):
        if not folder.is_dir(): continue
        for p in folder.rglob('*'):
            if p.suffix.lower() != '.flac' or not p.is_file() or p.is_symlink(): continue
            if not p.resolve().is_relative_to(folder.resolve()): continue
            try:
                meta = local_info(p)
                key = 'local-' + hashlib.sha256(str(p.resolve()).encode()).hexdigest()[:32]
                items[key] = (p, dict(meta, id=key))
            except (OSError, ValueError): continue
    return items


def archive_json(path, params=None):
    url = 'https://archive.org' + path + ('?' + urlencode(params, doseq=True) if params else '')
    with urlopen(Request(url, headers={'User-Agent':'ReChordOpenFLAC/1.0 (open recordings search)'}), timeout=5) as r:
        data = r.read(5_000_001)
    if len(data)>5_000_000: raise ValueError('Metadata too large')
    return json.loads(data)


def textval(x):
    if isinstance(x, list): return str(x[0]) if x else ''
    return str(x or '')


def open_license(meta):
    urls = meta.get('licenseurl', [])
    if isinstance(urls, str): urls = [urls]
    if not isinstance(urls, list) or not urls: return False
    # Strictly accept only explicit CC0 or Public Domain Mark URL(s).
    for u in urls:
        p = urlsplit(str(u))
        if p.scheme not in ('http','https') or p.netloc.lower() not in ('creativecommons.org','www.creativecommons.org'):
            return False
        if not re.fullmatch(r'/publicdomain/(zero|mark)/1\.0/?', p.path): return False
    return True


def archive_id(identifier, filename):
    raw = json.dumps([identifier,filename],ensure_ascii=False,separators=(',',':')).encode()
    return 'ia-' + base64.urlsafe_b64encode(raw).decode().rstrip('=')


def archive_items(identifier):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,200}',identifier): return []
    try: data = archive_json('/metadata/' + quote(identifier,safe=''))
    except (OSError, ValueError, TypeError): return []
    meta = data.get('metadata',{})
    if not open_license(meta) or textval(meta.get('mediatype')) != 'audio': return []
    if data.get('is_dark') or textval(meta.get('access-restricted-item')).lower() in ('true','1','yes'): return []
    result = []
    for f in data.get('files',[]):
        name = textval(f.get('name'))
        if not name.lower().endswith('.flac') or textval(f.get('format')).lower() != 'flac': continue
        if f.get('private') not in (None,False,'false','0',0): continue
        if any(x in ('','.','..') for x in name.split('/')): continue
        # Avoid presenting album titles as individual song titles for multi-track items.
        title = textval(f.get('title')) or Path(name).stem
        artist = textval(f.get('artist')) or textval(meta.get('creator'))
        item = {'id':archive_id(identifier,name),'title':title,'artist':artist,
                'album':textval(f.get('album')) or textval(meta.get('title')),
                'format':'flac','audioQuality':'LOSSLESS',
                'artworkURL':'https://archive.org/services/img/'+quote(identifier,safe=''),
                'url':'https://archive.org/download/'+quote(identifier,safe='')+'/'+quote(name,safe='/')}
        try:
            duration = float(f.get('length') or f.get('duration') or 0)
            if 0 < duration < 86400: item['duration'] = duration
        except (ValueError,TypeError): pass
        result.append(item)
    return result


def online_search(q):
    terms = words(q)[:12]
    if not terms: return []
    expression = ' AND '.join('"'+t+'"' for t in terms)
    try:
        data = archive_json('/advancedsearch.php', {'q':'mediatype:audio AND (licenseurl:http*publicdomain/zero* OR licenseurl:http*publicdomain/mark*) AND ('+expression+')',
                          'fl[]':['identifier'],'rows':8,'page':1,'output':'json'})
        ids = [textval(x.get('identifier')) for x in data.get('response',{}).get('docs',[])][:8]
        with ThreadPoolExecutor(max_workers=8) as pool:
            groups = list(pool.map(archive_items,ids))
        return [t for group in groups for t in group if matches(q,t['title'],t['artist'])][:20]
    except (OSError, ValueError, TypeError): return []


def online_stream(key):
    if len(key)>3000: return None
    try:
        encoded = key[3:]; ident, name = json.loads(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)))
        if not isinstance(ident,str) or not isinstance(name,str): return None
    except (ValueError,TypeError): return None
    return next((t for t in archive_items(ident) if t['id']==key),None)


class Handler(BaseHTTPRequestHandler):
    server_version = 'OpenFLAC/1.0'
    def log_message(self, *_): pass  # Do not log listening queries.
    def reply(self, body, status=200):
        data = json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.end_headers()
        if self.command != 'HEAD': self.wfile.write(data)
    def base(self):
        if PUBLIC_BASE: return PUBLIC_BASE
        host = self.headers.get('Host','')
        if not re.fullmatch(r'(?:[A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?',host):
            raise ValueError('Invalid host')
        return 'http://'+host
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        try: self.route()
        except (BrokenPipeError,ConnectionResetError): pass
        except ValueError: self.reply({'error':'Invalid request'},400)
    def route(self):
        p = urlsplit(self.path); path = unquote(p.path); args = parse_qs(p.query)
        if path in ('/','/manifest.json'): return self.reply(MANIFEST)
        if path == '/health': return self.reply({'ok':True,'localTracks':len(local_catalog()),'archiveEnabled':ONLINE})
        if path == '/search':
            q = args.get('q',[''])[0].strip()[:200]
            if not words(q): return self.reply({'tracks':[]})
            tracks = [t for _,t in local_catalog().values() if matches(q,t['title'],t['artist'])]
            if ONLINE and not tracks: tracks += online_search(q)
            return self.reply({'tracks':[{k:v for k,v in t.items() if k!='url'} for t in tracks[:30]]})
        if path.startswith('/stream/') or path=='/stream':
            key = path[8:] if path.startswith('/stream/') else args.get('id',[''])[0]
            if key.startswith('ia-') and ONLINE:
                t=online_stream(key)
                if not t: return self.reply({'error':'Track unavailable'},404)
                return self.reply({'url':t['url'],'format':'flac','codec':'flac','container':'flac','manifest':'none','encrypted':False,'quality':'Lossless FLAC','audioQuality':'LOSSLESS'})
            row=local_catalog().get(key)
            if not row: return self.reply({'error':'Track unavailable'},404)
            _,t=row
            return self.reply({'url':self.base()+'/media/'+key+'.flac','format':'flac','codec':'flac','container':'flac','manifest':'none','encrypted':False,'quality':f"Lossless · {t['bitDepth']}-bit / {t['sampleRate']/1000:g} kHz",'audioQuality':'LOSSLESS',**{k:t[k] for k in ('sampleRate','bitDepth','bitrate')}})
        if path.startswith('/media/') and path.endswith('.flac'):
            row=local_catalog().get(path[7:-5])
            if not row: return self.reply({'error':'Track unavailable'},404)
            return self.media(row[0])
        return self.reply({'error':'Not found'},404)
    def media(self,path):
        with path.open('rb') as f:
            size=os.fstat(f.fileno()).st_size; start=0; end=size-1; status=200
            value=self.headers.get('Range')
            if value:
                m=re.fullmatch(r'bytes=(\d*)-(\d*)',value)
                valid=bool(m and (m[1] or m[2]))
                if valid:
                    if not m[1]: start=max(0,size-int(m[2]))
                    else: start=int(m[1]); end=min(end,int(m[2])) if m[2] else end
                    valid=0<=start<=end<size
                if not valid:
                    self.send_response(416); self.send_header('Content-Range',f'bytes */{size}'); self.send_header('Content-Length','0'); self.end_headers(); return
                status=206
            self.send_response(status); self.send_header('Content-Type','audio/flac'); self.send_header('Accept-Ranges','bytes'); self.send_header('Content-Length',str(end-start+1))
            if status==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            if self.command=='HEAD': return
            f.seek(start); remaining=end-start+1
            while remaining:
                b=f.read(min(65536,remaining))
                if not b: break
                self.wfile.write(b); remaining-=len(b)

if __name__=='__main__':
    port=int(os.getenv('PORT','8080'))
    print(f'ReChord Open FLAC listening on port {port}',flush=True)
    ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
