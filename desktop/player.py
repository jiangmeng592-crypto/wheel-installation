import sys
import time
import queue
from pathlib import Path
import serial
from serial.tools import list_ports
from PySide6.QtCore import QThread, Signal, QTimer
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QComboBox, QLabel, QPlainTextEdit, QGridLayout, QDialog, QMessageBox)
from protocol import parse_line, EventGate, NAMES
from screen_logic import wrap
from three_screen import Output, Outputs, MediaDialog, ScreenDialog

ROOT = Path(__file__).resolve().parent

class SerialWorker(QThread):
    event = Signal(dict)
    note = Signal(str)
    connected = Signal(bool)
    def __init__(self, port):
        super().__init__()
        self.port = port
        self.out = queue.Queue()
        self.running = True
    def send(self, cmd):
        self.out.put(cmd)
    def stop(self):
        self.running = False
    def run(self):
        s = None
        try:
            # Opening CH340 commonly resets ESP32; never HOME automatically on reconnect.
            s = serial.Serial(self.port, 115200, timeout=0.05, write_timeout=0.3)
            self.connected.emit(True)
            ping = status = 0.0
            buf = bytearray()
            dropping = False
            while self.running:
                now = time.monotonic()
                if now-ping >= 0.5:
                    s.write(b'PING\n'); ping = now
                if now-status >= 1:
                    s.write(b'STATUS\n'); status = now
                for _ in range(16):
                    try:
                        cmd = self.out.get_nowait()
                    except queue.Empty:
                        break
                    s.write((cmd+'\n').encode('ascii'))
                for b in s.read(min(max(s.in_waiting, 1), 4096)):
                    if b == 10:
                        if not dropping:
                            d = parse_line(bytes(buf))
                            if d: self.event.emit(d)
                        buf.clear(); dropping = False
                    elif not dropping:
                        if len(buf) < 4096: buf.append(b)
                        else: buf.clear(); dropping = True
        except (serial.SerialException, OSError) as e:
            self.note.emit(f'串口错误：{e}')
        finally:
            if s:
                try: s.write(b'STOP\n')
                except (serial.SerialException, OSError): pass
                s.close()
            self.connected.emit(False)

