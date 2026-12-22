"""Wire protocol and media mapping, independent of Qt and serial hardware."""
import json
from pathlib import Path

REALMS = ('E','E','B','B','A','A','C','C','F','F','D','D')
NAMES = ('无明','行','识','名色','六入','触','受','爱','取','有','生','老死')

def parse_line(raw):
    if len(raw) > 4096:
        return None
    try:
        d = json.loads(raw)
    except (ValueError, UnicodeError):
        return None
    if not isinstance(d, dict) or d.get('v') != 2:
        return None
    if any(type(d.get(k)) is not int or d[k] < 0 for k in ('boot','seq')):
        return None
    if not isinstance(d.get('event'), str):
        return None
    if d['event'] == 'SELECT':
        n = d.get('outer')
        if type(n) is not int or not 1 <= n <= 12:
            return None
        if d.get('realm') != REALMS[n-1] or d.get('media') != n:
            return None
    return d

class EventGate:
    def __init__(self):
        self.boot = None
        self.seq = -1
    def accept(self, d):
        if d['boot'] != self.boot:
            self.boot, self.seq = d['boot'], -1
        if d['seq'] <= self.seq:
            return False
        self.seq = d['seq']
        return True

def load_media(config):
    config = Path(config)
    data = json.loads(config.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('视频配置必须是JSON对象')
    result = {}
    for n in range(1, 13):
        name = data.get(str(n), f'media/{n:02}.mp4')
        if not isinstance(name, str):
            raise ValueError(f'视频 {n} 的路径必须为字符串')
        p = Path(name).expanduser()
        result[n] = (config.parent / p).resolve() if not p.is_absolute() else p
    return result
