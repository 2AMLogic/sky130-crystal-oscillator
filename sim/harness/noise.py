"""Transient-noise decks and estimators for the noise qualification (issue #5).

BLOCK-SPECIFIC. Record: ``sim/noise/README.md``.

The noise source is the held behavioural source of 2AMLogic/gf180-oscillator
``sim/harness/noise.py`` at bae034a9d32c5af6f27b270c9798ac831cbe4b53
(Apache-2.0), its "dense streams": a sum of fractional sine hashes of
``floor(time / NT)``. It is a function of time, so it sets no breakpoints.
Everything else here is a smaller, separate implementation: the standard
library only.

PSDs are one-sided.
"""

from __future__ import annotations

import array
import cmath
import math
from pathlib import Path

from . import fixtures
from .measure import crossings

TAU = 2.0 * math.pi

# Integer constants ``(c, m)`` of the four terms of each stream (the sibling's
# streams 4..7).
STREAMS = (
    ((3, 99990001), (5, 104395301), (7, 122949823), (9, 141650939)),
    ((4, 160481183), (6, 179424673), (8, 86028121), (10, 67867967)),
    ((3, 49979687), (5, 73939133), (7, 94418953), (9, 198491317)),
    ((4, 217645177), (6, 236887691), (8, 256203161), (10, 122949829)),
)
ENGINE_TURNS = 2 ** 31


def held(nt: float, stream: int, t_end: float) -> str:
    """Unit-variance held sequence as a B-source expression of ``time``."""
    terms = STREAMS[stream]
    if t_end / nt * max(c for c, _ in terms) / TAU >= ENGINE_TURNS:
        raise ValueError("record runs past the engine's sine turn count")
    parts = []
    for c, m in terms:
        x = f"sin(floor(time/{nt!r})*{c})*{m}"
        parts.append(f"({x}-floor({x}))")
    return f"{math.sqrt(3.0)!r}*({'+'.join(parts)}-2)"


def held_amplitude(psd: float, nt: float, f: float = 0.0) -> float:
    """RMS amplitude of a held source that has one-sided PSD ``psd`` at ``f``,
    including the zero-order hold's ``sinc^2``."""
    return math.sqrt(psd / (2.0 * nt)) / (sinc(f * nt) if f else 1.0)


def sinc(x: float) -> float:
    return math.sin(math.pi * x) / (math.pi * x) if x else 1.0


# ---------------------------------------------------------------- raw files

def read_raw(path: Path | str) -> dict[str, array.array]:
    """Vectors of an ngspice binary rawfile (one plot)."""
    data = Path(path).read_bytes()
    head, _, body = data.partition(b"Binary:\n")
    lines = head.decode().splitlines()
    n_var = int(next(x for x in lines if x.startswith("No. Variables:")).split(":")[1])
    n_pts = int(next(x for x in lines if x.startswith("No. Points:")).split(":")[1])
    start = lines.index("Variables:") + 1
    names = [lines[start + k].split()[1] for k in range(n_var)]
    flags = next(x for x in lines if x.startswith("Flags:"))
    width = 2 if "complex" in flags else 1
    values = array.array("d")
    values.frombytes(body[: 8 * width * n_var * n_pts])
    if len(values) != width * n_var * n_pts:
        raise ValueError(f"{path}: truncated rawfile")
    if width == 1:
        return {name: values[k::n_var] for k, name in enumerate(names)}
    return {name: [complex(a, b) for a, b in zip(values[2 * k :: 2 * n_var], values[2 * k + 1 :: 2 * n_var])]
            for k, name in enumerate(names)}


def require_stop(raw: dict, t_end: float, label: str) -> None:
    """Refuse a transient whose exported time grid ends before ``t_end``: a run
    that gave up part way still leaves a well-formed rawfile."""
    t = raw["time"]
    if len(t) < 2 or t[-1] < t_end - 1.5 * (t[-1] - t[-2]):
        last = t[-1] if len(t) else None
        raise ValueError(f"{label}: record ends at {last} s, requested {t_end} s")


