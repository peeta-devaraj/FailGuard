"""Find the red cube in every frame of the finished videos and compare it with its saved position.

python check.py <pose folder> <video folder>
A copy that is one frame late is tested too, and must fail.
"""
import json, sys
from itertools import product
from pathlib import Path
import imageio
import numpy as np

poses, videos = map(Path, sys.argv[1:3])
WIDTH, HEIGHT = 1296, 1080
# The camera, worked out here separately from the drawing code.
EYE, FOCUS, VIEW = np.array([.88, -.91, .73]), np.array([-.21, .076, .285]), np.radians(39)
ahead = (FOCUS - EYE) / np.linalg.norm(FOCUS - EYE)
right = np.cross(ahead, [0, 0, 1])
right /= np.linalg.norm(right)
up = np.cross(right, ahead)
CORNERS = np.array(list(product((-.02, .02), repeat=3)))


def outline(position, turn):
    w, x, y, z = np.asarray(turn) / np.linalg.norm(turn)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                  [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                  [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
    away = CORNERS @ r.T + position - EYE
    scale = HEIGHT / 2 / np.tan(VIEW / 2) / (away @ ahead)
    return np.stack([WIDTH / 2 + scale * (away @ right), HEIGHT / 2 - scale * (away @ up)], axis=1)


def red(picture):
    r, g, b = (picture[..., i].astype(np.int16) for i in range(3))
    y, x = np.nonzero((r > 90) & (10 * r > 17 * g) & (10 * r > 17 * b))
    if len(x) < 300:
        return None
    # Keep the main red patch: the robot's wrist has a red button a few pixels wide.
    main = np.hypot(x - np.median(x), y - np.median(y)) < 130
    x, y = x[main], y[main]
    return (np.median(x), np.median(y), *np.percentile(x, [.5, 99.5]), *np.percentile(y, [.5, 99.5]))


def judge(seen, expected):
    pairs = [(s, e) for s, e in zip(seen, expected) if s]
    outside = max(max(e[:, 0].min() - s[2], s[3] - e[:, 0].max(), e[:, 1].min() - s[4], s[5] - e[:, 1].max()) for s, e in pairs)
    middle = np.array([e.mean(0) for e in expected])

    def motion_error(shift):
        errors = [np.hypot(*(np.subtract(seen[i][:2], seen[i - 1][:2]) - (middle[i + shift] - middle[i + shift - 1])))
                  for i in range(1, len(seen)) if seen[i] and seen[i - 1] and 1 <= i + shift < len(middle)]
        return round(float(np.mean(errors)), 3)

    errors = {shift: motion_error(shift) for shift in (-2, -1, 0, 1, 2)}
    return outside <= 4 and min(errors, key=errors.get) == 0 and len(pairs) > .9 * len(expected), outside, errors, len(pairs)


failed = 0
for path in sorted(poses.glob('core*.json')):
    frames = json.loads(path.read_text())['frames']
    seen = [red(picture) for picture in imageio.get_reader(videos / f'{path.stem}.mp4')]
    expected = [outline(f['source'], f['orientation_wxyz']['source']) for f in frames]
    good, outside, errors, found = judge(seen, expected)
    late = judge([seen[0], *seen[:-1]], expected)
    good = good and len(seen) == len(frames) and not late[0]
    failed += not good
    print('ok  ' if good else 'FAIL', path.stem, f'frames {len(seen)}/{len(frames)}, cube found in {found}, red outside its outline by at most {outside:.1f} px,',
          'motion error by shift', errors, '| late copy', 'caught' if not late[0] else 'MISSED', f'({late[1]:.0f} px)')
print('ALL PASS' if not failed else f'{failed} FAILED')
sys.exit(bool(failed))
