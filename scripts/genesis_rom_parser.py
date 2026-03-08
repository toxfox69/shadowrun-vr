#!/usr/bin/env python3
"""
Sega Genesis ROM Parser & Asset Extractor
Parses a .bin/.gen/.smd ROM and extracts header info, tiles, palettes, and sprites.

Genesis VDP (Video Display Processor) specs:
- Tiles: 8x8 pixels, 4bpp (16 colors per tile from a palette line)
- 4 palette lines of 16 colors each (64 colors on screen)
- Colors: 9-bit (3 bits per RGB channel) = 512 possible colors
- VRAM: 64KB, holds tile patterns + tilemaps + sprite table
- Sprites: up to 80 on screen, 320x224 resolution
"""

import struct
import sys
import os
import json
from pathlib import Path
from PIL import Image
import numpy as np


class GenesisROM:
    """Parse a Sega Genesis / Mega Drive ROM file."""

    def __init__(self, rom_path: str):
        with open(rom_path, 'rb') as f:
            self.data = f.read()

        self.path = rom_path
        self.header = self._parse_header()

    def _parse_header(self) -> dict:
        """Parse the Genesis ROM header (offset 0x100-0x1FF)."""
        if len(self.data) < 0x200:
            raise ValueError("File too small to be a Genesis ROM")

        # Check for SMD interleaved format
        self.is_smd = False
        if self.data[0x280:0x288] == b'SEGA MDE' or len(self.data) % 16384 == 512:
            self.is_smd = True
            self.data = self._deinterleave_smd(self.data)

        header = {}
        header['console'] = self.data[0x100:0x110].decode('ascii', errors='replace').strip()
        header['copyright'] = self.data[0x110:0x120].decode('ascii', errors='replace').strip()
        header['title_domestic'] = self.data[0x120:0x150].decode('ascii', errors='replace').strip()
        header['title_overseas'] = self.data[0x150:0x180].decode('ascii', errors='replace').strip()
        header['serial'] = self.data[0x180:0x18E].decode('ascii', errors='replace').strip()
        header['checksum'] = struct.unpack('>H', self.data[0x18E:0x190])[0]
        header['rom_start'] = struct.unpack('>I', self.data[0x1A0:0x1A4])[0]
        header['rom_end'] = struct.unpack('>I', self.data[0x1A4:0x1A8])[0]
        header['ram_start'] = struct.unpack('>I', self.data[0x1A8:0x1AC])[0]
        header['ram_end'] = struct.unpack('>I', self.data[0x1AC:0x1B0])[0]
        header['region'] = self.data[0x1F0:0x1F3].decode('ascii', errors='replace').strip()
        header['rom_size'] = len(self.data)
        header['rom_size_kb'] = len(self.data) // 1024

        return header

    def _deinterleave_smd(self, data: bytes) -> bytes:
        """Convert SMD interleaved format to binary."""
        header_size = 512
        block_size = 16384
        raw = data[header_size:]
        output = bytearray()

        for i in range(0, len(raw), block_size):
            block = raw[i:i + block_size]
            if len(block) < block_size:
                output.extend(block)
                continue
            odd = block[:block_size // 2]
            even = block[block_size // 2:]
            for j in range(block_size // 2):
                output.append(even[j])
                output.append(odd[j])

        return bytes(output)

    def extract_tiles(self, offset: int = 0, count: int = 0, output_dir: str = 'tiles') -> list:
        """
        Extract 8x8 4bpp tiles from ROM data.

        Each tile is 32 bytes (8 rows x 4 bytes per row).
        Each byte contains 2 pixels (4 bits each).

        Returns list of tile data (numpy arrays).
        """
        os.makedirs(output_dir, exist_ok=True)
        TILE_SIZE = 32  # bytes per 8x8 4bpp tile

        if count == 0:
            # Extract all possible tiles from the ROM
            count = (len(self.data) - offset) // TILE_SIZE

        tiles = []
        for i in range(count):
            tile_offset = offset + (i * TILE_SIZE)
            if tile_offset + TILE_SIZE > len(self.data):
                break

            tile_data = self.data[tile_offset:tile_offset + TILE_SIZE]
            pixels = np.zeros((8, 8), dtype=np.uint8)

            for row in range(8):
                row_offset = row * 4
                for col in range(4):
                    byte = tile_data[row_offset + col]
                    pixels[row, col * 2] = (byte >> 4) & 0x0F
                    pixels[row, col * 2 + 1] = byte & 0x0F

            tiles.append(pixels)

        return tiles

    def extract_palettes(self) -> list:
        """
        Search ROM for palette data.

        Genesis palette format: 4 lines x 16 colors x 2 bytes = 128 bytes
        Color format: 0x0BGR (9-bit, 3 bits per channel)

        Returns list of found palette sets.
        """
        palettes = []

        # Heuristic: look for blocks of 128 bytes that look like valid palette data
        for offset in range(0, len(self.data) - 128, 2):
            candidate = self.data[offset:offset + 128]
            valid = True
            colors = []

            for i in range(0, 128, 2):
                color_word = struct.unpack('>H', candidate[i:i + 2])[0]
                # Genesis colors: only bits 1-3 of each nibble should be set
                # Format: 0000BBB0GGG0RRR0
                if color_word & 0xF111:
                    valid = False
                    break

                b = ((color_word >> 9) & 0x07) * 36  # 0-7 -> 0-252
                g = ((color_word >> 5) & 0x07) * 36
                r = ((color_word >> 1) & 0x07) * 36
                colors.append((r, g, b))

            if valid and len(colors) == 64:
                palettes.append({
                    'offset': hex(offset),
                    'colors': colors
                })

        return palettes

    def genesis_color_to_rgb(self, color_word: int) -> tuple:
        """Convert a Genesis 9-bit color to RGB."""
        b = ((color_word >> 9) & 0x07) * 36
        g = ((color_word >> 5) & 0x07) * 36
        r = ((color_word >> 1) & 0x07) * 36
        return (r, g, b)

    def render_tile(self, tile_pixels: np.ndarray, palette: list, scale: int = 4) -> Image.Image:
        """Render a tile to a PIL Image using a palette."""
        img = Image.new('RGB', (8, 8))
        for y in range(8):
            for x in range(8):
                color_idx = tile_pixels[y, x]
                if color_idx < len(palette):
                    img.putpixel((x, y), palette[color_idx])
                else:
                    img.putpixel((x, y), (0, 0, 0))

        if scale > 1:
            img = img.resize((8 * scale, 8 * scale), Image.NEAREST)
        return img

    def render_tile_sheet(self, tiles: list, palette: list, cols: int = 32,
                          scale: int = 2, output_path: str = None) -> Image.Image:
        """Render multiple tiles as a sprite sheet."""
        if not tiles:
            return None

        rows = (len(tiles) + cols - 1) // cols
        sheet_w = cols * 8 * scale
        sheet_h = rows * 8 * scale
        sheet = Image.new('RGB', (sheet_w, sheet_h), (0, 0, 0))

        for i, tile in enumerate(tiles):
            row = i // cols
            col = i % cols
            tile_img = self.render_tile(tile, palette, scale)
            sheet.paste(tile_img, (col * 8 * scale, row * 8 * scale))

        if output_path:
            sheet.save(output_path)
            print(f"Tile sheet saved: {output_path} ({len(tiles)} tiles, {sheet_w}x{sheet_h})")

        return sheet

    def scan_for_tiles(self, min_nonzero_ratio: float = 0.1) -> list:
        """
        Scan the entire ROM for regions that contain valid tile data.
        Returns list of (offset, count) tuples for tile-dense regions.
        """
        TILE_SIZE = 32
        regions = []
        current_start = None
        current_count = 0

        for offset in range(0, len(self.data) - TILE_SIZE, TILE_SIZE):
            tile_data = self.data[offset:offset + TILE_SIZE]
            # Check if tile has enough non-zero pixels to be meaningful
            nonzero = sum(1 for b in tile_data if b != 0)
            ratio = nonzero / TILE_SIZE

            if ratio >= min_nonzero_ratio:
                if current_start is None:
                    current_start = offset
                    current_count = 1
                else:
                    current_count += 1
            else:
                if current_count >= 8:  # At least 8 consecutive tiles
                    regions.append((current_start, current_count))
                current_start = None
                current_count = 0

        if current_count >= 8:
            regions.append((current_start, current_count))

        return regions

    def dump_info(self) -> str:
        """Print ROM information."""
        lines = [
            "=" * 60,
            "SEGA GENESIS ROM INFO",
            "=" * 60,
        ]
        for k, v in self.header.items():
            lines.append(f"  {k:20s}: {v}")

        # Scan for tile regions
        regions = self.scan_for_tiles()
        lines.append(f"\n  Tile-dense regions found: {len(regions)}")
        for offset, count in regions[:20]:
            lines.append(f"    0x{offset:06X} - {count} tiles ({count * 32} bytes)")

        # Scan for palettes
        palettes = self.extract_palettes()
        lines.append(f"\n  Palette candidates found: {len(palettes)}")
        for p in palettes[:10]:
            lines.append(f"    Offset {p['offset']}")

        return '\n'.join(lines)


def main():
    if len(sys.argv) < 2:
        print("Usage: python genesis_rom_parser.py <rom_file> [--dump] [--extract-tiles] [--extract-palettes]")
        print("\nSupported formats: .bin, .gen, .smd, .md")
        sys.exit(1)

    rom_path = sys.argv[1]
    rom = GenesisROM(rom_path)

    if '--dump' in sys.argv or len(sys.argv) == 2:
        print(rom.dump_info())

    if '--extract-tiles' in sys.argv:
        output_dir = '/root/shadowrun-vr/assets/tiles'
        regions = rom.scan_for_tiles()
        print(f"\nExtracting tiles from {len(regions)} regions...")

        # Use first palette found, or default grayscale
        palettes = rom.extract_palettes()
        if palettes:
            palette = palettes[0]['colors'][:16]
            print(f"Using palette at {palettes[0]['offset']}")
        else:
            palette = [(i * 17, i * 17, i * 17) for i in range(16)]
            print("No palette found, using grayscale")

        for i, (offset, count) in enumerate(regions):
            tiles = rom.extract_tiles(offset=offset, count=count)
            sheet_path = os.path.join(output_dir, f'region_{i:03d}_0x{offset:06X}.png')
            rom.render_tile_sheet(tiles, palette, output_path=sheet_path)

    if '--extract-palettes' in sys.argv:
        output_dir = '/root/shadowrun-vr/assets/palettes'
        os.makedirs(output_dir, exist_ok=True)
        palettes = rom.extract_palettes()
        print(f"\nFound {len(palettes)} palette candidates")

        for i, pal in enumerate(palettes):
            # Render palette as a color swatch
            swatch = Image.new('RGB', (256, 64))
            for line in range(4):
                for c in range(16):
                    idx = line * 16 + c
                    color = pal['colors'][idx]
                    for y in range(16):
                        for x in range(16):
                            swatch.putpixel((c * 16 + x, line * 16 + y), color)

            path = os.path.join(output_dir, f'palette_{i:03d}_{pal["offset"]}.png')
            swatch.save(path)

        # Save palette data as JSON
        json_path = os.path.join(output_dir, 'palettes.json')
        with open(json_path, 'w') as f:
            json.dump(palettes, f, indent=2)
        print(f"Palette data saved to {json_path}")


if __name__ == '__main__':
    main()
