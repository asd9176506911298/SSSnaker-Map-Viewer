"""Draw arena maps with the game's textures and mark secret entrances."""
import math

import texture2ddecoder
from PIL import Image, ImageDraw

from assets import decode_uuid

TILE = 600  # size of one overview cell


def num(d, key, default=0.0):
    value = d.get(key)
    return default if value is None else float(value)


class Sprites:
    """Cuts sprite frames out of the atlas textures."""

    def __init__(self, assets):
        self.assets = assets
        self.textures, self.atlases, self.images = {}, {}, {}

    def atlas(self, name):
        """Atlas name -> {frame name: frame uuid}."""
        if name not in self.atlases:
            table = {}
            for uuid in self.assets.named(name):
                found = self.assets.section(uuid)
                if not found:
                    continue
                uuids, sec = found
                head = sec[0][0]
                if isinstance(head, list) and len(head) > 2 and str(head[1]).startswith(name):
                    items = head[2][1:]
                    for j in range(0, len(items), 3):
                        frame, _, k = items[j:j + 3]
                        table[frame] = decode_uuid(uuids[sec[5][k]])
            self.atlases[name] = table
        return self.atlases[name]

    def texture(self, uuid):
        if uuid not in self.textures:
            for prefix, stem in list(self.assets.by_stem):
                if stem != uuid:
                    continue
                for key in self.assets.by_stem[(prefix, stem)]:
                    if "/native/" not in key:
                        continue
                    data = self.assets.path(key).read_bytes()
                    if key.endswith(".astc"):
                        w = int.from_bytes(data[7:10], "little")
                        h = int.from_bytes(data[10:13], "little")
                        raw = texture2ddecoder.decode_astc(data[16:], w, h, data[4], data[5])
                        self.textures[uuid] = Image.frombytes("RGBA", (w, h), raw, "raw", "BGRA")
                    else:
                        self.textures[uuid] = Image.open(self.assets.path(key)).convert("RGBA")
        return self.textures[uuid]

    def get(self, atlas, name):
        """Return (cropped frame, frame info), or None if missing."""
        table = self.atlas(atlas)
        if name not in table:  # animation: use the first frame
            frames = sorted(n for n in table if n.startswith(name))
            if not name.endswith("_") or not frames:
                return None
            name = frames[0]
        uuid = table[name]
        if uuid not in self.images:
            uuids, sec = self.assets.section(uuid)
            info = sec[0][0]
            tex = self.texture(decode_uuid(uuids[sec[5][0]]))
            x, y, w, h = info["rect"]
            if info.get("rotated"):
                img = tex.crop((x, y, x + h, y + w)).transpose(Image.Transpose.ROTATE_90)
            else:
                img = tex.crop((x, y, x + w, y + h))
            self.images[uuid] = (img, info)
        return self.images[uuid]


class Canvas:
    def __init__(self, x0, y0, x1, y1, color=(0, 0, 0, 255)):
        self.x0, self.y1 = x0, y1
        self.img = Image.new("RGBA", (int(x1 - x0), int(y1 - y0)), color)

    def xy(self, x, y):  # the game y axis points up, image y points down
        return x - self.x0, self.y1 - y

    def sprite(self, src, d, w, h, ox=0.0, oy=0.0, alpha=1.0):
        """Paste a frame using Cocos anchor / scale / angle."""
        ax, ay = num(d, "ax", 0.5), num(d, "ay", 0.5)
        sx, sy = num(d, "sx", 1), num(d, "sy", 1)
        px, py = num(d, "x") + ox, num(d, "y") + oy
        a = math.radians(num(d, "ag"))
        cos, sin = math.cos(a), math.sin(a)
        if not (w and h and sx and sy):
            return
        corners = []
        for lx in (-ax * w, (1 - ax) * w):
            for ly in (-ay * h, (1 - ay) * h):
                rx, ry = lx * sx, ly * sy
                corners.append(self.xy(px + rx * cos - ry * sin, py + rx * sin + ry * cos))
        left = max(0, math.floor(min(c[0] for c in corners)))
        top = max(0, math.floor(min(c[1] for c in corners)))
        right = min(self.img.width, math.ceil(max(c[0] for c in corners)))
        bottom = min(self.img.height, math.ceil(max(c[1] for c in corners)))
        if right <= left or bottom <= top:
            return

        def source(u, v):  # canvas pixel -> frame pixel
            dx, dy = self.x0 + left + u - px, self.y1 - (top + v) - py
            lx = (dx * cos + dy * sin) / sx
            ly = (-dx * sin + dy * cos) / sy
            return (lx + ax * w) * src.width / w, ((1 - ay) * h - ly) * src.height / h

        c, f = source(0, 0)
        a1, d1 = source(1, 0)
        b1, e1 = source(0, 1)
        piece = src.transform((right - left, bottom - top), Image.Transform.AFFINE,
                              (a1 - c, b1 - c, c, d1 - f, e1 - f, f), Image.Resampling.BILINEAR)
        if alpha < 1:
            piece.putalpha(piece.getchannel("A").point(lambda v: int(v * alpha)))
        self.img.alpha_composite(piece, (left, top))


