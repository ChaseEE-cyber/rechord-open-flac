import json, threading, unittest
from unittest.mock import patch
from urllib.request import urlopen, Request
from urllib.error import HTTPError
import server

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        cls.base='http://127.0.0.1:'+str(cls.http.server_port)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True); cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown(); cls.http.server_close(); cls.thread.join()
    def get(self,p):
        with urlopen(self.base+p) as r: return json.load(r)
    def test_manifest(self):
        m=self.get('/manifest.json'); self.assertEqual(m['resources'],['search','stream']); self.assertFalse(m.get('bitchordAuth',False)); self.assertEqual(self.get('/'),m)
    def test_search_stream_media(self):
        t=self.get('/search?q=ReChord+Test+Tone')['tracks'][0]
        self.assertEqual(t['duration'],3); self.assertEqual(t['sampleRate'],44100); self.assertEqual(t['bitDepth'],16)
        s=self.get('/stream/'+t['id']); self.assertEqual(s['codec'],'flac'); self.assertEqual(s['bitDepth'],16)
        with urlopen(s['url']) as r: self.assertEqual(r.read(),(server.DEMO/'test.flac').read_bytes())
        with urlopen(Request(s['url'],headers={'Range':'bytes=0-3'})) as r: self.assertEqual(r.status,206); self.assertEqual(r.read(),b'fLaC')
        with urlopen(Request(s['url'],method='HEAD')) as r: self.assertEqual(r.headers['Content-Type'],'audio/flac'); self.assertEqual(r.read(),b'')
        with self.assertRaises(HTTPError) as e: urlopen(Request(s['url'],headers={'Range':'bytes=99999999-'}))
        self.assertEqual(e.exception.code,416)
    def test_missing(self):
        with patch.object(server,'ONLINE',False): self.assertEqual(self.get('/search?q=no-such-recording')['tracks'],[])
        with self.assertRaises(HTTPError) as e: self.get('/stream/not-a-track')
        self.assertEqual(e.exception.code,404)
    def test_archive(self):
        meta={'mediatype':'audio','creator':'Example Artist','title':'Collection','licenseurl':'https://creativecommons.org/publicdomain/zero/1.0/'}
        item={'metadata':meta,'files':[{'name':'track.flac','format':'Flac','title':'Example Song','length':'123'},{'name':'other.mp3','format':'MP3'}]}
        def fake(path,params=None): return {'response':{'docs':[{'identifier':'example'}]}} if 'advancedsearch' in path else item
        with patch.object(server,'archive_json',side_effect=fake):
            tracks=server.online_search('Example Song'); self.assertEqual(len(tracks),1)
            self.assertEqual(tracks[0]['duration'],123); self.assertEqual(server.online_stream(tracks[0]['id'])['url'],'https://archive.org/download/example/track.flac')
            meta['licenseurl']='https://creativecommons.org/licenses/by/4.0/'; self.assertEqual(server.online_search('Example Song'),[])
            self.assertIsNone(server.online_stream(tracks[0]['id']))

if __name__=='__main__': unittest.main()
