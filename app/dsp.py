"""I quattro filtri che servono all'analisi e al mix, scritti con numpy: scipy da solo pesava 68 MB."""
import numpy as np


def uniform(x, size):
    """Media mobile; ai bordi il segnale si specchia."""
    x = np.asarray(x)
    left = size // 2
    pad = np.pad(x.astype("f8"), (left, size - left - 1), mode="symmetric")
    total = np.concatenate([[0.0], np.cumsum(pad)])
    return ((total[size:] - total[:-size]) / size).astype(x.dtype)


def maximum(x, size, axis=-1):
    """Massimo mobile centrato (`size` dispari), sull'ultimo asse o su quello indicato."""
    x = np.moveaxis(np.asarray(x), axis, -1)
    half = size // 2
    pad = np.pad(x, [(0, 0)] * (x.ndim - 1) + [(half, half)], mode="symmetric")
    # Finestre che raddoppiano: pochi confronti anche con finestre larghe.
    best, span = pad, 1
    while span * 2 <= size:
        best, span = np.maximum(best[..., :-span], best[..., span:]), span * 2
    if span < size:
        best = np.maximum(best[..., :best.shape[-1] - (size - span)], best[..., size - span:])
    return np.moveaxis(best, -1, axis)


def quarter(x):
    """Un campione ogni quattro, dopo un filtro che toglie quello che non ci sta piu."""
    half = 40
    n = np.arange(-half, half + 1)
    h = np.sinc(n / 4) * np.kaiser(2 * half + 1, 5.0)
    h = (h / h.sum()).astype("f4")
    pad = np.concatenate([np.zeros(half, "f4"), np.asarray(x, "f4"), np.zeros(half, "f4")])
    out = np.empty((len(x) + 3) // 4, "f4")
    view = np.lib.stride_tricks.sliding_window_view(pad, 2 * half + 1)[::4]
    for s in range(0, len(out), 65536):
        out[s:s + 65536] = np.ascontiguousarray(view[s:s + 65536]) @ h
    return out


def biquad(b, a, x):
    """Filtro b/a lungo il primo asse, partendo da fermo. La sua coda dura pochi millesimi: basta la trasformata."""
    size = 1 << int(np.ceil(np.log2(len(x) + 16384)))
    z = np.exp(-2j * np.pi * np.arange(size // 2 + 1) / size)
    h = np.polyval(np.asarray(b)[::-1], z) / np.polyval(np.asarray(a)[::-1], z)
    y = np.fft.rfft(x, size, axis=0) * h.reshape(-1, *[1] * (np.ndim(x) - 1))
    return np.fft.irfft(y, size, axis=0)[:len(x)]