def tiled(src, w, h):
    w, h = max(1, round(w)), max(1, round(h))
    out = Image.new("RGBA", (w, h))
    for x in range(0, w, src.width):
        for y in range(h - src.height, -src.height, -src.height):  # tile from the bottom left
            out.paste(src, (x, y))
    return out


class Renderer:
    def __init__(self, sprites, theme):
        self.sprites = sprites
        self.floor, self.path, self.ground = (f"TP_Map_{k}_{theme}" for k in ("Floor", "Path", "Ground"))
        self.missing = set()

    def find(self, atlas, name):
        for a in (atlas, self.floor, self.path, self.ground):
            found = self.sprites.get(a, name)
            if found:
                return found
        self.missing.add(name)
        return None

    def decorate(self, canvas, items, atlas, ox=0.0, oy=0.0, alpha=1.0):
        """Regular decorations (the game's createDecorate)."""
        for d in items or []:
            ty = int(num(d, "ty"))
            found = ty != 2 and d.get("res") and self.find(atlas, d["res"])
            if not found:
                continue
            src, info = found
            mode = int(num(d, "mode"))
            if mode == 0:  # CUSTOM
                w, h = num(d, "wt"), num(d, "ht")
            elif mode == 2 or not d.get("trim", 1):  # RAW
                w, h = info["originalSize"]
            else:  # TRIMMED
                w, h = src.size
            if int(num(d, "type")) == 2 and w and h:
                src = tiled(src, w, h)
            canvas.sprite(src, d, w, h, ox, oy, alpha)

    def paths(self, canvas, items):
        """Main map paths (the game's _createPath); ty is the sprite type."""
        for d in sorted(items or [], key=lambda d: num(d, "z")):
            found = d.get("res") and self.find(self.path, d["res"])
            if not found:
                continue
            src = found[0]
            w, h = num(d, "wt") or src.width, num(d, "ht") or src.height
            if int(num(d, "ty")) == 2:
                src = tiled(src, w, h)
            canvas.sprite(src, d, w, h)

    def groups(self, canvas, items):
        """Cliffs / blocks: sprite groups positioned relative to their centre."""
        for group in items or []:
            col = group.get("col") or {}
            self.decorate(canvas, group.get("ui"), self.ground, num(col, "x"), num(col, "y"))

    def main_map(self, canvas, m):
        bg = m.get("bg")
        if bg:
            found = self.find(self.floor, bg.get("res"))
            if found:
                canvas.sprite(found[0], {"x": bg.get("x"), "y": bg.get("y")}, num(bg, "wt"), num(bg, "ht"))
        self.decorate(canvas, m.get("floor"), self.floor)
        self.groups(canvas, m.get("cliff"))
        self.paths(canvas, m.get("path"))
        self.decorate(canvas, m.get("ground"), self.ground)
        self.groups(canvas, m.get("block"))
        self.decorate(canvas, m.get("up"), self.ground)
        self.decorate(canvas, m.get("top"), self.floor)

    def room(self, canvas, r):
        self.decorate(canvas, r.get("floorImages"), self.floor, alpha=0.4)
        self.groups(canvas, r.get("cl"))
        self.decorate(canvas, r.get("roomImages"), self.path)
        self.decorate(canvas, r.get("pathImages"), self.path)
        self.decorate(canvas, r.get("groundImages"), self.ground)
        self.groups(canvas, r.get("bl"))


