"""Desktop-only color study in encoded sRGB. No camera SDK or device paths."""
import argparse
import csv
import io
import itertools
import math
import numbers
import re
from pathlib import Path
from statistics import median

GRID = 17
MAX_CUBE_GRID = 33
_INT_RE = re.compile(r"^[+-]?\d+$")


def _check_finite_number(value, name="value"):
    if (
        isinstance(value, bool)
        or type(value).__name__ == "bool_"
        or not isinstance(value, numbers.Real)
    ):
        raise ValueError(f"{name} must be a finite real number")
    fv = float(value)
    if not math.isfinite(fv):
        raise ValueError(f"{name} must be finite")
    return fv


def _check_unit_value(value, name="value"):
    fv = _check_finite_number(value, name)
    if not 0.0 <= fv <= 1.0:
        raise ValueError(f"{name} must be within [0.0, 1.0]")
    return fv


def _check_triplet(values, name="triplet", unit=False):
    if isinstance(values, (str, bytes, bytearray)):
        raise ValueError(f"{name} must be a 3-element sequence")
    try:
        items = list(values)
    except TypeError as exc:
        raise ValueError(f"{name} must be a 3-element sequence") from exc
    if len(items) != 3:
        raise ValueError(f"{name} must have exactly 3 elements")
    checker = _check_unit_value if unit else _check_finite_number
    return tuple(checker(v, name) for v in items)


