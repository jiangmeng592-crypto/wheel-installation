# Wheel Installation · 石油污染与轮回

**An interactive installation about the traces left behind by an oil spill.**

When oil-soaked hair sinks to the seabed, the surface looks clean again. Where did the pollution go?

Visitors turn a physical wheel to explore twelve animated scenes across three screens. The film follows petroleum from a blind driller’s well to a tree bearing fruit. People dance at the harvest while an otter is struck by an arrow of oil and seawater. Hair, once an object of personal care, becomes a tool for cleaning the sea. As the strands darken and sink, the film asks what counts as a successful cleanup.

[Interaction](#interaction) · [Windows setup](#windows-setup) · [Media](#media) · [Source guide](#source-guide) · [中文简介](#中文简介)

## Interaction

The wheel borrows its circular structure from the Buddhist Twelve Nidanas and Six Realms. A fixed centre anchors two moving rings. The visitor turns the outer ring to choose a scene. A motor positions the inner ring at the corresponding realm. Visitors can enter the story anywhere, reverse direction or turn from the ending back to the first act of extraction.

| Left screen | Centre screen | Right screen |
| --- | --- | --- |
| Final frame of the previous scene | Selected animation | First frame of the next scene |
| Scene 11 ends | Scene 12 plays | Scene 01 begins |

All three views crossfade in place for **1.5 seconds**. The incoming image appears as the outgoing image fades. The centre video starts once its first frame is fully visible.

### From a turn to a scene

1. The ESP32 accepts an outer NFC tag after a stable reading of at least 600 ms.
2. It sends a `SELECT` event over USB serial and calculates the shortest rotation to the target sector. The screen transition can begin while the inner ring moves.
3. A second NFC reader verifies arrival. If the visitor makes several selections during motion, the controller completes and verifies the move before processing the latest stable choice.

| Outer scene | 01–02 | 03–04 | 05–06 | 07–08 | 09–10 | 11–12 |
| --- | --- | --- | --- | --- | --- | --- |
| Inner sector | E | B | A | C | F | D |

This mapping belongs to the artwork. Moving from 01 to 02 changes the film while the inner ring stays at E. Moving from 02 to 03 changes both the film and the alignment.

## Windows setup

Open [desktop](desktop/) on a Windows computer with Python 3.11 or 3.12 and the Python launcher installed. Run setup once, then choose the entry point for your task.

| File in desktop | When to use it |
| --- | --- |
| [01_Setup_Windows.bat](desktop/01_Setup_Windows.bat) | Create a local Python environment and install PySide6 and pyserial. |
| [02_Run_Installation.bat](desktop/02_Run_Installation.bat) | **Main application.** Connect to the physical wheel or stay disconnected to preview numbered scenes. |
| [03_Offline_Simulator.bat](desktop/03_Offline_Simulator.bat) | Explore a virtual wheel and its mapping without connecting a controller. |
| [04_Run_Desktop_Tests.bat](desktop/04_Run_Desktop_Tests.bat) | Run automated desktop tests, including offscreen Qt rendering and video decoding. |

For a first preview, add local media, open **02**, leave the serial port disconnected and select scene 01. Then select 12 to check that the right screen wraps to 01. For three independent monitors, use Windows extended desktop mode and assign each view under **三屏输出设置**.

## Media

The original artwork is excluded from this source package. Copy your local media into [desktop/media](desktop/media/) or assign your own files under **素材设置**. The small clip in the test fixtures is used only for decoder tests.

| Scene | Animation | First frame | Final frame |
| --- | --- | --- | --- |
| 01 | `01.mp4` | `011.png` | `012.png` |
| 02 | `02.mp4` | `021.png` | `022.png` |
| 12 | `12.mp4` | `121.png` | `122.png` |

A complete set contains 12 videos and 24 stills. The supplied JSON files use relative paths. Review them before committing changes made through the media dialog, which can save local paths.

## Physical setup

The original installation uses a classic dual-core ESP32, two PN532 readers, an HS-04N interface, a DM542J stepper driver and a geared inner ring. The controller uses 115200 baud.

1. Open [WheelController.ino](firmware/WheelController/WheelController.ino) in Arduino IDE with Arduino-ESP32 3.x and Adafruit PN532 installed. Review [Config.h](firmware/WheelController/Config.h) before uploading. Both hardware confirmation flags are enabled for the original installation. Check wiring, polarity, gearing and the stop input before using another build.
2. Launch **02**, connect the serial port and check the saved tags with **查看已录标签**. On a new controller, register the 12 outer tags and six inner tags A–F.
3. With motion stopped and the drive released, align the centre of A with the physical reference mark. Clear the moving parts before clicking **确认 A 位并运行**. The controller verifies A without seeking a switch. Once verified, a visible outer tag can trigger motion immediately.

The inner NFC tag identifies a sector. The physical reference mark determines its exact centre. Repeat manual alignment after a controller reset.

## Source guide

| File | Responsibility |
| --- | --- |
| [Controller.cpp](firmware/WheelController/Controller.cpp) | NFC polling, motion states, position verification and serial events |
| [Logic.h](firmware/WheelController/Logic.h) | Scene mapping, shortest rotation, pulse generation and tag filtering |
| [player.py](desktop/player.py) | Operator controls and serial connection |
| [protocol.py](desktop/protocol.py) | Event validation and duplicate filtering |
| [three_screen.py](desktop/three_screen.py) | Shared canvas, crossfade, decoding and monitor outputs |
| [screen_logic.py](desktop/screen_logic.py) | Media paths, neighbouring scenes and display configuration |

Run `bash tests/run_tests.sh` from the repository root with Bash, Python 3 and a C++17-capable g++ compiler. These tests simulate the controller and check the serial protocol. Use **04** separately for desktop tests. Physical alignment and monitor assignment require an on-site check.

## 中文简介

《石油污染与轮回》以佛教十二因缘与六道轮回为叙事结构，将石油开采、日常消费、海洋污染与毛发吸油串联成十二段动画。吸满石油的头发逐渐沉入海底，海面重新清澈。作品借这一幕追问，当污染离开视线，我们如何判断净化已经完成？

观众转动外圈选择片段，内圈自动对准对应的六道区域。左屏定格上一段的尾帧，中屏播放当前动画，右屏预示下一段的开始。观众转到第十二段时，第一段的开采画面已经出现在右侧。

首次安装运行 **01**，现场联调和三屏预览使用 **02**，虚拟轮盘演示使用 **03**，自动测试使用 **04**。原作素材需自行放入 `desktop/media/`。实机启动前请先手动对齐内圈 A 位。
