"""Disegna l'icona del programma: la volpe bianca di Fubuki su nero inchiostro. Le stesse forme sono in app/web/icon.svg."""
import struct
import sys
import zlib

import numpy as np

INK, FUR, SHADE, SKY = (30, 29, 38), (255, 255, 255), (194, 199, 220), (99, 191, 232)
# Forme su una griglia di 24, come le icone dell'app: punti, raggio degli angoli, colore. Ognuna vale anche a specchio.
FOX = [([(4.4, 4.2), (9.6, 8.2), (14.4, 8.2), (19.6, 4.2), (19.6, 12.6), (12, 19.8), (4.4, 12.6)], 0.8, FUR),
       ([(4.4, 12.6), (8.6, 15), (12, 19.8)], 0.8, SHADE),
       ([(5.2, 6.5), (8.1, 8.8), (5.2, 10.6)], 0.15, INK),
       ([(8.7, 12), (8.7, 13)], 0.95, SKY),
       ([(11.4, 17.9), (12.6, 17.9), (12, 18.6)], 0.45, INK)]


def edge(points, x, y):
    """Distanza dal bordo di un poligono, negativa dentro: da qui vengono angoli tondi e bordi morbidi."""
    far, inside = np.full(x.shape, 1e9), np.zeros(x.shape, bool)
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2), 0, 1)
        far = np.minimum(far, np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)))
        if ay != by:
            inside ^= ((ay > y) != (by > y)) & (x < (bx - ax) * (y - ay) / (by - ay) + ax)
    return np.where(inside, -far, far)


def draw(n):
    y, x = (np.mgrid[:n, :n] + 0.5) * 24 / n
    img = np.zeros((n, n, 4))
    img[..., :3] = INK
    img[..., 3] = 255 * np.clip(0.5 - (edge([(5, 5), (19, 5), (19, 19), (5, 19)], x, y) - 5) * n / 24, 0, 1)
    for points, r, color in FOX:
        for side in (points, [(24 - px, py) for px, py in points]):
            a = np.clip(0.5 - (edge(side, x, y) - r) * n / 24, 0, 1)[..., None]
            img[..., :3] = img[..., :3] * (1 - a) + np.array(color) * a
    return img.round().astype(np.uint8)


def png(img):
    def part(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    h, w = img.shape[:2]
    rows = b"".join(b"\0" + row.tobytes() for row in img)
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">2I5B", w, h, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 9)) + part(b"IEND", b"")


def bitmap(img):
    n = len(img)
    return struct.pack("<I2i2H6I", 40, n, 2 * n, 1, 32, 0, 0, 0, 0, 0, 0) + img[::-1, :, [2, 1, 0, 3]].tobytes() + bytes((n + 31) // 32 * 4 * n)


# Ogni grandezza e disegnata per conto suo, cosi resta nitida anche nella barra di Windows.
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
data = [png(draw(n)) if n == 256 else bitmap(draw(n)) for n in sizes]
at, head = 6 + 16 * len(sizes), struct.pack("<3H", 0, 1, len(sizes))
for n, d in zip(sizes, data):
    head += struct.pack("<4B2H2I", n % 256, n % 256, 0, 0, 1, 32, len(d), at)
    at += len(d)
if __name__ == "__main__":
    with open(sys.argv[1], "wb") as f:
        f.write(head + b"".join(data))
