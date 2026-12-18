# ectra_sim/__init__.py

"""
Ectra's drive behind Modra's SIM port, for any map that carries the drive's registers.

The drive is `pmsm-sim.exe`: the firmware of both chips, with the motor, bridge and fan in C.
It sits in `simulator/` next to Modra, beside `regs.csv`, never inside the build.
Without it the add-on offers nothing, and SIM walks the registers.

Its time keeps to the wall's, so the grid and the charts read it as a drive.
It starts as after a flash, the 1.5kW drive at the map's 9600 baud,
takes writes once the app unlocks it, and runs until the link drops it.
"""

from xaeian import FILE, PATH

from sim import register

from .simexe import SimExe

FOLDER = PATH.resolve("simulator", read=False)
# The registers that make a map Ectra's
REQUIRED = (
  "Ctrl:Mode", "Ctrl:Setpoint", "Drive:Mode", "Motor:PolePairs",
  "Drive:Stage", "Feedback:RenderFreq",
  "Obs:DtComp", "Obs:Bias", "Sync:Lock", "Foc:EntryFreq", "Foc:LockErr",
)

class EctraSim(SimExe):
  """`pmsm-sim.exe` as the SIM port's device: the class matches a map, an instance is the drive."""
  def __init__(self, id_map:dict):
    super().__init__(FOLDER, "1500W", pace=1.0)

  @staticmethod
  def match(id_map:dict) -> bool:
    names = {e["fullname"] for e in id_map.values()}
    return all(n in names for n in REQUIRED)

  def reattach(self, id_map:dict):
    """Another map over the same drive, which keeps everything it holds."""

if FILE.exists(PATH.join(FOLDER, "pmsm-sim.exe")): register(EctraSim)
