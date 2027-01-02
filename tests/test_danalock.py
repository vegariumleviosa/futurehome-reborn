import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "zigbee"))
from unittest.mock import patch
from danalock_support import Danalock, frame

EUI='1234567890abcdef' # synthetic test identity
class Port:
    def __init__(self): self.writes=[]
    def write(self,x): self.writes.append(x)

def identity(eui=EUI,slot=4): return frame(0x81,9,bytes([slot])+bytes.fromhex(eui)[::-1]+bytes(6))
def read(cluster,attr,value): return frame(0x45,0,bytes([4,1])+cluster.to_bytes(2,'big')+b'\x01\x00'+attr.to_bytes(2,'little')+b'\x00'+value)
class Tests(unittest.TestCase):
    def setUp(self):
        self.p=Port(); self.d=Danalock({1,2,3},EUI,4); self.now=1000
        p=patch('danalock_support.time.monotonic',side_effect=lambda:self.now); p.start(); self.addCleanup(p.stop)
    def tick(self): self.d.tick(self.p,True)
    def feed(self,f): self.d.receive(f,True)
    def preflight(self,state):
        self.tick(); self.assertEqual(self.p.writes[-1],frame(0x21,9,b'\x04')); self.feed(identity()); self.tick(); self.feed(read(0,5,b'\x42\x08V3-BTZBE')); self.tick(); self.feed(read(0x101,0,bytes([0x30,state])))
    def ready(self,state=1):
        self.preflight(state); self.tick(); self.feed(read(1,0x21,b'\x20\xc2'))
    def test_read_and_battery(self):
        self.ready(); self.assertEqual(self.d.snapshot(True)['battery'],97); self.assertEqual(self.d.snapshot(True)['state'],1); self.assertTrue(self.d.snapshot(True)['available']); self.assertFalse(any(f[2]==0x24 for f in self.p.writes))
    def test_unlock_once_and_verify(self):
        self.ready(); self.assertIsNotNone(self.d.request('unlock',True)); self.preflight(1); self.tick(); self.assertEqual(self.p.writes[-1],frame(0x24,1,b'\x04\x01\x01\x01')); self.now+=2; self.tick(); self.feed(read(0x101,0,b'\x30\x02')); self.assertEqual(self.d.job['status'],'confirmed'); self.assertEqual(sum(f[2]==0x24 for f in self.p.writes),1)
    def test_lock_once(self):
        self.ready(2); self.d.request('lock',True); self.preflight(2); self.tick(); self.assertEqual(self.p.writes[-1],frame(0x24,0,b'\x04\x01\x01\x01'))
    def test_already_target_no_motor(self):
        self.ready(1); self.d.request('lock',True); self.preflight(1); self.assertEqual(self.d.job['status'],'confirmed'); self.assertFalse(any(f[2]==0x24 for f in self.p.writes))
    def test_wrong_identity(self):
        self.ready(); self.d.request('unlock',True); self.tick(); self.feed(identity('0000000000000001')); self.tick(); self.assertTrue(self.d.blocked); self.assertFalse(self.d.snapshot(True)['available']); self.assertEqual(self.d.job['status'],'failed'); self.assertFalse(any(f[2]==0x24 for f in self.p.writes))
    def test_wrong_model(self):
        self.tick(); self.feed(identity()); self.tick(); self.feed(read(0,5,b'\x42\x03bad')); self.assertFalse(self.d.snapshot(True)['available']); self.assertIsNone(self.d.request('unlock',True))
    def test_timeout_never_resend_motor(self):
        self.ready(); self.d.request('unlock',True); self.preflight(1); self.tick(); self.now+=20; self.tick(); self.assertEqual(self.d.job['status'],'failed'); self.assertEqual(sum(f[2]==0x24 for f in self.p.writes),1)
    def test_pairing_rejects(self):
        self.ready(); self.assertIsNone(self.d.request('unlock',False)); self.d.tick(self.p,False); self.assertFalse(self.d.snapshot(True)['available'])
    def test_stale_state(self):
        self.ready(); self.now+=36; self.assertIsNone(self.d.request('unlock',True))
    def test_restart_no_motor(self):
        self.ready(); self.d.request('unlock',True); fresh=Danalock({1,2,3},EUI,4); self.assertFalse(fresh.snapshot(True)['available']); self.assertIsNone(fresh.job)
    def test_collision_before_motor(self):
        self.ready(); self.d.request('unlock',True); self.preflight(1); self.feed(identity('0000000000000001')); self.tick(); self.assertFalse(any(f[2]==0x24 for f in self.p.writes))
    def test_no_duplicate_request(self):
        self.ready(); self.assertIsNotNone(self.d.request('unlock',True)); self.assertIsNone(self.d.request('lock',True))
    def test_reserved_slot(self):
        with self.assertRaises(ValueError): Danalock({4},EUI,4)

    def test_empty_configuration_never_writes(self):
        with patch.dict("os.environ", {"DANALOCK_EUI": "", "DANALOCK_SLOT": ""}):
            disabled = Danalock()
            disabled.tick(self.p, True)
            self.assertIsNone(disabled.snapshot(True))
            self.assertIsNone(disabled.request("unlock", True))
            self.assertEqual(self.p.writes, [])

    def test_identity_requires_explicit_slot(self):
        with patch.dict("os.environ", {"DANALOCK_SLOT": ""}):
            with self.assertRaises(ValueError):
                Danalock(eui=EUI)

    def test_pairing_interrupts_pending_motor(self):
        self.ready()
        self.d.request("unlock", True)
        self.preflight(1)
        self.d.tick(self.p, False)
        self.assertEqual(self.d.job["status"], "failed")
        self.assertFalse(any(f[2] == 0x24 for f in self.p.writes))