def _srgb_to_linear(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(u):
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0
    return 12.92 * u if u <= 0.0031308 else 1.055 * (u ** (1.0 / 2.4)) - 0.055


def _smoothstep(edge0, edge1, x):
    if x <= edge0:
        return 0.0
    if x >= edge1:
        return 1.0
    t = (x - edge0) / (edge1 - edge0)
    return t * t * (3.0 - 2.0 * t)


def clear_rgb(r, g, b):
    r = _check_unit_value(r, "r")
    g = _check_unit_value(g, "g")
    b = _check_unit_value(b, "b")
    # Gentle midtone lift with exact neutral axis and fixed endpoints.
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    lift = 0.055 * y * (1 - y)
    # A small green lift only where blue dominates both red and green.
    sky = 0.045 * max(0, b - max(r, g))
    return (r + lift * (1 - r),
            g + (lift + sky) * (1 - g),
            b + lift * (1 - b))


def clear_study_02_rgb(r, g, b):
    """Linear-light CLEAR study 02: ratio-preserving lift, C1 Hermite highlight taper, skin & bright-sky refinement."""
    r = _check_unit_value(r, "r")
    g = _check_unit_value(g, "g")
    b = _check_unit_value(b, "b")
    if r == 0.0 and g == 0.0 and b == 0.0:
        return (0.0, 0.0, 0.0)
    if r == 1.0 and g == 1.0 and b == 1.0:
        return (1.0, 1.0, 1.0)
    rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
    y = 0.2126 * rl + 0.7152 * gl + 0.0722 * bl
    m = max(rl, gl, bl)

    # 1. Ratio-preserving midtone luminance lift with C1 Hermite highlight taper.
    rise = _smoothstep(0.0, 0.07, y)
    taper_y = 1.0 - _smoothstep(0.24, 0.86, y)
    taper_m = 1.0 - _smoothstep(0.42, 0.92, m)
    gain = 1.0 + 0.120 * rise * taper_y * taper_m
    rl1, gl1, bl1 = rl * gain, gl * gain, bl * gain

    # 2. Clean skin-tone protection (warm skin ~15..55 deg): anti-yellow cleanup without greening (da* >= 0).
    if rl > gl > bl and m > 1e-4:
        rg_ratio = (rl - gl) / m
        gb_ratio = (gl - bl) / m
        w_skin = (
            _smoothstep(0.03, 0.14, rg_ratio)
            * (1.0 - _smoothstep(0.32, 0.55, rg_ratio))
            * _smoothstep(0.02, 0.12, gb_ratio)
            * _smoothstep(0.03, 0.16, y)
            * (1.0 - _smoothstep(0.55, 0.90, m))
        )
        bl1 += w_skin * (0.125 * (gl - bl) + 0.0085 * (1.0 - bl1))
        rl1 += w_skin * (0.015 * (rl - gl))

    # 3. Active bright-sky cyan-blue refinement (Y_srgb ~ 0.45..0.92, RGB 150..238).
    if bl > gl and bl > rl and gl >= 0.90 * rl:
        sky_excess = bl - max(rl, gl)
        w_sky = (
            _smoothstep(0.003, 0.035, sky_excess)
            * _smoothstep(0.08, 0.24, y)
            * (1.0 - _smoothstep(0.76, 0.96, m))
        )
        gl1 += w_sky * 0.044 * (1.0 - gl1)
        bl1 += w_sky * 0.028 * (1.0 - bl1)

    return (_linear_to_srgb(rl1), _linear_to_srgb(gl1), _linear_to_srgb(bl1))


def fl_inspired_research_01_rgb(r, g, b):
    """RESEARCH-ONLY FL-INSPIRED study 01 (NOT verified Sony A7C II FL; 0% similarity claim)."""
    r = _check_unit_value(r, "r")
    g = _check_unit_value(g, "g")
    b = _check_unit_value(b, "b")
    if r == 0.0 and g == 0.0 and b == 0.0:
        return (0.0, 0.0, 0.0)
    if r == 1.0 and g == 1.0 and b == 1.0:
        return (1.0, 1.0, 1.0)
    rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
    y = 0.2126 * rl + 0.7152 * gl + 0.0722 * bl
    m = max(rl, gl, bl)

    # 1. Filmic contrast with clean shadow toe and soft highlight roll-off.
    ys = _linear_to_srgb(y)
    sc = -0.021 * math.sin(2.0 * math.pi * ys) * _smoothstep(0.04, 0.22, ys) * (1.0 - _smoothstep(0.78, 1.0, ys))
    hi_comp = -0.015 * math.sin(math.pi * _smoothstep(0.48, 1.0, ys)) * (1.0 - _smoothstep(0.92, 1.0, ys))
    ys_target = max(0.0, min(1.0, ys + sc + hi_comp))
    y_target = _srgb_to_linear(ys_target)
    scale = (y_target / y) if y > 1e-6 else 1.0
    if m * scale > 1.0:
        t_head = _smoothstep(0.65, 0.98, m)
        max_safe = (1.0 / m) if m > 1e-6 else 1.0
        scale = scale * (1.0 - t_head) + min(scale, max_safe) * t_head
    rl1, gl1, bl1 = rl * scale, gl * scale, bl * scale
    y1 = 0.2126 * rl1 + 0.7152 * gl1 + 0.0722 * bl1

    # Regional masks: skin, Northwest Vietnam landscape greens, and sky blues.
    w_skin = 0.0
    if rl > gl and rl > bl and m > 1e-4:
        rg_ratio = (rl - gl) / m
        gb_ratio = (gl - bl) / m
        w_skin = (
            _smoothstep(0.01, 0.05, rg_ratio)
            * (1.0 - _smoothstep(0.35, 0.60, rg_ratio))
            * _smoothstep(-0.02, 0.05, gb_ratio)
            * _smoothstep(0.03, 0.18, y)
            * (1.0 - _smoothstep(0.68, 0.92, m))
        )
    w_green = 0.0
    if gl > bl and gl > 0.88 * rl and m > 1e-4:
        g_excess = (gl - bl) / m
        w_green = (
            _smoothstep(0.03, 0.18, g_excess)
            * _smoothstep(0.015, 0.10, (gl - 0.88 * rl) / m)
            * _smoothstep(0.02, 0.12, y)
            * (1.0 - _smoothstep(0.60, 0.90, m))
        )
    w_blue = 0.0
    if bl > gl and bl > rl and gl >= 0.88 * rl and m > 1e-4:
        sky_ex = (bl - max(rl, gl)) / m
        w_blue = (
            _smoothstep(0.012, 0.10, sky_ex)
            * _smoothstep(0.06, 0.22, y)
            * (1.0 - _smoothstep(0.75, 0.96, m))
        )

    # 2. Subtle muted filmic saturation without extreme teal-orange.
    sat_factor = 0.93 - 0.04 * _smoothstep(0.45, 0.92, y1)
    protect = min(1.0, 1.0 * w_skin + 1.0 * w_green + 0.85 * w_blue)
    eff_sat = sat_factor * (1.0 - protect) + 1.0 * protect
    rl2 = y1 + (rl1 - y1) * eff_sat
    gl2 = y1 + (gl1 - y1) * eff_sat
    bl2 = y1 + (bl1 - y1) * eff_sat

    # 3. Deepened moody greens.
    if w_green > 0.0:
        deepen = 1.0 - 0.065 * w_green
        rl2 = rl2 * deepen - w_green * 0.085 * max(0.0, rl2 - bl2 * 0.85)
        gl2 = gl2 * deepen
        bl2 = bl2 * deepen + w_green * 0.015 * max(0.0, gl2 - bl2)

    # 4. Crisp sky / cool blue presence.
    if w_blue > 0.0:
        rl2 *= 1.0 - 0.060 * w_blue
        gl2 *= 1.0 - 0.012 * w_blue
        bl2 += w_blue * 0.022 * (1.0 - bl2)

    # 5. Warm-natural skin preservation.
    if w_skin > 0.0:
        rl2 += w_skin * (0.020 * (1.0 - rl2) * y1 + 0.065 * (rl1 - gl1))
        gl2 += w_skin * (0.002 * (1.0 - gl2) * y1)
        bl2 += w_skin * (0.003 * (1.0 - bl2) * y1)

    return (_linear_to_srgb(rl2), _linear_to_srgb(gl2), _linear_to_srgb(bl2))


LOOKS = {
    "clear01": (
        clear_rgb,
        "HOANG CLEAR study 01 - encoded sRGB",
        "# PC study only. Input and output: full-range encoded sRGB.",
        "HOANG CLEAR",
    ),
    "clear02": (
        clear_study_02_rgb,
        "HOANG CLEAR study 02 - encoded sRGB",
        "# PC study 02 (linear-light lift, Hermite highlight taper, skin/sky refinement). Full-range encoded sRGB.",
        "HOANG CLEAR 02",
    ),
    "fl01": (
        fl_inspired_research_01_rgb,
        "HOANG FL inspired research 01 - encoded sRGB",
        "# RESEARCH-ONLY FL-INSPIRED (NOT verified Sony A7C II FL; 0% similarity claim). Full-range encoded sRGB.",
        "HOANG FL-INSPIRED 01",
    ),
}


def parse_cube(text: str):
    """Strict 3D .cube LUT parser returning (size, domain_min, domain_max, table)."""
    if type(text) is not str:
        raise ValueError("cube input must be text")
    size = None
    domain_min = None
    domain_max = None
    table = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.upper().startswith("TITLE"):
            toks = stripped.split(None, 1)
            if toks[0].upper() == "TITLE":
                if table:
                    raise ValueError(f"TITLE after table data at line {lineno}")
                continue
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        toks = line.split()
        head = toks[0].upper()
        if head == "LUT_1D_SIZE":
            raise ValueError("1D .cube LUT is not supported")
        if head == "LUT_3D_SIZE":
            if size is not None or table or len(toks) != 2 or not _INT_RE.match(toks[1]):
                raise ValueError(f"Invalid LUT_3D_SIZE at line {lineno}")
            parsed_size = int(toks[1])
            if not 2 <= parsed_size <= MAX_CUBE_GRID:
                raise ValueError(f"LUT_3D_SIZE out of bounds 2..{MAX_CUBE_GRID}: {parsed_size}")
            size = parsed_size
            continue
        if head == "DOMAIN_MIN":
            if domain_min is not None or table or len(toks) != 4:
                raise ValueError(f"Invalid DOMAIN_MIN at line {lineno}")
            try:
                vals = tuple(_check_finite_number(float(x), "DOMAIN_MIN") for x in toks[1:])
            except ValueError as exc:
                raise ValueError(f"Invalid DOMAIN_MIN value at line {lineno}") from exc
            domain_min = vals
            continue
        if head == "DOMAIN_MAX":
            if domain_max is not None or table or len(toks) != 4:
                raise ValueError(f"Invalid DOMAIN_MAX at line {lineno}")
            try:
                vals = tuple(_check_finite_number(float(x), "DOMAIN_MAX") for x in toks[1:])
            except ValueError as exc:
                raise ValueError(f"Invalid DOMAIN_MAX value at line {lineno}") from exc
            domain_max = vals
            continue
        if len(toks) != 3:
            raise ValueError(f"Invalid .cube row at line {lineno}")
        try:
            row = tuple(_check_finite_number(float(x), "sample") for x in toks)
        except ValueError as exc:
            raise ValueError(f"Non-numeric or non-finite .cube sample at line {lineno}") from exc
        table.append(row)

    if size is None:
        raise ValueError("Missing LUT_3D_SIZE in .cube file")
    if domain_min is None:
        domain_min = (0.0, 0.0, 0.0)
    if domain_max is None:
        domain_max = (1.0, 1.0, 1.0)
    if not all(lo < hi for lo, hi in zip(domain_min, domain_max)):
        raise ValueError("DOMAIN_MIN must be strictly less than DOMAIN_MAX on every channel")
    expected = size ** 3
    if len(table) != expected:
        raise ValueError(f"Expected {expected} samples for size {size}, got {len(table)}")
    return (size, domain_min, domain_max, table)


def grid_values(fn=clear_rgb):
    for blue, green, red in itertools.product(range(GRID), repeat=3):
        yield fn(red / (GRID - 1), green / (GRID - 1), blue / (GRID - 1))


def cube_text(fn=clear_rgb, title="HOANG CLEAR study 01 - encoded sRGB",
              comment="# PC study only. Input and output: full-range encoded sRGB."):
    lines = [f'TITLE "{title}"', comment,
             f'LUT_3D_SIZE {GRID}', 'DOMAIN_MIN 0 0 0', 'DOMAIN_MAX 1 1 1']
    lines.extend(" ".join(f"{v:.7f}" for v in color) for color in grid_values(fn))
    return "\n".join(lines) + "\n"


def read_srgb(source, assume_srgb):
    from PIL import Image, ImageCms, ImageOps
    if type(assume_srgb) is not bool:
        raise ValueError("assume_srgb must be bool")
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
    with Image.open(source) as original:
        if original.mode != "RGB":
            raise ValueError("Use an 8-bit RGB export")
        tagged = original.info.get("icc_profile")
        im = ImageOps.exif_transpose(original)
        if tagged:
            im = ImageCms.profileToProfile(
                im, ImageCms.ImageCmsProfile(io.BytesIO(tagged)), srgb, outputMode="RGB")
        elif original.getexif().get_ifd(0x8769).get(40961) != 1 and not assume_srgb:
            raise ValueError("Untagged image requires --assume-srgb")
        return im.copy(), srgb.tobytes()


def save_png(result, target, profile):
    if target.suffix.lower() != ".png":
        raise ValueError("Preview output must be a new PNG file")
    with target.open("xb") as out:
        result.save(out, format="PNG", icc_profile=profile)


def preview(source, target, assume_srgb, fn=clear_rgb):
    from PIL import ImageFilter
    im, profile = read_srgb(source, assume_srgb)
    save_png(im.filter(ImageFilter.Color3DLUT(GRID, list(grid_values(fn)))), target, profile)


def compare(source, target, assume_srgb, strengths, fn=clear_rgb, label="HOANG CLEAR"):
    """Render one labelled panel per strength, blended in display sRGB."""
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    if type(assume_srgb) is not bool:
        raise ValueError("assume_srgb must be bool")
    if not strengths or len(strengths) > 8 or any(type(x) is not int or not 0 <= x <= 100 for x in strengths):
        raise ValueError("Specify one to eight integer strengths from 0 to 100")
    im, profile = read_srgb(source, assume_srgb)
    full = im.filter(ImageFilter.Color3DLUT(GRID, list(grid_values(fn))))
    w, h = im.size if max(im.size) <= 540 else ImageOps.contain(im, (540, 540)).size
    cols = min(len(strengths), 3)
    sheet = Image.new("RGB", (w * cols, (h + 28) * math.ceil(len(strengths) / cols)), "#181818")
    draw = ImageDraw.Draw(sheet)
    for index, strength in enumerate(strengths):
        panel = Image.blend(im, full, strength / 100).resize((w, h), Image.Resampling.LANCZOS)
        x, y = index % cols * w, index // cols * (h + 28)
        sheet.paste(panel, (x, y))
        draw.text((x + 4, y + h + 6), f"{label} {strength}%", fill="white")
    save_png(sheet, target, profile)


def lab(rgb):
    r, g, b = _check_triplet(rgb, "rgb", unit=True)
    rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
    x = (0.4124564 * rl + 0.3575761 * gl + 0.1804375 * bl) / 0.95047
    y = 0.2126729 * rl + 0.7151522 * gl + 0.0721750 * bl
    z = (0.0193339 * rl + 0.1191920 * gl + 0.9503041 * bl) / 1.08883

    def f(v):
        d = 6 / 29
        return v ** (1 / 3) if v > d ** 3 else v / (3 * d * d) + 4 / 29

    fx, fy, fz = map(f, (x, y, z))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def de00(first, second):
    # CIEDE2000 with unit parametric factors, Lab inputs with common white.
    l1, a1, b1 = _check_triplet(first, "first", unit=False)
    l2, a2, b2 = _check_triplet(second, "second", unit=False)
    cmean = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(cmean ** 7 / (cmean ** 7 + 25 ** 7)))
    a1, a2 = (1 + g) * a1, (1 + g) * a2
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    h1, h2 = (math.degrees(math.atan2(b, a)) % 360 for a, b in [(a1, b1), (a2, b2)])
    dh = h2 - h1
    if c1 * c2 == 0:
        dh = 0
        hbar = h1 + h2
    elif abs(dh) <= 180:
        hbar = (h1 + h2) / 2
    else:
        dh += -360 if dh > 0 else 360
        hbar = (h1 + h2 + (360 if h1 + h2 < 360 else -360)) / 2

    def cos(angle):
        return math.cos(math.radians(angle))

    t = 1 - 0.17 * cos(hbar - 30) + 0.24 * cos(2 * hbar) + 0.32 * cos(3 * hbar + 6) - 0.20 * cos(4 * hbar - 63)
    lbar, cbar = (l1 + l2) / 2, (c1 + c2) / 2
    sl = 1 + 0.015 * (lbar - 50) ** 2 / math.sqrt(20 + (lbar - 50) ** 2)
    sc, sh = 1 + 0.045 * cbar, 1 + 0.015 * cbar * t
    theta = 30 * math.exp(-((hbar - 275) / 25) ** 2)
    rt = -2 * math.sqrt(cbar ** 7 / (cbar ** 7 + 25 ** 7)) * math.sin(math.radians(2 * theta))
    dl = (l2 - l1) / sl
    dc = (c2 - c1) / sc
    d_h = 2 * math.sqrt(c1 * c2) * math.sin(math.radians(dh / 2)) / sh
    return math.sqrt(max(0, dl * dl + dc * dc + d_h * d_h + rt * dc * d_h))


