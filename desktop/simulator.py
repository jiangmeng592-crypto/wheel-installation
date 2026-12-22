"""Desktop-only wheel preview. Never creates a hardware/serial connection."""
import math
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QComboBox, QGridLayout, QHBoxLayout,
    QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from three_screen import Output  # shared playback without importing serial control
from protocol import NAMES, REALMS
from simulator_logic import REALM_NAMES, REALM_ORDER, Simulation, outer_at_pointer

GOLD = '#e9c477'
BACKGROUND = '#101820'


def point(radius, clockwise):
    a = math.radians(clockwise)
    return QPointF(radius * math.sin(a), -radius * math.cos(a))


def sector_path(inside, outside, centre, width):
    # A sampled closed annular wedge avoids QPainter angle-system ambiguity.
    path = QPainterPath()
    steps = max(12, int(width / 2))
    pts = [point(outside, centre - width / 2 + width * i / steps)
           for i in range(steps + 1)]
    pts += [point(inside, centre + width / 2 - width * i / steps)
            for i in range(steps + 1)]
    path.moveTo(pts[0])
    for p in pts[1:]:
        path.lineTo(p)
    path.closeSubpath()
    return path


class Wheel(QWidget):
    selected = Signal(int)

    def __init__(self, model):
        super().__init__()
        self.model = model
        self.hover = None
        self.setMouseTracking(True)
        self.setMinimumSize(380, 390)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip('点击第三层外圈的任意一份，模拟手动将它转到上方指针')

    def geometry_values(self):
        return (self.width() / 2, self.height() / 2 + 7,
                min(self.width() / 2 - 20, self.height() / 2 - 43))

    def hit(self, pos):
        cx, cy, r = self.geometry_values()
        x, y = pos.x() - cx, pos.y() - cy
        if r * .765 <= math.hypot(x, y) <= r:
            return outer_at_pointer(x, y, self.model.outer_rotation)
        return None

    def mouseMoveEvent(self, e):
        self.hover = self.hit(e.position())
        self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            n = self.hit(e.position())
            if n is not None:
                self.selected.emit(n)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy, r = self.geometry_values()
        p.translate(cx, cy)
        label_size = max(9, min(12, int(r / 19)))
        font = QFont('Microsoft YaHei', label_size)
        p.setFont(font)
        for n in range(1, 13):
            centre = (n - 1) * 30 + self.model.outer_rotation
            fill = '#2a3540' if n % 2 else '#23303b'
            if n == self.hover and not self.model.stopped:
                fill = '#46576a'
            if n == self.model.outer:
                fill = '#957644'
            p.setPen(QPen(QColor('#536170'), 1))
            p.setBrush(QColor(fill))
            p.drawPath(sector_path(r * .765, r, centre, 30))
            loc = point(r * .875, centre)
            p.setPen(QColor('#fff4db' if n == self.model.outer else '#dce3ea'))
            p.drawText(QRectF(loc.x() - 40, loc.y() - 22, 80, 44),
                       Qt.AlignmentFlag.AlignCenter, f'{n:02}\n{NAMES[n-1]}')
        for i, realm in enumerate(REALM_ORDER):
            centre = i * 60 + self.model.angle
            fill = '#233f43' if i % 2 else '#29494a'
            if realm == self.model.target:
                fill = '#477b69'
            p.setPen(QPen(QColor('#679082'), 1))
            p.setBrush(QColor(fill))
            p.drawPath(sector_path(r * .25, r * .75, centre, 60))
            loc = point(r * .49, centre)
            p.setPen(QColor('#eef7ed'))
            p.drawText(QRectF(loc.x() - 42, loc.y() - 23, 84, 46),
                       Qt.AlignmentFlag.AlignCenter, f'{realm}\n{REALM_NAMES[realm]}')
        p.setBrush(QColor('#101c25'))
        p.setPen(QPen(QColor(GOLD), 2))
        p.drawEllipse(QPointF(0, 0), r * .25, r * .25)
        p.setPen(QColor(GOLD))
        p.drawText(QRectF(-55, -30, 110, 60), Qt.AlignmentFlag.AlignCenter,
                   '第一层\n固定不动')
        p.setPen(QPen(QColor(GOLD), 1.5, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(0, -r * .28), QPointF(0, -r - 4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(GOLD))
        p.drawPolygon(QPolygonF([QPointF(-9, -r-14), QPointF(9, -r-14),
                                 QPointF(0, -r+6)]))
        p.setPen(QColor(GOLD))
        p.drawText(QRectF(-100, -r-39, 200, 22), Qt.AlignmentFlag.AlignCenter, '固定识别方向')
        p.setPen(QColor('#9aabb9'))
        p.drawText(QRectF(-r, r+13, 2*r, 24), Qt.AlignmentFlag.AlignCenter,
                   '外圈：手动选择 12份 · 内圈：自动对应 6份')


class Simulator(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('十二因缘 · 电脑模拟联动（不连接硬件）')
        self.resize(1140, 820)
        self.model = Simulation()
        self.last_tick = time.monotonic()
        self.setStyleSheet('''
            QWidget {background:#101820; color:#e6ecef; font-family:"Microsoft YaHei"; font-size:13px;}
            QPushButton {background:#263440; border:1px solid #4a5a66; border-radius:6px; padding:9px;}
            QPushButton:hover {background:#3d5060;}
            QPushButton:checked {background:#957644; border-color:#e9c477; color:white;}
            QPushButton:disabled {color:#71808b; background:#1b252d;}
            QComboBox {background:#263440; padding:7px; border:1px solid #4a5a66;}
            QPlainTextEdit {background:#0b1218; border:1px solid #34424e; padding:6px;}
        ''')
        layout = QVBoxLayout(self)
        title = QLabel('十二因缘 · 电脑模拟联动')
        title.setStyleSheet('font-size:24px; font-weight:600; color:#e9c477;')
        layout.addWidget(title)
        explanation = QLabel('点击外圈或下方编号，模拟手动转盘。绿色内盘自动对位，右侧预览左尾帧、中视频、右首帧的联动与叠化。')
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        bar = QHBoxLayout()
        stop = QPushButton('停止模拟')
        stop.setStyleSheet('background:#74453f;')
        stop.clicked.connect(self.stop)
        reset = QPushButton('模拟回零／重新开始')
        reset.clicked.connect(self.reset)
        bar.addWidget(stop)
        bar.addWidget(reset)
        bar.addStretch()
        bar.addWidget(QLabel('动画速度'))
        self.speed = QComboBox()
        for label, multiplier in [('1× 调试时间参考', 1.0), ('3× 演示', 3.0), ('6× 演示', 6.0)]:
            self.speed.addItem(label, multiplier)
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(lambda _: setattr(self.model, 'speed', self.speed.currentData()))
        bar.addWidget(self.speed)
        layout.addLayout(bar)
        body = QHBoxLayout()
        self.wheel = Wheel(self.model)
        self.wheel.selected.connect(self.select)
        body.addWidget(self.wheel, 6)
        right = QVBoxLayout()
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setMinimumHeight(86)
        self.state.setStyleSheet('background:#1e2a34; padding:12px; border-radius:8px; font-size:15px;')
        right.addWidget(self.state)
        self.video_title = QLabel('视频：等待选择')
        self.video_title.setStyleSheet('color:#e9c477; font-size:16px;')
        right.addWidget(self.video_title)
        self.display = Output()
        self.display.setMinimumSize(300, 220)
        right.addWidget(self.display, 1)
        self.notice = QLabel('默认6×仅用于加快演示；动画和到位核对是模拟，不验证实际电机、NFC或回零。')
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet('color:#a6b4bf;')
        right.addWidget(self.notice)
        body.addLayout(right, 5)
        layout.addLayout(body, 1)
        grid = QGridLayout()
        self.buttons = []
        for n in range(1, 13):
            b = QPushButton(f'{n:02} {NAMES[n-1]} → {REALMS[n-1]}')
            b.setCheckable(True)
            b.clicked.connect(lambda _, i=n: self.select(i))
            grid.addWidget(b, (n-1)//6, (n-1)%6)
            self.buttons.append(b)
        layout.addLayout(grid)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(250)
        self.log.setMaximumHeight(145)
        layout.addWidget(self.log)
        self.consume_events()
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    @property
    def media(self):
        return self.display.media

    def select(self, n):
        if self.model.select(n):
            self.refresh()

    def stop(self):
        self.model.stop()
        self.consume_events()
        self.refresh()

    def reset(self):
        self.model.reset()
        self.last_tick = time.monotonic()
        self.video_title.setText('视频：等待选择')
        self.display.message('模拟回零至 A 天道\n请选择外圈编号')
        self.consume_events()
        self.refresh()

    def tick(self):
        now = time.monotonic()
        dt, self.last_tick = min(now-self.last_tick, .25), now
        self.model.advance(dt)
        self.consume_events()
        self.refresh()

    def consume_events(self):
        for event in self.model.drain_events():
            kind = event['event']
            if kind == 'SELECT':
                n, realm, delta = event['outer'], event['realm'], event['turn']
                direction = '顺时针' if delta > 0 else '逆时针'
                movement = '已在目标区域，无需转动' if abs(delta) < 1e-8 else f'{direction} {abs(delta):.0f}°'
                self.log.appendPlainText(f'执行：{n:02} {NAMES[n-1]} → {realm} {REALM_NAMES[realm]}；{movement}；播放 {n:02}.mp4')
                self.video_title.setText(f'视频：{n:02} {NAMES[n-1]}')
                if n in self.media:
                    self.display.play(self.media[n], n)
                else:
                    self.display.message('视频配置无效，请检查 media_config.json')
            elif kind == 'QUEUED':
                n = event['outer']
                self.log.appendPlainText(f'等待：{n:02} {NAMES[n-1]}；完成当前转动后执行最新选择')
            elif kind == 'MOVE_DONE':
                realm = event['realm']
                self.log.appendPlainText(f'模拟对位完成：{realm} {REALM_NAMES[realm]}（未读取真实NFC）')
            elif kind == 'RESET':
                self.log.appendPlainText('模拟起点：A 天道；没有连接任何串口或硬件')
            elif kind == 'STOP':
                self.display.message('模拟已停止\n点击“模拟回零／重新开始”后继续')
                self.log.appendPlainText('模拟停止已锁定，冻结轮盘并停止播放；重新开始后才能选择')

    def refresh(self):
        m = self.model
        if m.stopped:
            text = '已停止 · 需要模拟回零后继续'
        elif m.motion:
            text = f'正在转动 → {m.target} {REALM_NAMES[m.target]}'
        elif m.settling:
            text = '等待读卡稳定 · 保持选择约0.6秒'
        else:
            text = f'已对准：{m.current_realm} {REALM_NAMES[m.current_realm]}'
        outer = '尚未选择' if m.outer is None else f'{m.outer:02} {NAMES[m.outer-1]}'
        pending = '' if m.pending is None else f'\n下一项：{m.pending:02} {NAMES[m.pending-1]}'
        self.state.setText(f'{text}\n第三层当前选择：{outer}{pending}')
        for n, b in enumerate(self.buttons, 1):
            b.setChecked(n == m.outer)
            b.setEnabled(not m.stopped)
        self.wheel.update()

    def closeEvent(self, event):
        self.timer.stop()
        self.display.shutdown()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = Simulator()
    window.show()
    sys.exit(app.exec())
