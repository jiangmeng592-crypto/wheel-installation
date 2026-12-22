import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
from protocol import parse_line, EventGate, REALMS, load_media

class ProtocolTests(unittest.TestCase):
    def event(self,n=1):
        return dict(v=2,boot=7,seq=1,event='SELECT',outer=n,media=n,realm=REALMS[n-1])
    def test_all_mappings(self):
        for n in range(1,13):self.assertIsNotNone(parse_line(json.dumps(self.event(n))))
    def test_wrong_realm(self):
        d=self.event();d['realm']='A';self.assertIsNone(parse_line(json.dumps(d)))
    def test_invalid_outer(self):
        for n in [0,13,True,1.0,'1',None]:
            d=self.event();d['outer']=n;self.assertIsNone(parse_line(json.dumps(d)))
    def test_noise_and_limits(self):
        for raw in [b'boot message',b'\xff','[]','null','{}','x'*4097]:self.assertIsNone(parse_line(raw))
    def test_wrong_version(self):
        d=self.event();d['v']=1;self.assertIsNone(parse_line(json.dumps(d)))
    def test_dedup_and_reboot(self):
        g=EventGate();d=self.event();self.assertTrue(g.accept(d));self.assertFalse(g.accept(d))
        d['seq']=0;self.assertFalse(g.accept(d));d['boot']=8;self.assertTrue(g.accept(d))
    def test_same_realm_new_video(self):
        g=EventGate();a=self.event(1);b=self.event(2);b['seq']=2
        self.assertTrue(g.accept(a));self.assertTrue(g.accept(b));self.assertNotEqual(a['media'],b['media'])
    def test_config_relative_paths(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'media_config.json';p.write_text('{}');m=load_media(p)
            self.assertEqual(m[12],Path(t)/'media'/'12.mp4')
    def test_bad_config(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'media_config.json';p.write_text('{"1": 1}')
            with self.assertRaises(ValueError):load_media(p)

if __name__=='__main__':unittest.main()
