# simexe.py

"""
Ectra's drive as a Modbus client: `pmsm-sim.exe`,
the firmware of PMSM Signals and PMSM Interface built for this computer,
with the motor, the bridge and the fan in C, over its WebSocket channel.

`SimExe` stands where `AsyncModbusSerialClient` stands on hardware, as far as `ModbusMaster`
uses it, and is the drive's clock: the simulator's time moves only when it is told,
by `advance` or, with a `pace`, up to the wall's time before each request.
Each client starts its own `pmsm-sim.exe` with a blank flash, as after a flash of the firmware,
and ends it on `close`.
The folder the app names holds `pmsm-sim.exe`, its libraries
and the `schema.py` of the same build, kept next to the app, never inside it.
`connect` returns once the drive answers and holds the writes `prepare` names.
"""

import asyncio, collections, functools, importlib.util, os, re, secrets, socket, subprocess
import tempfile, threading, time

from xaeian import DIR
from xaeian.crc import crc16_modbus

try:
  from websockets.sync.client import connect as ws_connect
except ModuleNotFoundError as e:
  raise ImportError("simexe needs websockets: install the app's requirements") from e

# An answer comes back once the RS485 line is quiet after it: a few ms at the link's baud.
# The simulator's time moves on in such steps until it comes; a drive silent this long is silent.
ANSWER_STEP_s = 0.005
ANSWER_MAX_s = 0.5
# A long wait goes in parts, so no single step keeps the channel quiet for long
STEP_MAX_us = 10_000_000
BOOT_MAX_s = 5.0 # simulator time for the interface to answer, about 1s after power-on
FOLLOW_MAX_s = 10.0 # with a pace, the most the simulator's time catches up with the wall at once
LISTEN_s = 10.0 # wall time for a started `pmsm-sim.exe` to listen
SILENT_s = 60.0 # wall time for any message before `pmsm-sim.exe` counts as gone
LOG_LINES = 20 # `pmsm-sim.exe`'s last log lines, kept for the error that ends a start
ANSI = re.compile(r"\x1b\[[0-9;]*m")

@functools.cache
def _protocol(folder:str):
  """The channel's messages as the `schema.py` in `folder` describes them, loaded once."""
  spec = importlib.util.spec_from_file_location("sim_schema", os.path.join(folder, "schema.py"))
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module.PROTOCOL

def _free_port() -> int:
  """A port nothing listens on now; `pmsm-sim.exe` takes it a moment later."""
  with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    return probe.getsockname()[1]

def _words(*values:int) -> bytes:
  """Modbus words, big-endian."""
  return b"".join((v & 0xFFFF).to_bytes(2, "big") for v in values)

class Answer:
  """A response as far as `ModbusMaster` reads one: `registers`, or an error."""
  def __init__(self, registers:list[int]|None=None, error:str|None=None):
    self.registers = registers if registers is not None else []
    self.error = error

  def isError(self) -> bool: return self.error is not None
  def __str__(self) -> str: return self.error or f"{len(self.registers)} registers"

