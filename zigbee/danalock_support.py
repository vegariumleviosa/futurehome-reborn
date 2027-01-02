"""Single configured UART Danalock preview. No persistent/automatic motor commands."""
import os
import re
import time
import uuid
from datetime import datetime, timezone

MODEL = 'V3-BTZBE'

def frame(kind, cmd, payload):
    data = bytes([0xaa, len(payload), kind, cmd]) + payload
    return data + bytes([-sum(data) & 255])

class Danalock:
    def __init__(self, reserved=(), eui=None, slot=None):
        self.eui = (eui if eui is not None else os.environ.get('DANALOCK_EUI', '')).lower()
        raw_slot = slot if slot is not None else os.environ.get('DANALOCK_SLOT', '')
        self.slot = int(raw_slot) if raw_slot != '' else 0
        self.enabled = bool(self.eui)
        if self.enabled and (not re.fullmatch('[0-9a-f]{16}', self.eui) or not 1 <= self.slot <= 254 or self.slot in reserved):
            raise ValueError('Invalid Danalock identity or occupied slot')
        self.phase = 'idle'; self.due = 0.; self.deadline = 0.
        self.identity = False; self.model = False; self.blocked = False
        self.state = None; self.state_at = -1e9; self.battery = None; self.battery_at = -1e9
        self.last_seen = None; self.job = None; self.sent = False; self.error = None
        self.verify_deadline = 0.; self.next_verify = 0.; self.action = None

    def snapshot(self, pairing_idle):
        if not self.enabled: return None
        now = time.monotonic()
        ready = pairing_idle and self.identity and self.model and not self.blocked and now-self.state_at < 35 and self.state in (0,1,2)
        return {'model': MODEL, 'slot': self.slot, 'available': ready, 'state': self.state if ready else None,
                'battery': self.battery if ready and now-self.battery_at < 3600 else None,
                'last_seen': self.last_seen if ready else None, 'command': dict(self.job) if self.job else None,
                'error': self.error, 'blocked': self.blocked}

    def busy(self):
        return self.job is not None and self.job['status'] == 'pending'

    def request(self, action, pairing_idle):
        if action not in ('lock','unlock') or not self.enabled or not self.snapshot(pairing_idle)['available'] or self.busy() or self.phase != 'idle': return None
        self.job = {'id': uuid.uuid4().hex, 'action': action, 'status': 'pending'}
        self.action = action; self.sent = False
        self.phase = 'idle'; self.due = time.monotonic(); self.error = None
        return self.job['id']

    def fail(self, reason, invalidate=True):
        self.error = reason
        if invalidate: self.identity = self.model = False; self.state_at = -1e9
        if self.busy(): self.job['status'] = 'failed'; self.job['error'] = reason
        self.phase = 'idle'; self.action = None; self.due = time.monotonic()+12

    def finish(self):
        if not self.busy(): return
        self.job['status'] = 'confirmed'; self.action = None; self.error = None
        self.phase = 'idle'; self.due = time.monotonic()+6

    def read(self, port, cluster, attr, phase):
        port.write(frame(0x25,0,bytes([self.slot,1])+cluster.to_bytes(2,'big')+attr.to_bytes(2,'little')))
        self.phase = phase; self.deadline = time.monotonic()+5

    def tick(self, port, pairing_idle):
        if not self.enabled: return
        now = time.monotonic()
        if not pairing_idle:
            if self.phase != 'idle' or self.identity or self.busy(): self.fail('Pairing active: identity verification required')
            return
        if self.blocked: return
        if self.phase == 'idle':
            if now < self.due: return
            # The coordinator's original syncNwkAddresses uses network request 0x09 with slot payload.
            port.write(frame(0x21,0x09,bytes([self.slot])))
            self.phase='identity'; self.deadline=now+5
        elif self.phase == 'model_send': self.read(port,0,5,'model')
        elif self.phase == 'state_send': self.read(port,0x0101,0,'state')
        elif self.phase == 'battery_send': self.read(port,1,0x21,'battery')
        elif self.phase == 'motor_send':
            if not self.busy() or not self.identity or not self.model or self.sent:
                self.fail('Motor preflight failed'); return
            self.sent = True  # Set before the write: never retry an uncertain motor write.
            port.write(frame(0x24,0 if self.action=='lock' else 1,bytes([self.slot,1,1,1])))
            self.phase='verify_wait'; self.verify_deadline=now+15; self.next_verify=now+1
        elif self.phase == 'verify_wait':
            if now >= self.verify_deadline: self.fail('Command not confirmed; motor outcome unknown'); return
            if now >= self.next_verify: self.read(port,0x0101,0,'verify')
        elif now >= self.deadline:
            if self.phase == 'battery': self.phase='idle'; self.due=now+8
            elif self.phase == 'verify' and now < self.verify_deadline:
                self.phase='verify_wait'; self.next_verify=now+1
            else: self.fail('No fresh '+self.phase+' response')

    def receive(self, data, pairing_idle):
        if not self.enabled or len(data)<5: return
        kind,cmd=data[2:4]; p=data[4:-1]; now=time.monotonic()
        if kind==0x81 and cmd in (0x09,0x0c) and len(p)>=9:
            if p[0]==self.slot:
                if p[1:9][::-1].hex()!=self.eui:
                    self.blocked=True; self.fail('Slot identity mismatch; restart only after inspection'); return
                if pairing_idle and self.phase=='identity' and cmd==0x09:
                    self.identity=True; self.phase='model_send'; self.deadline=now+5
            elif p[1:9][::-1].hex()==self.eui:
                self.blocked=True; self.fail('Lock moved to another slot; manual verification required')
            return
        if kind==0x81 and cmd==0x0b and p and p[0]==self.slot:
            self.blocked=True; self.fail('Lock left network; manual verification required'); return
        if not pairing_idle or self.blocked or not self.identity or (kind,cmd)!=(0x45,0) or len(p)<9 or p[:2]!=bytes([self.slot,1]): return
        cluster=int.from_bytes(p[2:4],'big'); attr=int.from_bytes(p[6:8],'little'); status=p[8]; value=p[9:]
        if self.phase=='model' and (cluster,attr)==(0,5):
            if status or value!=b'\x42\x08V3-BTZBE': self.fail('Unexpected model'); return
            self.model=True; self.phase='state_send'; self.last_seen=datetime.now(timezone.utc).isoformat(); return
        if self.phase in ('state','verify') and (cluster,attr)==(0x0101,0):
            if status or len(value)!=2 or value[0]!=0x30 or value[1] not in (0,1,2): self.fail('Invalid lock state'); return
            self.state=value[1]; self.state_at=now; self.last_seen=datetime.now(timezone.utc).isoformat(); self.error=None
            if self.busy():
                target=1 if self.action=='lock' else 2
                if self.state==target: self.finish()
                elif self.phase=='state': self.phase='motor_send'
                else: self.phase='verify_wait'; self.next_verify=now+1
            elif now-self.battery_at>300: self.phase='battery_send'
            else: self.phase='idle'; self.due=now+8
            return
        if self.phase=='battery' and (cluster,attr)==(1,0x21):
            if not status and len(value)==2 and value[0]==0x20 and value[1]<=200:
                self.battery=value[1]/2; self.battery_at=now; self.last_seen=datetime.now(timezone.utc).isoformat()
            self.phase='idle'; self.due=now+8
