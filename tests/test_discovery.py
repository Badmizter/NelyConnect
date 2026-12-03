import os, sys, queue, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nelyconnect as E
print("this machine's addresses:", E.local_addresses())
pc = E.default_config();  pc.update(this_computer_name="PC", port=24955, peer_addresses=[], peer_computer="")
mac = E.default_config(); mac.update(this_computer_name="iMac", port=24955, peer_addresses=[])
E.write_config = lambda c: None                      # don't touch the real settings file
rx = E.Receiver(mac, queue.Queue()); rx.start()       # the "iMac" answering on 24955
d_pc, d_mac = E.Discovery(pc), E.Discovery(mac)
d_pc.start(); d_mac.start()
time.sleep(5)
print("PC found:", d_pc.fresh(), "| iMac found:", d_mac.fresh())
assert "iMac" in d_pc.fresh().values() and "PC" in d_mac.fresh().values()
link = E.LinkMonitor(pc, d_pc)
a = link.check_once()
print("PC connected to:", a, "| paired with:", pc["peer_computer"])
assert a and pc["peer_computer"] == "iMac"
# a stranger running NelyConnect on the same network must be ignored once paired
d_pc.seen["10.9.9.9"] = ("Neighbour-PC", time.time())
assert all(c["address"] != "10.9.9.9" for c in link.candidates())
print("stranger ignored: True")
# one or two slow answers must not drop the link; three in a row do
real = E.ping
E.ping = lambda *x, **k: None
r1, r2, r3 = link.check_once(), link.check_once(), link.check_once()
print("after 1 miss:", bool(r1), "| 2 misses:", bool(r2), "| 3 misses:", bool(r3))
assert r1 and r2 and r3 is None
E.ping = real
print("back:", bool(link.check_once()))
print("ALL OK")

# cable beats Wi-Fi, whatever order things were found in
d = E.Discovery.__new__(E.Discovery); d.lock = __import__("threading").Lock()
d.seen = {"10.0.10.131": ("iMac", time.time()), "169.254.40.7": ("iMac", time.time())}
order = E.LinkMonitor(dict(pc, peer_addresses=[{"address": "iMac-de-Nelson.local", "label": "Wi-Fi"}]), d).candidates()
print("try order:", [(c["address"], c["label"]) for c in order])
assert order[0]["address"] == "169.254.40.7" and order[0]["label"] == "Ethernet cable"
print("CABLE FIRST OK")