class SimExe:
  """
  `pmsm-sim.exe` of `folder` with one motor, `1500W`, `4000W` or `7500W`, as a Modbus client
  and its clock. `unit` is the drive's address, `prepare` raw words by register, a block a write.
  `pace` is simulator seconds a wall second, which each request brings the time up to;
  without it the time moves only by `advance`.
  """
  def __init__(
    self, folder:str, motor:str, unit:int=1, prepare:list[dict[int, int]]|None=None,
    pace:float|None=None,
  ):
    self.folder = folder
    self.protocol = _protocol(folder) # the schema of the build `pmsm-sim.exe` beside it comes from
    self.motor = motor
    self.unit = unit
    self.prepare = prepare or []
    self.pace = pace
    self.wall0 = None # with a pace, the wall's moment the simulator's time counts from
    self.runner = self # a caller that turns the clock itself does so through it
    self.connected = False
    self.time_us = 0 # where the simulator's time stands, from its start
    self.truth = None # the machine's own state at the last clock: speed, angle, currents, bus
    self.proc = None
    self.ws = None
    self.store = None # the flash of both chips, a folder of this client alone
    self.log = collections.deque(maxlen=LOG_LINES)
    self.answers = []

  async def connect(self):
    """
    `pmsm-sim.exe` started, its channel open, its schema the same as this copy's,
    its drive answering and `prepare` written.
    """
    if self.connected: return
    port, token = _free_port(), secrets.token_hex(16)
    self.store = tempfile.mkdtemp(prefix="ectra-sim-")
    try:
      # A window app has no console, so `pmsm-sim.exe` runs without one and ends by a kill,
      # which Ctrl+Break would need; its flash goes with the client's folder.
      # `xaeian.cmd.start` has no flag for a child without a console.
      exe = os.path.join(self.folder, "pmsm-sim.exe")
      self.proc = subprocess.Popen(
        [exe, "--port", str(port), "--token", token, "--motor", self.motor, "--store", self.store],
        cwd=self.folder, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
      threading.Thread(target=self._drain, args=(self.proc,), daemon=True).start()
      self.ws = self._open(port, token)
      got = self.protocol.decode(self.ws.recv(timeout=LISTEN_s))
      said, known = got.get("hello", [{}])[0].get("schema"), self.protocol.fingerprint
      if said != known:
        raise RuntimeError(f"pmsm-sim.exe speaks channel {said}, the schema.py beside it {known}: "
          "copy both from one build of the simulator")
      self._until("clock")
      self._boot()
      self._prepare()
    except Exception:
      self.close()
      raise
    if self.pace: self.wall0 = time.monotonic() - self.elapsed / self.pace
    self.connected = True

  def close(self):
    """
    Channel closed, `pmsm-sim.exe` ended and its flash folder removed;
    a second call does nothing.
    """
    self.connected = False
    if self.ws:
      try: self.ws.close()
      except Exception: pass # `pmsm-sim.exe` gone already
      self.ws = None
    if self.proc:
      # A kill of its own: `taskkill` of `xaeian.cmd.stop` would open a console over a window app
      if self.proc.poll() is None: self.proc.kill()
      self.proc.wait()
      self.proc = None
    if self.store and DIR.exists(self.store): DIR.remove(self.store, force=True)
    self.store = None

  @property
  def elapsed(self) -> float:
    """Seconds of the simulator's time since `pmsm-sim.exe` started."""
    return self.time_us / 1e6

  def advance(self, seconds:float):
    """The simulator's time moved on by `seconds`, its clock waited for."""
    us = round(seconds * 1e6)
    while us > 0:
      part = min(us, STEP_MAX_us)
      self._send({"step": [{"us": part}]})
      self._until("clock")
      us -= part

  async def read_holding_registers(self, address:int, *, count:int=1, device_id:int=1) -> Answer:
    """Function 3, its words in `registers`."""
    await self._follow()
    pdu = self._request(device_id, bytes([3]) + _words(address, count))
    if not pdu: return Answer(error="no answer")
    if pdu[0] != 3: return Answer(error=f"exception {pdu[1]}")
    return Answer([int.from_bytes(pdu[2 + 2 * k:4 + 2 * k], "big") for k in range(pdu[1] // 2)])

  async def write_registers(self, address:int, values:list[int], *, device_id:int=1) -> Answer:
    """Function 16."""
    await self._follow()
    pdu = self._write(device_id, address, values)
    if not pdu: return Answer(error="no answer")
    if pdu[0] != 16: return Answer(error=f"exception {pdu[1]}")
    return Answer()

  #---------------------------------------------------------------------------------------- Channel

  def _open(self, port:int, token:str):
    """The channel, once `pmsm-sim.exe` listens; its last log lines name why when it never does."""
    end = time.monotonic() + LISTEN_s
    while True:
      try:
        return ws_connect(
          f"ws://127.0.0.1:{port}", additional_headers={"Authorization": f"Bearer {token}"},
          max_size=None, compression=None, proxy=None, ping_interval=None, legacy=True,
        )
      except OSError:
        if self.proc.poll() is not None or time.monotonic() > end:
          raise RuntimeError(f"pmsm-sim.exe does not listen: {self._said()}")
        time.sleep(0.05)

  def _drain(self, proc:subprocess.Popen):
    """The log read as it comes, or its pipe would fill and stall `pmsm-sim.exe`."""
    for line in proc.stdout:
      self.log.append(ANSI.sub("", line.decode("utf-8", "replace")).rstrip())

  def _said(self) -> str:
    """`pmsm-sim.exe`'s last log lines, for the error that ends a start."""
    return " | ".join(self.log) or "no log"

  def _send(self, blocks:dict):
    try: self.ws.send(self.protocol.encode(blocks))
    except Exception as e: raise RuntimeError(f"pmsm-sim.exe gone: {self._said()}") from e

  def _take(self, body:bytes) -> dict:
    """One message read into the client: the clock, the machine's truth, a Modbus answer."""
    got = self.protocol.decode(body)
    for r in got.get("clock", []): self.time_us = r["time_us"]
    for r in got.get("truth", []): self.truth = r
    for r in got.get("modbus", []): self.answers.append(bytes(r["frame"]))
    return got

  def _until(self, code:str):
    """Messages read until one carries a `code` block."""
    while True:
      try: body = self.ws.recv(timeout=SILENT_s)
      except Exception as e: raise RuntimeError(f"pmsm-sim.exe gone: {self._said()}") from e
      if code in self._take(body): return

  def _boot(self):
    """The interface answering, about a second after power-on: any answer to a read of 0."""
    end = self.time_us + round(BOOT_MAX_s * 1e6)
    while self._request(self.unit, bytes([3]) + _words(0, 1)) is None:
      if self.time_us >= end: raise RuntimeError(f"pmsm-sim.exe does not answer: {self._said()}")

  def _prepare(self):
    """Each block of `prepare` in one write; one refused or unanswered ends the start."""
    for words in self.prepare:
      address = min(words)
      values = [words[a] for a in range(address, address + len(words))]
      pdu = self._write(self.unit, address, values)
      if not pdu: raise RuntimeError(f"pmsm-sim.exe does not answer a write of register {address}")
      if pdu[0] != 16:
        raise RuntimeError(f"pmsm-sim.exe refuses register {address}: exception {pdu[1]}")

  async def _follow(self):
    """
    With a `pace`, the simulator's time brought to the wall's before a request:
    moved on when behind, `FOLLOW_MAX_s` at most after a silence, waited for when ahead,
    so a request takes the line's time on the wall too, as on hardware.
    """
    if not self.pace: return
    behind = (time.monotonic() - self.wall0) * self.pace - self.elapsed
    if behind > FOLLOW_MAX_s:
      # A longer silence is skipped rather than caught up
      self.wall0 += (behind - FOLLOW_MAX_s) / self.pace
      behind = FOLLOW_MAX_s
    if behind > 0: self.advance(behind)
    else: await asyncio.sleep(-behind / self.pace)

  def _write(self, unit:int, address:int, values:list[int]) -> bytes|None:
    """Function 16's answer, `None` when none comes."""
    words = _words(*values)
    head = bytes([16]) + _words(address, len(values)) + bytes([len(words)])
    return self._request(unit, head + words)

  def _request(self, unit:int, pdu:bytes) -> bytes|None:
    """The answer's PDU, the simulator's time moved on until it comes; `None` when none comes."""
    self.answers.clear()
    self._send({"modbus": [{"frame": crc16_modbus.encode(bytes([unit]) + pdu)}]})
    waited = 0.0
    while not self.answers and waited < ANSWER_MAX_s:
      self.advance(ANSWER_STEP_s)
      waited += ANSWER_STEP_s
    if not self.answers: return None
    frame = crc16_modbus.decode(self.answers[0])
    return frame[1:] if frame and frame[0] == unit else None
