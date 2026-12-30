"""Draws a room as the console would, with all layers, and changes in the middle of the picture."""

from cutscene_game import Screen

from ff4workshop.simulator.cpu import LINES

Pixels = list[list[tuple[int, int, int]]]
WIDTH, HEIGHT = 256, 224
_DATA_PORTS = {0x2104, 0x2118, 0x2119, 0x2122, 0x2180}
_FIRST_DARK = 225
_WITH_LAYER_3_IN_FRONT = ("3h", "s3", "1h", "2h", "s2", "1l", "2l", "s1", "3l", "s0")
_ORDER = ("s3", "1h", "2h", "s2", "1l", "2l", "s1", "3h", "s0", "3l")


class Room(Screen):
    """Remembers on which line the registers for the picture are written."""

    def __init__(self, rom: bytes) -> None:
        self.at_start: dict[int, object] = {}
        self.written: list[tuple[int, int, object]] = []
        self.last_begun = 0
        super().__init__(rom)

    def read(self, address: int) -> int:
        """Menus wait until the first bit here says that a new picture has begun."""
        if address & 0xFFFF == 0x4210 and address >> 16 not in (0x7E, 0x7F):
            now = self.count - self._since_nmi
            new, self.last_begun = now != self.last_begun, now
            return 0x80 if new else 0
        return super().read(address)

    @property
    def line(self) -> int:
        """The line that is drawn now. Below the picture it is less than 0."""
        line = self._since_nmi * LINES // self.NMI_EVERY + _FIRST_DARK
        return line - LINES

    def _registers(self) -> dict[int, object]:
        return {
            **{low: self.io[low] for low in range(0x2100, 0x2134)},
            **self.turned,
            0x2132: tuple(self.fixed_colour),
        }

    def _write_io(self, low: int, value: int) -> None:
        super()._write_io(low, value)
        if 0x2100 <= low < 0x2134 and low not in _DATA_PORTS:
            now = self.turned.get(low, value)
            now = tuple(self.fixed_colour) if low == 0x2132 else now
            self.written.append((self.line, low, now))

    def _interrupt(self, vector: int) -> None:
        if vector == 0xFFEA:
            self.at_start, self.written = self._registers(), []
        super()._interrupt(vector)

    def next_screen(self, count: int = 1) -> None:
        """Run up to the moment before the next picture is prepared."""
        for _ in range(count):
            end = self.count + self.NMI_EVERY - 2 - self._since_nmi
            if end <= self.count:
                self.step()
                self.step()
                end = self.count + self.NMI_EVERY - 2 - self._since_nmi
            while self.count < end:
                self.go(frozenset(), min(end - self.count, 200))

    def draw(self) -> Pixels:
        """The picture that was on the screen since the last interrupt."""
        registers, rows = dict(self.at_start), []
        writes = list(self.written)
        colours = _colours(self)
        for y in range(HEIGHT):
            while writes and writes[0][0] <= y:
                _, low, value = writes.pop(0)
                registers[low] = value
            rows.append(_row(self, registers, colours, y))
        return rows


def _colours(cpu) -> list[tuple[int, int, int]]:
    words = (cpu.colours[i] | cpu.colours[i + 1] << 8 for i in range(0, 512, 2))
    return [tuple(word >> shift & 31 for shift in (0, 5, 10)) for word in words]


