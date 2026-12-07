import os, sys, io, queue, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nelyconnect as E, nelyclip as C
from PIL import Image

class FakeClip:                       # stands in for the Windows / Mac clipboard
    def __init__(s): s.item, s.n, s.writes = None, 0, 0
    def token(s): return s.n
    def read(s): return s.item
    def user_copies(s, kind, data): s.item, s.n = (kind, data), s.n + 1
    def write_text(s, t): s.item, s.n, s.writes = ("text", t), s.n + 1, s.writes + 1
    def write_image(s, p): s.item, s.n, s.writes = ("image", p), s.n + 1, s.writes + 1

def computer(name, port, peer_port):
    cfg = E.default_config(); cfg.update(this_computer_name=name, port=port, share_clipboard=True)
    ev = queue.Queue(); E.Receiver(cfg, ev).start()
    clip = FakeClip(); sent = []
    def st(t): sent.append(t); E.send_clip("127.0.0.1", peer_port, t, name)
    def si(p): sent.append("<image>"); E.send_clip_image("127.0.0.1", peer_port, p, name)
    sync = C.ClipSync(cfg, clip, st, si); sync.start()
    def pump():                         # what the app's UI loop does with received items
        while True:
            k, _, data = ev.get()[:3]
            if k == "clip": sync.apply("text", data)
            if k == "clipimg": sync.apply("image", data)
    threading.Thread(target=pump, daemon=True).start()
    return cfg, clip, sent

pc_cfg, pc, pc_sent = computer("PC", 24921, 24922)
mac_cfg, mac, mac_sent = computer("iMac", 24922, 24921)
time.sleep(0.6)
pc.user_copies("text", "Hola desde el PC ñ áé 🎬"); time.sleep(1.5)
print("PC -> Mac text :", mac.item)
mac.user_copies("text", "Copied on the Mac"); time.sleep(1.5)
print("Mac -> PC text :", pc.item)
buf = io.BytesIO(); Image.new("RGB", (640, 360), (20, 120, 200)).save(buf, "PNG"); png = buf.getvalue()
pc.user_copies("image", png); time.sleep(1.5)
print("PC -> Mac image:", mac.item[0], len(mac.item[1]), "bytes, identical:", mac.item[1] == png)
time.sleep(1.5)
print("sends  PC:", pc_sent, "| Mac:", mac_sent)
assert pc_sent == ["Hola desde el PC ñ áé 🎬", "<image>"] and mac_sent == ["Copied on the Mac"], "echo loop!"
pc_cfg["share_clipboard"] = False
pc.user_copies("text", "secret - sharing off"); time.sleep(1.5)
print("sharing off    :", "not sent" if mac.item[0] == "image" else "SENT?!")
assert mac.item[0] == "image"
print("ALL OK")