def bounds(lines, margin):
    xs = [num(w, k) for w in lines for k in ("x0", "x1")]
    ys = [num(w, k) for w in lines for k in ("y0", "y1")]
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def mark_door(img, door, cx, cy, k=1.0, thick=1.0):
    """Draw the entrance box and arrow. (cx, cy) is in image pixels, k is the image scale."""
    pen = ImageDraw.Draw(img)
    red = (255, 30, 30)
    w, h = max(30, num(door, "wt") * k), max(30, num(door, "ht") * k)  # keep it visible after downscaling
    line = max(2, round(7 * thick))
    pen.rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], outline=red, width=line)
    # tag = side the snake leaves from (1 top, 2 bottom, 3 left, 4 right); the arrow comes from that side
    side = {1: (0, -1), 2: (0, 1), 3: (-1, 0), 4: (1, 0)}.get(int(num(door, "tag")))
    if not side:
        return
    dx, dy = side
    half = (w if dx else h) / 2
    gap, length, wing = half + 10 * thick, 34 * thick, 24 * thick
    head = (cx + dx * gap, cy + dy * gap)
    base = (head[0] + dx * length, head[1] + dy * length)
    tail = (cx + dx * (half + 130 * thick), cy + dy * (half + 130 * thick))
    pen.line([tail, base], fill=red, width=max(3, round(14 * thick)))
    pen.polygon([head, (base[0] - dy * wing, base[1] + dx * wing), (base[0] + dy * wing, base[1] - dx * wing)],
                fill=red)


def render(renderer, name, data, folder):
    """Save the full map and return the overview tile."""
    lines = data.get("lL") or []
    if not lines:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    rooms = data.get("challengeMap") or []
    doors = [r["door"] for r in rooms if r.get("door")]
    room_lines = [w for r in rooms for w in (r.get("lL") or [])]

    # full image: main map + translucent secret room + entrance
    boxes = [bounds(lines, 250)] + ([bounds(room_lines, 100)] if room_lines else [])
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    canvas = Canvas(x0, y0, x1, y1)
    renderer.main_map(canvas, data)
    layer = Canvas(x0, y0, x1, y1, color=(0, 0, 0, 0))
    for r in rooms:
        renderer.room(layer, r)
    layer.img.putalpha(layer.img.getchannel("A").point(lambda v: int(v * 0.7)))
    canvas.img.alpha_composite(layer.img)
    for door in doors:
        mark_door(canvas.img, door, *canvas.xy(num(door, "x"), num(door, "y")))
    canvas.img.convert("RGB").save(folder / f"{name.split('_')[-1]}.webp", quality=85)

    # tile: main map only, square crop; mark after resizing so lines stay readable
    left, bottom, right, top = bounds(lines, 90)
    side = max(right - left, top - bottom)
    mx, my = (left + right) / 2, (bottom + top) / 2
    square = Canvas(mx - side / 2, my - side / 2, mx + side / 2, my + side / 2)
    renderer.main_map(square, data)
    tile = square.img.resize((TILE, TILE), Image.Resampling.LANCZOS).convert("RGB")
    k = TILE / square.img.width
    for door in doors:
        px, py = square.xy(num(door, "x"), num(door, "y"))
        mark_door(tile, door, px * k, py * k, k, thick=0.65)
    return tile


def overview(tiles, path):
    """tiles = {group number: tile}; each group covers 10 stages, laid out 5 per row."""
    gap = 8
    rows = math.ceil(max(tiles) / 5)
    sheet = Image.new("RGB", (5 * TILE + 6 * gap, rows * TILE + (rows + 1) * gap), (20, 16, 36))
    for n, tile in tiles.items():
        x = gap + (n - 1) % 5 * (TILE + gap)
        y = gap + (n - 1) // 5 * (TILE + gap)
        sheet.paste(tile, (x, y))
        pen = ImageDraw.Draw(sheet)
        label = f"{n * 10 - 9}-{n * 10}"
        box = pen.textbbox((x + 12, y + 8), label, font_size=44)
        pen.rectangle([x, y, box[2] + 12, box[3] + 10], fill=(0, 0, 0))
        pen.text((x + 12, y + 8), label, fill=(255, 255, 255), font_size=44)
    sheet.save(path, quality=88)