def _layer(cpu, registers, number: int, y: int) -> list[tuple[bool, int]]:
    """The colours of one line of a layer, and whether they are in front."""
    vram, depth = cpu.vram, 2 if number == 2 else 4
    place = registers[0x2107 + number]
    base = (place & 0xFC) << 9
    tiles = (registers[0x210B + number // 2] >> 4 * (number & 1) & 15) << 13
    right, down = registers[0x210D + number * 2], registers[0x210E + number * 2]
    size, result = depth * 8, []
    map_y = y + down & (511 if place & 2 else 255)
    for x in range(WIDTH):
        map_x = x + right & (511 if place & 1 else 255)
        at = base + ((map_y >> 3 & 31) * 32 + (map_x >> 3 & 31)) * 2
        at += 0x800 if map_x & 256 else 0
        at += (0x1000 if place & 1 else 0x800) if map_y & 256 else 0
        word = vram[at & 0xFFFF] | vram[at + 1 & 0xFFFF] << 8
        line = 7 - (map_y & 7) if word & 0x8000 else map_y & 7
        bit = map_x & 7 if word & 0x4000 else 7 - (map_x & 7)
        start = tiles + (word & 1023) * size + line * 2
        index = sum(
            (vram[start + more & 0xFFFF] >> bit & 1) << i
            for i, more in enumerate((0, 1, 16, 17)[:depth])
        )
        palette = (word >> 10 & 7) * (1 << depth)
        result.append((bool(word & 0x2000), palette + index if index else 0))
    return result


def _sprites(cpu, registers, y: int) -> list[tuple[int, int]]:
    choice, sprites, vram = registers[0x2101], cpu.sprites, cpu.vram
    tiles, gap = (choice & 7) << 14, ((choice >> 3 & 3) + 1) << 13
    result = [(-1, 0)] * WIDTH
    for i in reversed(range(128)):
        more = sprites[512 + i // 4] >> (i % 4 * 2) & 3
        left, top, tile, look = sprites[i * 4 : i * 4 + 4]
        left, size = left - 256 * (more & 1), 16 if more >> 1 else 8
        row = y - top & 255
        if row >= size:
            continue
        for column in range(size):
            if not 0 <= left + column < WIDTH:
                continue
            across = size - 1 - column if look & 0x40 else column
            down = size - 1 - row if look & 0x80 else row
            piece = (tile & 0xF0) + (down >> 3 << 4) & 0xF0 | tile + (across >> 3) & 15
            at = tiles + piece * 32 + (gap if look & 1 else 0) + (down & 7) * 2
            bit = 7 - (across & 7)
            index = sum(
                (vram[at + more_ & 0xFFFF] >> bit & 1) << n
                for n, more_ in enumerate((0, 1, 16, 17))
            )
            if index:
                result[left + column] = look >> 4 & 3, 128 + (look >> 1 & 7) * 16 + index
    return result


def _row(cpu, registers, colours, y: int) -> list[tuple[int, int, int]]:
    screen = registers[0x2100]
    if screen & 0x80:
        return [(0, 0, 0)] * WIDTH
    main, below, math = registers[0x212C], registers[0x212D], registers[0x2131]
    shown = main | below
    layers = [_layer(cpu, registers, n, y) if shown >> n & 1 else None for n in range(3)]
    sprites = _sprites(cpu, registers, y) if shown & 0x10 else None
    order = _WITH_LAYER_3_IN_FRONT if registers[0x2105] & 8 else _ORDER
    row = []
    for x in range(WIDTH):
        found = []
        for on in (main, below):
            index, layer = 0, 5
            for name in order:
                if name[0] == "s":
                    if on & 0x10 and sprites[x][0] == int(name[1]):
                        index, layer = sprites[x][1], 4
                        break
                elif on >> int(name[0]) - 1 & 1:
                    front, value = layers[int(name[0]) - 1][x]
                    if value and front == (name[1] == "h"):
                        index, layer = value, int(name[0]) - 1
                        break
            found.append((index, layer))
        (index, layer), (under, under_layer) = found
        colour = colours[index]
        if math >> layer & 1 and not (layer == 4 and index < 192):
            fixed = not registers[0x2130] & 2 or under_layer == 5
            other = registers[0x2132] if fixed else colours[under]
            half = math & 0x40 and not (fixed and registers[0x2130] & 2)
            sign = -1 if math & 0x80 else 1
            colour = tuple(
                min(31, max(0, a + sign * b) >> (1 if half else 0))
                for a, b in zip(colour, other, strict=True)
            )
        light = screen & 15
        row.append(tuple(part * light // 15 * 255 // 31 for part in colour))
    return row
