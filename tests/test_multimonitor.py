import os, sys, time, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nelyinput as N

class MultiMonitorWin:
    """Desktop 0..3840 x 0..1080, but the middle point is not on a monitor:
    Windows puts the cursor 700 px to the left of where it was asked to go."""
    def __init__(s): s.pos = (0, 0)
    def GetSystemMetrics(s, i): return {76: 0, 77: 0, 78: 3840, 79: 1080}[i]
    def SetCursorPos(s, x, y): s.pos = (x - 700, y) if (x, y) == (1920, 540) else (x, y)
    def GetCursorXY(s): return s.pos

class FakeQuartz:
    def __init__(s): s.x, s.y = 1000.0, 700.0
    def trusted(s): return True
    def bounds(s): return (0, 0, 2560, 1440)
    def cursor(s): return (s.x, s.y)
    def warp(s, x, y): s.x, s.y = x, y
    def mouse(s, t, x, y, b=0, fields=None, flags=None):
        if t in (5, 6, 7, 27): s.x, s.y = x, y
    def key(s, *a, **k): pass
    def scroll(s, *a): pass

class Link:
    def get(s): return {"address": "127.0.0.1", "label": "Ethernet cable"}

q = FakeQuartz()
mac = N.MacInputClient({"share_input": True, "edge": "left", "peer_name": "PC", "input_port": 24871}, quartz=q); mac.start()
N.INPUT_PORT = 24871
w = MultiMonitorWin()
pc = N.WinInputServer({"share_input": True, "edge": "right", "peer_name": "iMac", "this_computer_name": "PC",
                       "peer_addresses": []}, Link(), win_api=w)
threading.Thread(target=pc._conn_thread, daemon=True).start()
threading.Thread(target=pc._send_thread, daemon=True).start()
for _ in range(40):
    if pc.is_connected() and mac.is_connected(): break
    time.sleep(0.1)
pc.on_mouse(N.WM_MOUSEMOVE, 3839, 540, 0, 0)            # push past the right edge
time.sleep(0.3)
px, py = w.pos                                          # where Windows really parked it
print("PC cursor parked at", w.pos, "| remembered as", (pc.cx, pc.cy))
for _ in range(10):                                     # user keeps moving RIGHT, 5 px at a time
    pc.on_mouse(N.WM_MOUSEMOVE, px + 5, py, 0, 0)
time.sleep(0.6)
print("still on the Mac:", pc.remote and mac.active, "| Mac cursor x:", round(q.x))
assert pc.remote and mac.active and q.x > 2, "bounced back!"
print("ALL OK")
