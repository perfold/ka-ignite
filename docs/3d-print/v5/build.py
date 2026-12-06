# v5 case from the v4 stl files. run from the repo root: python build.py <out dir>
# - 4 mm taller (the Pi's jumper plugs stand straight under the lid)
# - 10 mm wider on the left: the screen's right-angle header plugs stay straight and point at the left wall
# - lid: old screen frame gone, new frame open on the pin side, plug pocket + lip cut so the plugs pass flat
# - bigger usb-c notch, led hole in the old mic hole
import sys, os
import numpy as np
import trimesh
from trimesh.creation import box as tbox, cylinder

SRC = "docs/3d-print/stl"
UP, WIDE = 4.0, 10.0          # mm taller, mm wider (left side)
ZCUT, XCUT = 24.0, -28.5      # planes where only flat faces cross (checked in probe.py)
INNER = -34.6 - WIDE          # left inner wall after widening
# screen (joy-it rb-tft1.8, 50 x 34 board), v4 lid coordinates. pin edge at X0, plugs point to -x
X0, Y0 = -21.8, 22.5          # X0: corner screw boss r 3.2 at (32, 57.4) limits the far side; Y0: clear of gpio pin 1
DW, DH, MOD = 50.0, 34.0, 5.0  # board, board + glass thickness
CLR, WALL = 0.5, 1.2
GLASS = 2.5                   # glass centre sits 2.5 mm off the board centre, away from the pins
WIN_W, WIN_H = 36.0, 29.0
PLATE = 27.1                  # underside of the lid plate (lid is 2.4 thick)
SINK = 2.5                    # glass face sits this far under the plate, so the plugs pass under the plate
POCKET = 1.2                  # pocket in the plate underside over the plugs (plate keeps 1.2 mm)
BOSS_Y = 54.3                 # far wall stops here, clear of the screw boss


def B(x0, x1, y0, y1, z0, z1):
    return tbox(extents=[x1 - x0, y1 - y0, z1 - z0],
                transform=trimesh.transformations.translation_matrix([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]))


def cyl_y(x, z, r, y0, y1):
    c = cylinder(radius=r, height=y1 - y0, sections=48)
    c.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    c.apply_translation([x, (y0 + y1) / 2, z])
    return c


def stretch(m, axis, cut, by):
    m = m.copy()
    v = m.vertices.copy()
    sel = v[:, axis] > cut if by > 0 else v[:, axis] < cut
    v[sel, axis] += by
    m.vertices = v
    return m


def ok(m, name):
    assert m.is_watertight and m.is_volume, f"{name} is not a closed solid"
    print(f"{name}: {np.round(m.bounds, 1).tolist()}  {m.volume / 1000:.1f} cm3")
    return m


def shell(file):
    m = trimesh.load(f"{SRC}/{file}")
    m = stretch(stretch(m, 2, ZCUT, UP), 0, XCUT, -WIDE)
    usbc_y, usbc_z = 16.7, 8.2  # pi 5 usb-c port centre, board on the 5 mm posts
    m = m.difference(B(INNER - 4, INNER + 1, usbc_y - 8, usbc_y + 8, usbc_z - 5, usbc_z + 4), engine="manifold")  # 16 x 9
    m = m.difference(cyl_y(6, 12, 2.7, 58.5, 65), engine="manifold")  # old mic hole -> 5.4 mm for a 5 mm led
    return ok(m, file)


def glass_centre():
    return X0 + DW / 2 + GLASS, Y0 + DH / 2


def lid():
    m = trimesh.load(f"{SRC}/deckel.stl")
    m = m.difference(B(-29.6, 24.6, 22.5, 58.85, 19, PLATE), engine="manifold")   # old screen frame (end lip stays)
    m = m.union(B(-18.3, 18.3, 26.6, 56.2, PLATE - 0.05, 29.5), engine="manifold")  # close the old window
    m = stretch(m, 0, XCUT, -WIDE)
    bot = PLATE - SINK - MOD + 0.5  # walls reach 1 mm down the board edge
    fx = X0 + DW + CLR              # far wall inner face
    yl, yh = Y0 - CLR, Y0 + DH + CLR
    add = [B(X0 + 3, X0 + DW, Y0, Y0 + DH, PLATE - SINK, PLATE + 0.05),        # ledge the glass rests on
           B(fx, fx + WALL, yl - WALL, BOSS_Y, bot, PLATE + 0.05),              # far wall
           B(X0 + 3, 18, yl - WALL, yl, bot, PLATE + 0.05),                     # lower wall (stops before the gpio)
           B(X0 + 3, X0 + DW - 0.4, yh, yh + WALL, bot, PLATE + 0.05)]          # upper wall (stops before the boss)
    m = m.union(trimesh.util.concatenate(add), engine="manifold")
    gx, gy = glass_centre()
    cut = [B(gx - WIN_W / 2, gx + WIN_W / 2, gy - WIN_H / 2, gy + WIN_H / 2, PLATE - SINK - 1, 31),  # window
           B(INNER + 0.4, X0 + 2.5, Y0 + 1.5, 54.5, 19, PLATE + POCKET)]                         # plug pocket + lip cut
    m = m.difference(trimesh.util.concatenate(cut), engine="manifold")
    m.apply_translation([0, 0, UP])  # sits on the taller shell
    return ok(m, "deckel.stl")


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    shell("unterschale.stl").export(f"{out}/unterschale_v5.stl")
    shell("unterschale_schrauben.stl").export(f"{out}/unterschale_schrauben_v5.stl")
    lid().export(f"{out}/deckel_v5.stl")
    print("glass centre", glass_centre(), "plug room", round(X0 - INNER - 0.4, 1), "mm")