class Control(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('十二因缘 · 手动回零版 · HS-04N')
        self.resize(850, 700)
        self.worker = None; self.online = False; self.last_rx=0; self.gate=EventGate()
        self.display = Output(ROOT); self.display.show()
        self.outputs = Outputs(self.display.engine, self)
        box = QVBoxLayout(self)
        self.state = QLabel('手动对齐内圈 A 位后点击“确认 A 位并运行”；核对 A 标签成功后开始响应外圈。回零开关不参与定位。')
        self.state.setWordWrap(True); box.addWidget(self.state)
        row = QHBoxLayout(); self.ports = QComboBox(); row.addWidget(self.ports)
        refresh = QPushButton('刷新串口'); refresh.clicked.connect(self.refresh); row.addWidget(refresh)
        self.connect_btn = QPushButton('连接'); self.connect_btn.clicked.connect(self.toggle); row.addWidget(self.connect_btn)
        box.addLayout(row)
        row = QHBoxLayout()
        for label, cmd in [('确认 A 位并运行','HOME'),('停止','STOP'),('清除故障（不启动）','RESET'),('查看已录标签','TAGS'),('读取统计','NFCSTATS')]:
            b=QPushButton(label);b.clicked.connect(lambda _,c=cmd:self.send(c));row.addWidget(b)
        box.addLayout(row)
        row=QHBoxLayout();self.slot=QComboBox()
        for n in range(1,13):self.slot.addItem(f'第三层 {n:02} · {NAMES[n-1]}',f'OUTER {n}')
        for c in 'ABCDEF':self.slot.addItem(f'第二层 {c}',f'INNER {c}')
        row.addWidget(self.slot)
        b=QPushButton('录入：点击后靠近该标签');b.clicked.connect(lambda:self.send('ENROLL '+self.slot.currentData()));row.addWidget(b)
        b=QPushButton('取消录入');b.clicked.connect(lambda:self.send('CANCEL'));row.addWidget(b);box.addLayout(row)
        row=QHBoxLayout()
        for label,cmd in [('空载点动 −100脉冲','JOG -100'),('空载点动 +100脉冲','JOG 100')]:
            b=QPushButton(label);b.clicked.connect(lambda _,c=cmd:self.send(c));row.addWidget(b)
        box.addLayout(row)
        row=QHBoxLayout()
        for label,cmd in [('空载电机一圈 -3200脉冲','JOG -3200'),('空载电机一圈 +3200脉冲','JOG 3200')]:
            b=QPushButton(label);b.clicked.connect(lambda _,c=cmd:self.send(c));row.addWidget(b)
        box.addLayout(row)
        row=QHBoxLayout()
        for label, callback in [('素材设置（首帧/尾帧）', self.configure_media),
                                ('三屏预览窗口', self.show_preview),
                                ('三屏输出设置', self.fullscreen),
                                ('退出三屏全屏', self.outputs.hide)]:
            b=QPushButton(label);b.clicked.connect(callback);row.addWidget(b)
        box.addLayout(row)
        box.addWidget(QLabel('下面按钮仅供断开串口后的离线三屏预览；连接硬件后由SELECT指令切换：'))
        grid=QGridLayout();self.previews=[]
        for n in range(1,13):
            b=QPushButton(f'{n:02} {NAMES[n-1]}');b.clicked.connect(lambda _,i=n:self.preview(i));grid.addWidget(b,(n-1)//6,(n-1)%6);self.previews.append(b)
        box.addLayout(grid)
        row=QHBoxLayout()
        for label, direction in [('← 前一个（淡出淡入）', -1), ('后一个（淡出淡入） →', 1)]:
            b=QPushButton(label);b.clicked.connect(lambda _,d=direction:self.step_preview(d));row.addWidget(b);self.previews.append(b)
        box.addLayout(row)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(500);box.addWidget(self.log)
        self.display.engine.note.connect(self.log.appendPlainText)
        self.outputs.note.connect(self.log.appendPlainText)
        if self.display.config_error:self.log.appendPlainText(self.display.config_error)
        missing=self.display.engine.media.missing()
        if missing:self.log.appendPlainText(f'有{len(missing)}个素材未设置。请打开“素材设置”导入自己的12张首帧和12张尾帧。')
        self.refresh()
        self.watch=QTimer(self);self.watch.timeout.connect(self.check_link);self.watch.start(500)
    @property
    def media(self):
        return self.display.media

    def refresh(self):
        self.ports.clear()
        for p in list_ports.comports():self.ports.addItem(f'{p.device} · {p.description}',p.device)
    def toggle(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop();return
        port=self.ports.currentData()
        if not port:self.log.appendPlainText('没有串口：检查数据线、CH340驱动及USB连接。');return
        self.gate=EventGate();self.last_rx=time.monotonic()
        self.worker=SerialWorker(port);self.worker.event.connect(self.on_event);self.worker.note.connect(self.log.appendPlainText)
        self.worker.connected.connect(self.connection);self.worker.start()
    def connection(self, ok):
        self.online=ok;self.connect_btn.setText('断开' if ok else '连接')
        for b in self.previews:b.setEnabled(not ok)
        if not ok:self.state.setText('连接已断开；重连后需要手动对齐 A 位并确认。');self.display.message('装置连接已断开')
    def send(self, cmd):
        if self.online and self.worker:
            self.worker.send(cmd);self.log.appendPlainText('> '+cmd)
            if cmd=='STOP':self.display.message('已请求停止装置')
        else:self.log.appendPlainText('请先连接串口。')
    def check_link(self):
        if self.online and time.monotonic()-self.last_rx>4:
            self.state.setText('控制板无响应；已请求停止并断开。')
            self.worker.stop();self.display.message('控制板无响应')
    def on_event(self,d):
        self.last_rx=time.monotonic()
        if not self.gate.accept(d):return
        event=d['event']
        if event=='STATUS':
            self.state.setText(f"状态 {d.get('mode')} · 故障 {d.get('fault') or '无'} · NFC外/内 {d.get('outerReady')}/{d.get('innerReady')} · 手动回零（无需回零开关） · 停止按钮 {d.get('stop')} · 接口确认 {d.get('interfaceConfirmed')} · 机械确认 {d.get('mechanicsConfirmed')} · 接口 {d.get('interfaceProfile','旧固件')} · 脉冲宽度 {d.get('stepActiveUs','—')}µs")
        else:self.log.appendPlainText(str(d))
        if event=='SELECT':self.preview(d['outer'],live=True)
        elif event=='FAULT':self.display.message('装置已停止：'+d.get('code','未知原因'))
        elif event=='BOOT':self.display.message('控制板已重启，请手动对齐 A 位并确认')
    def preview(self,n,live=False):
        if self.online and not live:return
        if n in self.media:self.display.play(self.media[n],n)
    def step_preview(self, direction):
        if self.online:return
        engine=self.display.engine
        n=engine.requested or engine.current or (12 if direction==1 else 2)
        self.preview(wrap(n+direction))
    def show_preview(self):
        self.display.showNormal();self.display.show();self.display.raise_()
    def configure_media(self):
        dialog=MediaDialog(self.display.engine.media,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.display._fallback_media = None
            self.display.engine.reload()
            self.log.appendPlainText('素材映射已保存；首帧、尾帧按所选文件显示。')
    def fullscreen(self):
        dialog=ScreenDialog(self.display.engine.settings,ROOT,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.display.engine.reload(settings=dialog.settings)
            if dialog.indices is not None:
                try:self.outputs.activate(dialog.indices)
                except ValueError as error:QMessageBox.warning(self,'三屏输出',str(error))
    def closeEvent(self,e):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            if not self.worker.wait(1500):e.ignore();return
        self.outputs.hide();self.display.shutdown();self.display.hide();e.accept()

if __name__=='__main__':
    app=QApplication(sys.argv);panel=Control();panel.show();sys.exit(app.exec())
