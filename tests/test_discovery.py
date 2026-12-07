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

# The cable must stay in use when its announcements arrive late / are missed.
link2 = E.LinkMonitor(dict(pc), d_pc)
d_pc.seen.clear(); d_pc.seen["169.254.48.96"] = ("iMac", time.time())
answer = {"169.254.48.96": "iMac", "10.0.10.125": "iMac"}
E.ping = lambda ip, port, timeout=0.8: answer.get(ip)
link2.cfg["peer_addresses"] = [{"address": "10.0.10.125", "label": "Wi-Fi"}]
first = link2.check_once()["label"]
d_pc.seen["169.254.48.96"] = ("iMac", time.time() - 30)      # announcements stopped arriving for 30 s
labels = [link2.check_once()["label"] for _ in range(5)]
print("cable kept while announcements are late:", first, labels)
assert first == "Ethernet cable" and set(labels) == {"Ethernet cable"}
del answer["169.254.48.96"]                                    # cable really unplugged
after = [link2.check_once()["label"] for _ in range(3)]
print("cable unplugged -> after 3 misses:", after)
assert after[-1] == "Wi-Fi"
answer["169.254.48.96"] = "iMac"                               # cable back -> switch back right away
print("cable back:", link2.check_once()["label"])
E.ping = real
print("NO FLAPPING OK")