# ---------------------------------------------------------------- spectra

def fft(x: list[complex]) -> list[complex]:
    """Radix-2 FFT."""
    n = len(x)
    if n & (n - 1):
        raise ValueError("length must be a power of two")
    out = list(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            out[i], out[j] = out[j], out[i]
    size = 2
    while size <= n:
        half = size // 2
        twiddle = [cmath.exp(-2j * math.pi * k / size) for k in range(half)]
        for base in range(0, n, size):
            for k in range(half):
                a = out[base + k]
                b = out[base + k + half] * twiddle[k]
                out[base + k] = a + b
                out[base + k + half] = a - b
        size *= 2
    return out


def welch(y, dt: float, n_seg: int, max_segments: int | None = None) -> tuple[list[float], list[float], int]:
    """Hann, half-overlapped, mean-removed. Returns ``(f, psd, segments)``.
    With ``max_segments`` the segments are spread evenly over the record."""
    starts = list(range(0, len(y) - n_seg + 1, n_seg // 2))
    if not starts:
        raise ValueError("record shorter than a segment")
    if max_segments and len(starts) > max_segments:
        step = len(starts) / max_segments
        starts = [starts[int(k * step)] for k in range(max_segments)]
    window = [0.5 - 0.5 * math.cos(TAU * k / n_seg) for k in range(n_seg)]
    norm = 2.0 * dt / sum(w * w for w in window)
    total = [0.0] * (n_seg // 2)
    for s in starts:
        seg = y[s : s + n_seg]
        mean = sum(seg) / n_seg
        spec = fft([(v - mean) * w for v, w in zip(seg, window)])
        for k in range(n_seg // 2):
            total[k] += abs(spec[k]) ** 2
    return ([k / (n_seg * dt) for k in range(n_seg // 2)],
            [norm * t / len(starts) for t in total], len(starts))


def block_average(y, m: int) -> list[float]:
    return [sum(y[i : i + m]) / m for i in range(0, len(y) - m + 1, m)]


def band_mean(freqs, values, lo: float, hi: float) -> float:
    picked = [v for f, v in zip(freqs, values) if lo <= f < hi]
    if not picked:
        raise ValueError(f"no bins in {lo}..{hi}")
    return sum(picked) / len(picked)


def unwrap(values) -> list[float]:
    out, offset, prev = [], 0.0, None
    for v in values:
        if prev is not None:
            offset -= TAU * round((v - prev) / TAU)
        prev = v
        out.append(v + offset)
    return out


def line_fit(x, y) -> tuple[float, float]:
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return slope, my - slope * mx


# ---------------------------------------------------------- device decks

DEVICES = {
    "nfet": {"model": "sky130_fd_pr__nfet_01v8", "w": 5.0, "l": 0.5, "sign": 1.0},
    "pfet": {"model": "sky130_fd_pr__pfet_01v8", "w": 10.0, "l": 0.5, "sign": -1.0},
}
VBIAS = 0.9
R_LOAD = 2e3
TEMP_C = 27.0


def device_circuit(name: str) -> list[str]:
    """Common-source stage; ``|VDS|`` = ``VBIAS`` set by ``Vs_<name>``."""
    d = DEVICES[name]
    s = d["sign"]
    return [
        f"X{name} d{name} g{name} 0 0 {d['model']} w={d['w']} l={d['l']}",
        f"Vg{name} g{name} 0 {s * VBIAS!r}",
        f"Rl{name} d{name} s{name} {R_LOAD!r} noisy=0",
    ]


def device_ac_deck(lib: str, supplies: dict[str, float]) -> str:
    """``.noise`` at the output (only the device is noisy) and the AC
    transimpedance from a current source across drain-source to the output."""
    lines = ["* device noise: AC reference", f'.lib "{lib}" tt', f".temp {TEMP_C!r}"]
    for name in DEVICES:
        lines += device_circuit(name)
        lines.append(f"Vs{name} s{name} 0 {supplies[name]!r}")
        # The two stages are unconnected, so both sources can stay on.
        lines.append(f"In{name} d{name} 0 dc 0 ac 1")
    lines += [".control", "set filetype=binary", "set sqrnoise", "op"]
    for name in DEVICES:
        lines.append(f"print v(d{name})")
    for k, name in enumerate(DEVICES):
        # Each ``noise`` makes a spectrum plot (odd) and an integrated one.
        lines += [f"noise v(d{name}) In{name} dec 20 1k 1g 1", f"setplot noise{2 * k + 1}",
                  f"write noise_{name}.raw all"]
    lines.append("ac dec 20 1k 1g")
    for name in DEVICES:
        lines.append(f"write z_{name}.raw v(d{name})")
    return "\n".join([*lines, ".endc", ".end", ""])


#: Corner frequencies of the 1/f shaping sections (two per decade).
FLICKER_POLES = tuple(1e3 * 10 ** (k / 2) for k in range(12))


def flicker_response(f: float, alpha: float) -> complex:
    """Sum of first-order low-passes whose magnitude^2 follows ``f^-alpha``,
    normalised to 1 Hz^0 at the reference of ``flicker_norm``."""
    return sum(p ** (-alpha / 2) / (1 + 1j * f / p) for p in FLICKER_POLES)


def flicker_norm(alpha: float) -> float:
    """Gain ``g`` such that ``|g * response(f)|^2 = f^-alpha`` in the mean of
    10 kHz..10 MHz."""
    fs = [1e4 * 10 ** (k / 10) for k in range(31)]
    logs = [math.log(abs(flicker_response(f, alpha)) ** 2 * f ** alpha) for f in fs]
    return math.exp(-0.5 * sum(logs) / len(logs))


def device_tran_deck(lib: str, supplies: dict[str, float], sources: dict[str, dict],
                     nt: float, t_end: float, pole_max: float = math.inf, method: str = "trap") -> str:
    """Noiseless transient of both stages with held white plus 1/f current
    sources across drain-source. ``sources[name]`` = ``{white, a, alpha}``
    with ``S_i = white + a f^-alpha`` (A^2/Hz). Sections with a pole above
    ``pole_max`` (faster than a coarse step resolves) are fed straight through.
    The output is exported four times per hold. ``method`` is the integration
    method: trapezoidal rings after each held step."""
    lines = ["* device noise: held sources", f'.lib "{lib}" tt', f".temp {TEMP_C!r}",
             f".options method={method}"]
    for k, name in enumerate(DEVICES):
        src = sources[name]
        alpha = src["alpha"]
        gain = flicker_norm(alpha)
        lines += device_circuit(name)
        lines.append(f"Vs{name} s{name} 0 {supplies[name]!r}")
        lines.append(f"Bf{name} f{name} 0 V={held(nt, 2 * k + 1, t_end)}")
        terms = []
        for i, pole in enumerate(FLICKER_POLES):
            if pole > pole_max:
                terms.append(f"{gain * pole ** (-alpha / 2)!r}*v(f{name})")
                continue
            node = f"f{name}{i}"
            lines += [f"R{node} f{name} {node} 1k noisy=0",
                      f"C{node} {node} 0 {1 / (TAU * pole * 1e3)!r} ic=0"]
            terms.append(f"{gain * pole ** (-alpha / 2)!r}*v({node})")
        white = held_amplitude(src["white"], nt)
        flick = held_amplitude(src["a"], nt)
        lines.append(f"Bw{name} d{name} 0 I={white!r}*{held(nt, 2 * k, t_end)}"
                     f"+{flick!r}*({'+'.join(terms)})")
    probes = " ".join(f"v(d{name})" for name in DEVICES)
    lines += [f".save {probes}", ".options interp", ".control", "set filetype=binary",
              f"tran {nt / 4!r} {t_end!r} 0 {nt!r}", f"write tran.raw {probes}", ".endc", ".end", ""]
    return "\n".join(lines)


# --------------------------------------------------------- crystal decks

I_PEAK = 1e-3
R_NEG_RATIO = 5.0
PLANT_S_PHI = 2e-12
OFFSET = 10e3
NT_CRYSTAL = 4e-9


def crystal():
    """(f_s, L_m, C_m, R_m) of the N fixture's motional branch."""
    n = fixtures.NOMINAL
    return n.f_s, n.l_m, n.c_m, n.r_m


def limiter_amplitude(r_m: float, r_neg: float, i_peak: float) -> float:
    """``Va`` of ``Va*tanh(r_neg*i/Va)`` whose fundamental equals
    ``r_m * i_peak`` at a sine current of that peak."""
    def fundamental(va: float) -> float:
        n = 2000
        return 2.0 / n * sum(va * math.tanh(r_neg * i_peak * math.sin(TAU * (k + 0.5) / n) / va)
                             * math.sin(TAU * (k + 0.5) / n) for k in range(n))
    lo, hi = 1e-4 * r_m * i_peak, 10 * r_m * i_peak
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if fundamental(mid) < r_m * i_peak else (lo, mid)
    return 0.5 * (lo + hi)


def plant_voltage_psd(s_phi: float = PLANT_S_PHI, offset: float = OFFSET,
                      i_peak: float = I_PEAK) -> float:
    """Series-voltage PSD that gives the motional current phase PSD ``s_phi``:
    the envelope equation ``2 L dI/dt + (R - R_amp) I = E`` gives
    ``S_phi = S_e / (2 L^2 I^2 (2 pi offset)^2)`` far outside the half
    bandwidth."""
    _, l_m, _, _ = crystal()
    return 2.0 * s_phi * (l_m * i_peak * TAU * offset) ** 2


def crystal_deck(*, step_div: int, t_end: float, source: str | None, stream: int = 0,
                 amp: str = "limit", i0: float = I_PEAK, export: str = "demod",
                 tstep: float = 1e-6, t_start: float = 0.0) -> str:
    """Series loop: ideal amplifier, noise source, ``L_m``, ``R_m``, ``C_m``.

    ``source``: ``None``, ``"series"`` (in the loop), ``"dangling"`` (the held
    source drives an unconnected RC) or ``"trnoise"`` (contrast). ``amp``:
    ``"limit"`` or ``"linear"``. ``export``: ``"demod"`` (the current mixed
    with ``f_s`` and low-passed) or ``"raw"`` (the current itself)."""
    f_s, l_m, c_m, r_m = crystal()
    r_neg = R_NEG_RATIO * r_m
    nt = NT_CRYSTAL
    na = held_amplitude(plant_voltage_psd(), nt, f_s)
    tmax = 1.0 / (f_s * step_div)
    if amp == "linear":
        v_amp = f"{r_neg!r}*i(Vsense)"
    elif amp == "limit":
        va = limiter_amplitude(r_m, r_neg, I_PEAK)
        v_amp = f"{va!r}*tanh({r_neg / va!r}*i(Vsense))"
    else:
        raise ValueError(amp)
    lines = [f"* ideal ringing crystal: source={source} amp={amp} stream={stream} T/{step_div}",
             f"Bamp in 0 V={v_amp}"]
    if source == "series":
        lines.append(f"Bn n1 in V={na!r}*{held(nt, stream, t_end)}")
    else:
        lines.append("Vn n1 in 0")
        if source == "dangling":
            lines += [f"Bn x 0 V={na!r}*{held(nt, stream, t_end)}", "Rx x y 1k", "Cx y 0 1p"]
        elif source == "trnoise":
            lines += [f"Vx x 0 dc 0 trnoise({na!r} {nt!r} 0 0)", "Rx x y 1k", "Cx y 0 1p"]
        elif source is not None:
            raise ValueError(source)
    lines += ["Vsense n1 n2 0", f"Lm n2 n3 {l_m!r} ic={i0!r}", f"Rm n3 n4 {r_m!r}",
              f"Cm n4 0 {c_m!r} ic=0"]
    if export == "demod":
        fc = 200e3
        for axis, fn in (("i", "cos"), ("q", "sin")):
            node = f"{axis}0"
            lines.append(f"Bm{axis} {node} 0 V=1e3*i(Vsense)*{fn}({TAU * f_s!r}*time)")
            for k in range(1, 5):
                lines += [f"E{axis}{k} {axis}b{k} 0 {node} 0 1",
                          f"R{axis}{k} {axis}b{k} {axis}{k} 1k",
                          f"C{axis}{k} {axis}{k} 0 {1 / (TAU * fc * 1e3)!r} ic=0"]
                node = f"{axis}{k}"
        probes = "v(i4) v(q4)"
    else:
        probes = "i(Vsense)"
    lines += [f".save {probes}", ".options interp", ".control", "set filetype=binary",
              f"tran {tstep!r} {t_end!r} {t_start!r} {tmax!r} uic",
              f"write out.raw {probes}", ".endc", ".end", ""]
    return "\n".join(lines)


# ------------------------------------------------------- crystal analysis

SETTLE_S = 100e-6


def growth_rate(raw: dict, t_from: float = 20e-6) -> float:
    """Slope of ``ln |I + jQ|``, 1/s."""
    t = raw["time"]
    keep = [k for k in range(len(t)) if t[k] >= t_from]
    return line_fit([t[k] for k in keep],
                    [0.5 * math.log(raw["v(i4)"][k] ** 2 + raw["v(q4)"][k] ** 2) for k in keep])[0]


def phase_reading(raw: dict, offset: float = OFFSET) -> dict:
    """``L(offset)`` of the demodulated current from 1.3 ms Hann segments,
    averaged over the bins of 7..13 kHz after scaling each by
    ``(f/offset)^2`` (the plant's law). ``carrier_offset_hz`` is the signal
    frequency minus the mixer's reference frequency."""
    t = raw["time"]
    dt = (t[-1] - t[0]) / (len(t) - 1)
    # Resample the uniform export to ~1 us.
    m = max(1, round(1e-6 / dt))
    first = next(k for k in range(len(t)) if t[k] >= SETTLE_S)
    i4, q4 = raw["v(i4)"][first:], raw["v(q4)"][first:]
    step = dt * m
    phase = unwrap([math.atan2(q4[k], i4[k]) for k in range(0, len(i4), m)])
    x = [k * step for k in range(len(phase))]
    slope, icept = line_fit(x, phase)
    phase = [p - slope * a - icept for p, a in zip(phase, x)]
    n_seg = 1
    while n_seg * step < 1.3e-3:
        n_seg *= 2
    freqs, psd, segments = welch(phase, step, n_seg)
    scaled = [p * (f / offset) ** 2 for f, p in zip(freqs, psd)]
    s_phi = band_mean(freqs, scaled, 7e3, 13e3)
    return {"l_dbc_hz": 10 * math.log10(s_phi / 2), "s_phi": s_phi, "segments": segments,
            "bin_hz": freqs[1], "carrier_offset_hz": -slope / TAU, "record_s": x[-1],
            "amplitude": sum(math.hypot(a, b) for a, b in zip(i4[::m], q4[::m])) / len(phase)}


def rising_periods(t, y) -> list[float]:
    """Periods between linearly interpolated rising zero crossings."""
    edges = crossings(t, y, 0.0, rising=True)
    return [b - a for a, b in zip(edges, edges[1:])]


def rms_jitter(periods: list[float]) -> float:
    mean = sum(periods) / len(periods)
    return math.sqrt(sum((p - mean) ** 2 for p in periods) / (len(periods) - 1))
