# ectra_sim/hook-ectra_sim.py

"""
What PyInstaller cannot see in the add-on: `xaeian.cstruct`,
which the `schema.py` of `simulator/` next to Modra imports when it loads from its file.
"""

hiddenimports = ["xaeian.cstruct"]
