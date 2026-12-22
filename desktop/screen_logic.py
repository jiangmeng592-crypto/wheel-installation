"""Twelve-section media/display configuration and cyclic slide planning."""
from dataclasses import dataclass
import json
from pathlib import Path


def wrap(n):
    return (n - 1) % 12 + 1


def neighbours(n):
    if type(n) is not int or not 1 <= n <= 12:
        raise ValueError('因缘编号应为1至12')
    return wrap(n - 1), n, wrap(n + 1)


def direction_to(current, target):
    """Infer shortest cyclic direction from selected sectors; six-way tie is forward.

    A sector-only NFC message cannot recover actual direction after skipped sectors.
    Positive moves the picture strip left; negative moves it right.
    """
    neighbours(current)
    neighbours(target)
    forward = (target - current) % 12
    return 0 if forward == 0 else (1 if forward <= 6 else -1)


def route(current, target):
    result = []
    d = direction_to(current, target)
    while current != target:
        current = wrap(current + d)
        result.append(current)
    return result


def slide_positions(direction, progress, width):
    if direction not in (-1, 1):
        raise ValueError('方向必须为-1或1')
    progress = max(0.0, min(1.0, progress))
    starts = (0, 1, 2, 3) if direction == 1 else (-1, 0, 1, 2)
    return [(x - direction * progress) * width for x in starts]


def ease(progress):
    p = max(0.0, min(1.0, progress))
    return p * p * (3 - 2 * p)


def validate_screens(indices, geometries):
    if len(indices) != 3 or len(set(indices)) != 3:
        raise ValueError('左、中、右必须选择三块不同的屏幕')
    if any(type(i) is not int or i < 0 or i >= len(geometries) for i in indices):
        raise ValueError('所选屏幕已断开，请刷新屏幕列表')
    selected = [geometries[i] for i in indices]
    if len(set(selected)) != 3:
        raise ValueError('屏幕桌面位置重叠，请在Windows中改为扩展显示')


@dataclass
class MediaItem:
    video: Path
    first: Path
    last: Path


def _read_object(path):
    value = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError(f'{Path(path).name} 必须是JSON对象')
    return value


def _write_object(path, value):
    path = Path(path)
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def resolve_path(root, text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('素材路径不能为空')
    p = Path(text).expanduser()
    return p.resolve() if p.is_absolute() else (root / p).resolve()


def portable_path(root, path):
    p = Path(path).resolve()
    try:
        return p.relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(p)


class MediaLibrary:
    @classmethod
    def defaults(cls, root):
        result = cls.__new__(cls)
        result.root = Path(root).resolve()
        result.items = {n: MediaItem(result.root / f'media/{n:02}.mp4',
                                    result.root / f'stills/first/{n:02}.png',
                                    result.root / f'stills/last/{n:02}.png')
                        for n in range(1, 13)}
        return result

    def __init__(self, root):
        self.root = Path(root).resolve()
        videos = _read_object(self.root / 'media_config.json')
        still_file = self.root / 'stills_config.json'
        stills = _read_object(still_file) if still_file.is_file() else {}
        self.items = {}
        for n in range(1, 13):
            entry = stills.get(str(n), {})
            if not isinstance(entry, dict):
                raise ValueError(f'静帧{n}配置必须是对象')
            self.items[n] = MediaItem(
                resolve_path(self.root, videos.get(str(n), f'media/{n:02}.mp4')),
                resolve_path(self.root, entry.get('first', f'stills/first/{n:02}.png')),
                resolve_path(self.root, entry.get('last', f'stills/last/{n:02}.png')),
            )

    def save(self):
        # Only write the two dedicated mapping files, never touch source media.
        videos = {str(n): portable_path(self.root, item.video)
                  for n, item in self.items.items()}
        stills = {str(n): {'first': portable_path(self.root, item.first),
                          'last': portable_path(self.root, item.last)}
                  for n, item in self.items.items()}
        for name, value in [('media_config.json', videos), ('stills_config.json', stills)]:
            _write_object(self.root / name, value)

    def missing(self):
        return [(n, kind, path) for n, item in self.items.items()
                for kind, path in [('video', item.video), ('first', item.first), ('last', item.last)]
                if not path.is_file()]


def numbered_file(folder, n, kind, *, files=None):
    """Unambiguous optional bulk import; arbitrary filenames use the per-row picker."""
    endings = {'video': ['mp4', 'mov', 'mkv', 'm4v'],
               'first': ['png', 'jpg', 'jpeg', 'webp', 'bmp'],
               'last': ['png', 'jpg', 'jpeg', 'webp', 'bmp']}[kind]
    suffixes = {'video': ['', '_video'], 'first': ['', '_first', '_首帧'],
                'last': ['', '_last', '_尾帧']}[kind]
    names = {f'{num}{suffix}.{ext}'.casefold() for num in [str(n), f'{n:02}']
             for suffix in suffixes for ext in endings}
    candidates = Path(folder).iterdir() if files is None else files
    found = sorted(p for p in candidates if p.is_file() and p.name.casefold() in names)
    if len(found) > 1:
        raise ValueError(f'{n:02} 有多个同号文件，请逐行选择，避免选错')
    return found[0] if found else None


DEFAULT_DISPLAY = {'transition_ms': 600, 'settle_ms': 220,
                   'canvas_height': 1080, 'loop_video': False, 'screens': []}


def load_display(root):
    p = Path(root) / 'display_config.json'
    result = dict(DEFAULT_DISPLAY)
    if p.is_file():
        result.update(_read_object(p))
    for key, low, high in [('transition_ms', 200, 3000), ('settle_ms', 80, 1000)]:
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError(f'{key} 应为{low}至{high}的整数')
    if result['canvas_height'] not in (720, 1080):
        raise ValueError('合成高度只能为720或1080')
    if type(result['loop_video']) is not bool or not isinstance(result['screens'], list):
        raise ValueError('显示设置格式有误')
    return result


def save_display(root, settings):
    _write_object(Path(root) / 'display_config.json', settings)
