# Ectra simulator for Modra

Ectra's drive behind Modra's **SIM** port: `pmsm-sim.exe`, the drive's own firmware with the motor, bridge and fan in C, in real time.
Modra takes it for any map with the drive's registers; without it, SIM walks the registers as for any device.

## Needs

- [`requirements.txt`](requirements.txt) in Modra's `.venv`
- `simulator/` next to Modra, beside `regs.csv`: `pmsm-sim.exe` with its libraries and `schema.py`, from one build of the simulator; it stays out of the repository and out of `Modra.exe`

## Use

```ini
sim = ectra_sim
```

in Modra's `app.ini`, then pick the **SIM** port.
The drive starts as after a flash, 1.5kW at 9600 baud, and takes writes once Modra unlocks it.
