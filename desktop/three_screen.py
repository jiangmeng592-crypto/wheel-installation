"""One shared picture strip, cropped into left/centre/right monitor windows.

Only this module renders media. It never sends motor or serial commands.
"""
import time
from pathlib import Path
from PySide6.QtCore import QObject, Qt, QTimer, QRectF, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QFont
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QTableWidget, QTableWidgetItem, QFileDialog,
    QMessageBox, QComboBox, QSpinBox, QCheckBox, QDialogButtonBox)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
from protocol import NAMES, load_media
from screen_logic import (MediaLibrary, wrap, neighbours, direction_to, ease,
    slide_positions, validate_screens, numbered_file, portable_path,
    resolve_path, save_display, load_display, DEFAULT_DISPLAY)


class StripEngine(QObject):
    changed = Signal()
    note = Signal(str)
    selection_changed = Signal(int)

    def __init__(self, media, settings, parent=None, clock=time.monotonic):
        super().__init__(parent)
        self.media = media
        self.settings = dict(settings)
        self.clock = clock
        self.height = settings['canvas_height']
        self.width = self.height * 16 // 9
        self.current = self.requested = None
        self.phase = 'empty'
        self.cache = {}
        self.cards = []
        self.player = None
        self.accept_video = False
        self.received_frame = False
        self.center_from = None
        self.dirty = False
        self.canvas = QImage()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.message('等待选择十二因缘\n可先使用离线预览按钮测试三屏')

    def _blank(self, text, n=0):
        img = QImage(self.width, self.height, QImage.Format.Format_RGB32)
        img.fill(QColor('#11131a'))
        painter = QPainter(img)
        if n:
            painter.fillRect(0, 0, self.width, 8, QColor.fromHsv((n * 29) % 360, 100, 180))
        painter.setPen(QColor('#e9eaf0'))
        painter.setFont(QFont('Microsoft YaHei', max(12, self.height // 36)))
        painter.drawText(QRectF(30, 30, self.width - 60, self.height - 60),
                         Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)
        painter.end()
        return img

    def fit_image(self, image):
        """Normalise every card before sliding, preserving its aspect ratio."""
        result = QImage(self.width, self.height, QImage.Format.Format_RGB32)
        result.fill(Qt.GlobalColor.black)
        if not image.isNull():
            size = image.size().scaled(self.width, self.height, Qt.AspectRatioMode.KeepAspectRatio)
            painter = QPainter(result)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            target = QRectF((self.width - size.width()) / 2, (self.height - size.height()) / 2,
                            size.width(), size.height())
            painter.drawImage(target, image)
            painter.end()
        return result

    def still(self, n, kind):
        path = getattr(self.media.items[n], kind)
        # Cache is invalidated explicitly after saving the media dialog.
        key = (n, kind)
        if key not in self.cache:
            image = QImage(str(path))
            if image.isNull():
                label = '首帧' if kind == 'first' else '尾帧'
                self.cache[key] = self._blank(
                    f'{n:02} · {NAMES[n-1]}\n{label}图片未设置或无法读取\n请打开“素材设置”选择图片', n)
            else:
                self.cache[key] = self.fit_image(image)
        return self.cache[key]

    def desired_cards(self, n):
        prev, _, nxt = neighbours(n)
        return [self.still(prev, 'last'), self.still(n, 'first'), self.still(nxt, 'first')]

    def compose(self, cards, positions=None):
        image = QImage(3 * self.width, self.height, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        for card, x in zip(cards, positions if positions is not None else
                           [0, self.width, 2 * self.width]):
            painter.drawImage(round(x), 0, card)
        painter.end()
        return image

    @staticmethod
    def blend(old, new, fraction):
        p = max(0.0, min(1.0, fraction))
        if p >= 1:
            return new
        if p <= 0:
            return old
        result = old.copy()
        painter = QPainter(result)
        painter.setOpacity(p)
        painter.drawImage(0, 0, new)
        painter.end()
        return result

    def publish(self, image):
        self.canvas = image
        self.changed.emit()

    def _dispose_player(self):
        player, self.player = self.player, None
        self.accept_video = False
        if player is not None:
            player.stop()
            player.setVideoSink(None)
            player.deleteLater()

    def message(self, text):
        self._dispose_player()
        self.current = self.requested = None
        self.phase = 'empty'
        self.center_from = None
        self.cards = [self._blank(text)] * 3
        self.publish(self.compose(self.cards))

    def select(self, n):
        neighbours(n)
        self.requested = n
        if self.phase == 'empty' or (self.phase == 'stable' and n != self.current):
            self._start_fade()
        # During a transition retain the latest request.

    def _start_fade(self):
        self._dispose_player()
        self.center_from = None
        self.fade_from = self.canvas.copy()
        self.fade_target = self.requested
        self.fade_cards = self.desired_cards(self.fade_target)
        self.fade_to = self.compose(self.fade_cards)
        self.phase_start = self.clock()
        self.phase = 'crossfade'

    def _start_video(self):
        self._dispose_player()
        path = self.media.items[self.current].video
        if not path.is_file():
            self.note.emit(f'{self.current:02} 视频不存在：{path}')
            self.cards[1] = self._blank(f'{self.current:02} 视频未设置或文件不存在\n请打开“素材设置”', self.current)
            self.dirty = True
            return
        # One fresh decoder per selection: late frames from a discarded clip are ignored.
        player = QMediaPlayer(self)
        self.player = player
        sink = QVideoSink(player)
        audio = QAudioOutput(player)
        audio.setVolume(0.6)
        player.setAudioOutput(audio)
        player.setVideoSink(sink)
        player.setLoops(QMediaPlayer.Loops.Infinite if self.settings['loop_video'] else 1)
        self.accept_video = True
        self.received_frame = False
        sink.videoFrameChanged.connect(lambda frame, p=player: self._on_frame(p, frame))
        player.errorOccurred.connect(lambda *_args, p=player: self._on_error(p))
        player.mediaStatusChanged.connect(lambda status, p=player: self._on_status(p, status))
        player.setSource(QUrl.fromLocalFile(str(path)))
        self.video_start = self.clock()
        player.play()

    def _on_frame(self, player, frame):
        if player is not self.player or not self.accept_video or self.phase != 'stable' or not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        if not self.received_frame:
            self.center_from = self.cards[1]
            self.center_start = self.clock()
            self.received_frame = True
        self.cards[1] = self.fit_image(image)
        self.dirty = True

    def _on_error(self, player):
        if player is not self.player:
            return
        self.accept_video = False
        self.note.emit(f'{self.current:02} 视频播放失败：{player.errorString()}')
        self.cards[1] = self._blank(f'{self.current:02} 视频播放失败\n{player.errorString()}', self.current)
        self.center_from = None
        self.dirty = True

    def _on_status(self, player, status):
        if player is not self.player or status != QMediaPlayer.MediaStatus.EndOfMedia or self.settings['loop_video']:
            return
        self.accept_video = False
        self.center_from = self.cards[1]
        self.center_start = self.clock()
        self.cards[1] = self.still(self.current, 'last')
        self.dirty = True

    def tick(self):
        now = self.clock()
        duration = self.settings['settle_ms'] / 1000
        fade_duration = 1.5
        if self.phase == 'crossfade':
            fraction = (now - self.phase_start) / fade_duration
            self.publish(self.blend(self.fade_from, self.fade_to, ease(fraction)))
            if fraction >= 1:
                self.current = self.fade_target
                self.cards = self.fade_cards
                self.selection_changed.emit(self.current)
                self.phase = 'stable'
                self.center_from = None
                self.dirty = False
                if self.requested != self.current:
                    self._start_fade()
                else:
                    self._start_video()
        elif self.phase == 'stable' and (self.dirty or self.center_from is not None):
            cards = list(self.cards)
            if self.center_from is not None:
                fraction = (now - self.center_start) / duration
                cards[1] = self.blend(self.center_from, cards[1], ease(fraction))
                if fraction >= 1:
                    self.center_from = None
            self.publish(self.compose(cards))
            self.dirty = False
        if (self.player is not None and self.accept_video and not self.received_frame
                and now - self.video_start > 10):
            self.accept_video = False
            self.note.emit(f'{self.current:02} 视频10秒内未解码出画面；请检查文件或视频编码。')

    def reload(self, media=None, settings=None):
        n = self.requested or self.current
        self._dispose_player()
        if media is not None:
            self.media = media
        if settings is not None:
            self.settings = dict(settings)
            self.height = settings['canvas_height']
            self.width = self.height * 16 // 9
        self.cache.clear()
        self.message('素材与显示设置已更新\n请选择一个因缘测试')
        if n:
            self.select(n)

    def shutdown(self):
        self.timer.stop()
        self._dispose_player()


class StripView(QWidget):
    escape = Signal()

    def __init__(self, engine, slot=None, parent=None):
        super().__init__(parent)
        self.engine, self.slot = engine, slot
        self.setMinimumSize(240, 135)
        self.setStyleSheet('background:black;')
        engine.changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        canvas = self.engine.canvas
        if canvas.isNull():
            painter.end()
            return
        source = (QRectF(canvas.rect()) if self.slot is None else
                  QRectF(self.slot * self.engine.width, 0, self.engine.width, self.engine.height))
        scale = min(self.width() / source.width(), self.height() / source.height())
        target = QRectF((self.width() - source.width() * scale) / 2,
                        (self.height() - source.height() * scale) / 2,
                        source.width() * scale, source.height() * scale)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, canvas, source)
        if self.slot is None:
            # Preview separators only; no border is burned into actual monitor outputs.
            painter.setPen(QColor('#737783'))
            for i in (1, 2):
                x = target.left() + target.width() * i / 3
                painter.drawLine(round(x), round(target.top()), round(x), round(target.bottom()))
        painter.end()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.escape.emit()
        else:
            super().keyPressEvent(e)


class Output(StripView):
    """Compatibility widget for the existing offline wheel simulator."""
    def __init__(self, root=None):
        root = Path(root) if root is not None else Path(__file__).resolve().parent
        self.config_error = ''
        self._fallback_media = None
        try:
            media = MediaLibrary(root)
            settings = load_display(root)
        except (ValueError, OSError) as error:
            self.config_error = str(error)
            media = MediaLibrary.defaults(root)
            settings = dict(DEFAULT_DISPLAY)
            # Preserve video-only preview when still/display configuration fails,
            # and keep invalid video mappings blocked until the user fixes them.
            try:
                self._fallback_media = load_media(root / 'media_config.json')
            except (ValueError, OSError):
                self._fallback_media = {}
        engine = StripEngine(media, settings)
        super().__init__(engine)
        engine.setParent(self)
        self.setWindowTitle('三屏预览 · 左尾帧 / 中视频 / 右首帧（F11全屏）')
        self.resize(1200, 340)
        self.escape.connect(self.showNormal)
        if self.config_error:
            self.message('素材或显示配置错误：' + self.config_error)

    @property
    def media(self):
        if self._fallback_media is not None:
            return self._fallback_media
        return {n: item.video for n, item in self.engine.media.items.items()}

    def play(self, path, n):
        self.engine.media.items[n].video = Path(path)
        self.engine.select(n)

    def message(self, text):
        self.engine.message(text)

    def shutdown(self):
        self.engine.shutdown()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.hide()
        e.ignore()


def screen_geometries(screens):
    return [(s.geometry().x(), s.geometry().y(), s.geometry().width(), s.geometry().height())
            for s in screens]


def screen_label(screen, i):
    rect = screen.geometry()
    native_w = round(rect.width() * screen.devicePixelRatio())
    native_h = round(rect.height() * screen.devicePixelRatio())
    return f'程序屏幕{i+1} · {screen.name()} · {native_w}×{native_h}'


class Outputs(QObject):
    note = Signal(str)

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.windows = []
        self.ids = []
        QApplication.instance().screenRemoved.connect(self._removed)

    def activate(self, indices):
        screens = QApplication.screens()
        validate_screens(indices, screen_geometries(screens))
        self.hide()
        self.ids = [screens[i] for i in indices]
        for slot, i in enumerate(indices):
            view = StripView(self.engine, slot)
            view.setWindowTitle(['左屏 · 尾帧', '中屏 · 视频', '右屏 · 首帧'][slot])
            view.escape.connect(self.hide)
            view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
            view.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            view.winId()  # Create a native window handle before assigning its screen.
            view.windowHandle().setScreen(screens[i])
            view.setGeometry(screens[i].geometry())
            view.showFullScreen()
            self.windows.append(view)
        self.note.emit('三屏输出已打开；任一输出窗口按Esc可退出三屏全屏。')

    def hide(self):
        for w in self.windows:
            w.hide()
            w.deleteLater()
        self.windows = []
        self.ids = []

    def _removed(self, screen):
        if screen in self.ids:
            self.hide()
            self.note.emit('输出屏幕已断开：已退出三屏全屏，电脑预览保留。重新接好后打开三屏输出设置。')


class MediaDialog(QDialog):
    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.library = library
        self.setWindowTitle('素材设置 · 12个视频 / 12张首帧 / 12张尾帧')
        self.resize(1060, 650)
        box = QVBoxLayout(self)
        tip = QLabel('逐行选择自己的文件，不必改名。也可批量导入文件夹：编号01至12，例如01.png或01_first.png。\n首帧＝视频开始画面；尾帧＝视频结束画面。保存后不会移动或覆盖素材文件。')
        tip.setWordWrap(True)
        box.addWidget(tip)
        row = QHBoxLayout()
        for label, kind in [('选择视频文件夹', 'video'), ('选择首帧文件夹', 'first'), ('选择尾帧文件夹', 'last')]:
            b = QPushButton(label)
            b.clicked.connect(lambda _, k=kind: self.import_folder(k))
            row.addWidget(b)
        box.addLayout(row)
        self.table = QTableWidget(12, 4)
        self.table.setHorizontalHeaderLabels(['编号', '视频', '首帧图片', '尾帧图片'])
        self.table.setColumnWidth(0, 115)
        for c in (1, 2, 3):
            self.table.setColumnWidth(c, 280)
        self.table.setWordWrap(True)
        self.table.cellDoubleClicked.connect(self.choose)
        for n, item in library.items.items():
            index = QTableWidgetItem(f'{n:02} {NAMES[n-1]}')
            index.setFlags(index.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(n - 1, 0, index)
            for col, kind in enumerate(['video', 'first', 'last'], 1):
                self.table.setItem(n - 1, col, QTableWidgetItem(portable_path(library.root, getattr(item, kind))))
            self.table.setRowHeight(n - 1, 38)
        box.addWidget(self.table)
        box.addWidget(QLabel('双击视频/图片的格子选择文件，也可以直接修改路径。'))
        self.report = QLabel()
        self.report.setWordWrap(True)
        box.addWidget(self.report)
        row = QHBoxLayout()
        b = QPushButton('检查36个素材文件')
        b.clicked.connect(self.check)
        row.addWidget(b)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        box.addLayout(row)
        self.check()

    def choose(self, row, col):
        if col == 0:
            return
        kind = ['video', 'first', 'last'][col - 1]
        path, _ = QFileDialog.getOpenFileName(self, '选择' + ['视频', '首帧', '尾帧'][col - 1],
            str(self.library.root), '视频 (*.mp4 *.mov *.mkv *.m4v)' if kind == 'video'
            else '图片 (*.png *.jpg *.jpeg *.webp *.bmp)')
        if path:
            self.table.item(row, col).setText(portable_path(self.library.root, path))
            self.check()

    def import_folder(self, kind):
        folder = QFileDialog.getExistingDirectory(self, '选择文件夹', str(self.library.root))
        if not folder:
            return
        try:
            files = tuple(Path(folder).iterdir())
            matches = [(n, numbered_file(folder, n, kind, files=files)) for n in range(1, 13)]
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, '文件夹导入', str(e))
            return
        col = ['video', 'first', 'last'].index(kind) + 1
        for n, path in matches:
            if path:
                self.table.item(n - 1, col).setText(portable_path(self.library.root, path))
        self.check()
        count = sum(path is not None for _, path in matches)
        if count < 12:
            QMessageBox.information(self, '文件夹导入',
                f'匹配到{count}/12个文件。其余文件请双击对应格子逐个选择；程序不会猜测没有编号的文件顺序。')

    def rows(self):
        from screen_logic import MediaItem
        return {n: MediaItem(*[resolve_path(self.library.root, self.table.item(n - 1, c).text())
                              for c in (1, 2, 3)]) for n in range(1, 13)}

    def check(self):
        try:
            items = self.rows()
            bad = []
            for n, item in items.items():
                for col, kind in enumerate(['video', 'first', 'last'], 1):
                    p = getattr(item, kind)
                    valid = p.is_file() and (kind == 'video' or not QImage(str(p)).isNull())
                    self.table.item(n - 1, col).setBackground(QColor('#ffffff' if valid else '#ffe1dd'))
                    if not valid:
                        bad.append(f'{n:02}{dict(video="视频", first="首帧", last="尾帧")[kind]}')
            self.report.setText('36个素材路径检查通过（视频是否能解码还需播放测试）。' if not bad else
                                '尚未设置或无法读取：' + '、'.join(bad))
        except (ValueError, OSError) as e:
            self.report.setText(str(e))

    def save(self):
        old = self.library.items
        try:
            self.library.items = self.rows()
            self.library.save()
        except (ValueError, OSError) as e:
            self.library.items = old
            QMessageBox.warning(self, '保存失败', str(e))
            return
        self.accept()


class ScreenDialog(QDialog):
    def __init__(self, settings, root, parent=None):
        super().__init__(parent)
        self.settings = dict(settings)
        self.root = root
        self.indices = None
        self.labels = []
        self.setWindowTitle('三屏输出设置')
        box = QVBoxLayout(self)
        self.tip = QLabel('选择左、中、右分别输出到哪块屏幕。程序编号可能与Windows编号不同，可点击“显示屏幕编号”核对。')
        self.tip.setWordWrap(True)
        box.addWidget(self.tip)
        self.combos = []
        for text in ['左屏：前一个尾帧', '中屏：当前视频', '右屏：后一个首帧']:
            row = QHBoxLayout()
            row.addWidget(QLabel(text))
            combo = QComboBox()
            row.addWidget(combo, 1)
            self.combos.append(combo)
            box.addLayout(row)
        row = QHBoxLayout()
        b = QPushButton('刷新屏幕列表')
        b.clicked.connect(self.refresh)
        row.addWidget(b)
        b = QPushButton('显示屏幕编号（5秒）')
        b.clicked.connect(self.identify)
        row.addWidget(b)
        box.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel('交叠叠化时间（毫秒，固定）'))
        self.ms = QSpinBox()
        self.ms.setRange(200, 3000)
        self.ms.setValue(1500)
        self.ms.setEnabled(False)
        row.addWidget(self.ms)
        row.addWidget(QLabel('合成画质'))
        self.quality = QComboBox()
        self.quality.addItem('1080p', 1080)
        self.quality.addItem('720p（卡顿时选择）', 720)
        self.quality.setCurrentIndex(0 if settings['canvas_height'] == 1080 else 1)
        row.addWidget(self.quality)
        box.addLayout(row)
        self.loop = QCheckBox('中屏循环播放（取消时播完停在尾帧）')
        self.loop.setChecked(settings['loop_video'])
        box.addWidget(self.loop)
        row = QHBoxLayout()
        b = QPushButton('仅保存设置')
        b.clicked.connect(lambda: self.save(False))
        row.addWidget(b)
        b = QPushButton('保存并打开三屏全屏')
        b.clicked.connect(lambda: self.save(True))
        row.addWidget(b)
        b = QPushButton('取消')
        b.clicked.connect(self.reject)
        row.addWidget(b)
        box.addLayout(row)
        self.refresh()

    def refresh(self):
        screens = QApplication.screens()
        saved = self.settings.get('screens', [])
        primary = QApplication.primaryScreen()
        candidates = [i for i, s in enumerate(screens) if s is not primary]
        if len(candidates) < 3:
            candidates = list(range(len(screens)))
        candidates.sort(key=lambda i: (screens[i].geometry().x(), screens[i].geometry().y()))
        for slot, combo in enumerate(self.combos):
            combo.clear()
            combo.addItem('暂不指定', -1)
            for i, s in enumerate(screens):
                combo.addItem(screen_label(s, i), i)
            match = None
            if slot < len(saved) and isinstance(saved[slot], dict):
                item = saved[slot]
                for i, s in enumerate(screens):
                    if s.name() == item.get('name') and (not item.get('serial') or s.serialNumber() == item['serial']):
                        match = i
                        break
            if match is None and len(candidates) >= 3:
                match = candidates[slot]
            combo.setCurrentIndex(combo.findData(match if match is not None else -1))
        self.tip.setText(f'目前检测到{len(screens)}块独立桌面屏幕（含笔记本内屏）。左、中、右要选择三块不同屏幕。\n程序编号可能与Windows编号不同，请点“显示屏幕编号”核对。')

    def identify(self):
        self.clear_labels()
        for i, screen in enumerate(QApplication.screens()):
            label = QLabel(f'程序屏幕 {i+1}\n{screen.name()}')
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet('background:#162035;color:white;font-size:40px;padding:40px;')
            label.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            label.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            label.winId()
            label.windowHandle().setScreen(screen)
            rect = screen.availableGeometry()
            label.resize(min(650, rect.width()), min(230, rect.height()))
            label.move(rect.center() - label.rect().center())
            label.show()
            self.labels.append(label)
        QTimer.singleShot(5000, self.clear_labels)

    def clear_labels(self):
        for label in self.labels:
            label.close()
            label.deleteLater()
        self.labels = []

    def save(self, activate):
        indices = [c.currentData() for c in self.combos]
        screens = QApplication.screens()
        if activate:
            try:
                validate_screens(indices, screen_geometries(screens))
            except ValueError as e:
                QMessageBox.warning(self, '三屏尚未就绪', str(e))
                return
        result = dict(self.settings)
        result.update(transition_ms=self.ms.value(), canvas_height=self.quality.currentData(),
                      loop_video=self.loop.isChecked())
        result['screens'] = [{'name': screens[i].name(), 'serial': screens[i].serialNumber()}
                             if isinstance(i, int) and 0 <= i < len(screens) else {} for i in indices]
        try:
            save_display(self.root, result)
        except OSError as e:
            QMessageBox.warning(self, '保存失败', str(e))
            return
        self.settings = result
        self.indices = indices if activate else None
        self.clear_labels()
        self.accept()

    def reject(self):
        self.clear_labels()
        super().reject()
