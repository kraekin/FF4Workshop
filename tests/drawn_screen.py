"""Draws what the simulated console shows, to compare it with pictures of the editor."""

Rows = list[list[tuple[int, int, int]]]
WIDTH, HEIGHT = 256, 224
_SIZES = {0: (8, 16), 1: (8, 32), 2: (8, 64), 3: (16, 32), 4: (16, 64), 5: (32, 64)}
_ORDERS = {0: (0,), 1: (0, 1), 2: (0, 0), 3: (0, 0, 1, 1), 4: (0, 1, 2, 3)}
"""Which registers one line of a table is for."""


def _signed(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def _colours(cpu) -> list[tuple[int, int, int]]:
    words = (cpu.colours[i] | cpu.colours[i + 1] << 8 for i in range(0, 512, 2))
    return [tuple((word >> shift & 31) * 255 // 31 for shift in (0, 5, 10)) for word in words]


def _line_changes(cpu, channels: int) -> dict[int, list[tuple[int, int]]]:
    """Which registers change on which lines while the screen is drawn."""
    changes: dict[int, list[tuple[int, int]]] = {}
    for channel in range(8):
        if not channels >> channel & 1:
            continue
        base = 0x4300 + channel * 16
        mode, target = cpu.io[base], 0x2100 + cpu.io[base + 1]
        at, bank = cpu.io[base + 2] | cpu.io[base + 3] << 8, cpu.io[base + 4] << 16
        far, line = cpu.io[base + 7] << 16, 0
        while line < HEIGHT and (control := cpu.read(bank | at)):
            at += 1
            pointer = 0
            if mode & 0x40:
                pointer = far | cpu.read(bank | at) | cpu.read(bank | at + 1) << 8
                at += 2
            for index in range(control & 0x7F or 128):
                if index == 0 or control & 0x80:
                    for register in _ORDERS[mode & 7]:
                        value = cpu.read(pointer if mode & 0x40 else bank | at)
                        changes.setdefault(line, []).append((target + register, value))
                        if mode & 0x40:
                            pointer += 1
                        else:
                            at += 1
                line += 1
    return changes


def _pixel(vram, at: int, bit: int) -> int:
    planes = (vram[at + more & 0xFFFF] for more in (0, 1, 16, 17))
    return sum((plane >> bit & 1) << i for i, plane in enumerate(planes))


def _draw_turned(cpu, rows: Rows, palette) -> None:
    """The map seen from above, as on world maps."""
    registers, latch, vram = dict(cpu.turned), 0, cpu.vram
    changes = _line_changes(cpu, cpu.lines)
    for y in range(HEIGHT):
        for register, value in changes.get(y, ()):
            if register in registers:
                registers[register], latch = value << 8 | latch, value
        a, b, c, d = (_signed(registers[r], 16) for r in range(0x211B, 0x211F))
        middle_x, middle_y, right, down = (
            _signed(registers[r], 13) for r in (0x211F, 0x2120, 0x210D, 0x210E)
        )
        for x in range(WIDTH):
            across, along = x + right - middle_x, y + down - middle_y
            map_x = ((a * across + b * along >> 8) + middle_x) & 1023
            map_y = ((c * across + d * along >> 8) + middle_y) & 1023
            tile = vram[((map_y >> 3) * 128 + (map_x >> 3)) * 2]
            if index := vram[(tile * 64 + (map_y & 7) * 8 + (map_x & 7)) * 2 + 1]:
                rows[y][x] = palette[index]


def _draw_layers(cpu, rows: Rows, palette) -> None:
    """The two layers of a town. Good enough to see if two screens are the same."""
    vram = cpu.vram
    for layer in (1, 0):
        place = cpu.io[0x2107 + layer]
        base, tiles = (place & 0xFC) << 9, (cpu.io[0x210B] >> 4 * layer & 15) << 13
        right, down = cpu.turned[0x210D + layer * 2], cpu.turned[0x210E + layer * 2]
        for y in range(HEIGHT):
            for x in range(WIDTH):
                map_x = x + right & (511 if place & 1 else 255)
                map_y = y + down & (511 if place & 2 else 255)
                at = base + ((map_y >> 3 & 31) * 32 + (map_x >> 3 & 31)) * 2
                at += 0x800 if map_x & 256 else 0
                at += (0x1000 if place & 1 else 0x800) if map_y & 256 else 0
                word = vram[at & 0xFFFF] | vram[at + 1 & 0xFFFF] << 8
                line = 7 - (map_y & 7) if word & 0x8000 else map_y & 7
                bit = map_x & 7 if word & 0x4000 else 7 - (map_x & 7)
                if index := _pixel(vram, tiles + (word & 1023) * 32 + line * 2, bit):
                    rows[y][x] = palette[(word >> 10 & 7) * 16 + index]


def _draw_sprites(cpu, rows: Rows, palette) -> None:
    choice, sprites = cpu.io[0x2101], cpu.sprites
    tiles, gap = (choice & 7) << 14, ((choice >> 3 & 3) + 1) << 13
    for i in reversed(range(128)):
        more = sprites[512 + i // 4] >> (i % 4 * 2) & 3
        left, top, tile, look = sprites[i * 4 : i * 4 + 4]
        left, size = left - 256 * (more & 1), _SIZES[choice >> 5][more >> 1]
        for row in range(size):
            y = top + 1 + row & 255
            for column in range(size) if y < HEIGHT else ():
                if not 0 <= left + column < WIDTH:
                    continue
                across = size - 1 - column if look & 0x40 else column
                down = size - 1 - row if look & 0x80 else row
                piece = (tile & 0xF0) + (down >> 3 << 4) & 0xF0 | tile + (across >> 3) & 15
                at = tiles + piece * 32 + (gap if look & 1 else 0) + (down & 7) * 2
                if index := _pixel(cpu.vram, at, 7 - (across & 7)):
                    rows[y][left + column] = palette[128 + (look >> 1 & 7) * 16 + index]


def drawn(cpu) -> Rows:
    """Lines of pixels at full brightness. The first line is the one that TVs do not show."""
    palette = _colours(cpu)
    rows: Rows = [[palette[0]] * WIDTH for _ in range(HEIGHT)]
    (_draw_turned if cpu.io[0x2105] & 7 == 7 else _draw_layers)(cpu, rows, palette)
    _draw_sprites(cpu, rows, palette)
    return rows