def measure(source, target):
    rows = []
    with source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        expected = ["scene", "patch", "ref_r", "ref_g", "ref_b", "test_r", "test_g", "test_b"]
        if reader.fieldnames != expected:
            raise ValueError("Required CSV header: " + ",".join(expected))
        seen = set()
        for line, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Wrong number of fields at line {line}")
            key = (row["scene"].strip(), row["patch"].strip())
            if not all(key) or key in seen:
                raise ValueError(f"Invalid or duplicate scene/patch at line {line}")
            seen.add(key)
            values = [_check_finite_number(float(row[k]), k) / 255 for k in expected[2:]]
            if not all(0.0 <= v <= 1.0 for v in values):
                raise ValueError(f"RGB outside finite 0..255 at line {line}")
            ref, test = lab(values[:3]), lab(values[3:])
            rows.append((*key, de00(ref, test), *(t - r for t, r in zip(test, ref))))
    if not rows:
        raise ValueError("No patch pairs")
    with target.open("x", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scene", "patch", "delta_e00", "delta_L", "delta_a", "delta_b"])
        w.writerows(rows)
    errors = sorted(r[2] for r in rows)
    print(f"n={len(rows)} median={median(errors):.4f} "
          f"p95_nearest_rank={errors[math.ceil(.95*len(errors))-1]:.4f} max={errors[-1]:.4f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    export = sub.add_parser("export-clear")
    export.add_argument("output", type=Path)
    export.add_argument("--look", choices=tuple(LOOKS), default="clear01")
    show = sub.add_parser("preview-clear")
    show.add_argument("input", type=Path)
    show.add_argument("output", type=Path)
    show.add_argument("--assume-srgb", action="store_true")
    show.add_argument("--look", choices=tuple(LOOKS), default="clear01")
    compare_cmd = sub.add_parser("compare-clear")
    compare_cmd.add_argument("input", type=Path)
    compare_cmd.add_argument("output", type=Path)
    compare_cmd.add_argument("--strengths", type=int, nargs="+", default=[0, 25, 50, 75, 100])
    compare_cmd.add_argument("--assume-srgb", action="store_true")
    compare_cmd.add_argument("--look", choices=tuple(LOOKS), default="clear01")
    pairs = sub.add_parser("measure-pairs")
    pairs.add_argument("input", type=Path)
    pairs.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.operation == "export-clear":
        fn, title, comment, _ = LOOKS[args.look]
        with args.output.open("x", encoding="ascii", newline="\n") as f:
            f.write(cube_text(fn=fn, title=title, comment=comment))
    elif args.operation == "preview-clear":
        fn, *_ = LOOKS[args.look]
        preview(args.input, args.output, args.assume_srgb, fn=fn)
    elif args.operation == "compare-clear":
        fn, _, _, label = LOOKS[args.look]
        compare(args.input, args.output, args.assume_srgb, args.strengths, fn=fn, label=label)
    else:
        measure(args.input, args.output)


if __name__ == "__main__":
    main()
