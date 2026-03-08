#!/usr/bin/env python3
"""
Genesis VRAM Extractor — Extract decoded tiles from emulator save states.

The Genesis VDP has 64KB of VRAM containing decompressed tiles.
Mednafen save states contain the full VRAM, so we can:
1. Run the game to various points
2. Save state
3. Extract VRAM → get all decoded tiles currently loaded

Also includes a direct ROM tile scanner that uses entropy analysis
to find uncompressed tile regions.
"""

import struct
import os
import gzip
import io
from PIL import Image
import numpy as np

OUTPUT_DIR = "/root/shadowrun-vr/assets/vram_tiles"
ROM_PATH = "/root/shadowrun-vr/rom/Shadowrun (USA).md"

# Genesis VDP constants
VRAM_SIZE = 0x10000  # 64KB
TILE_SIZE_BYTES = 32  # 8x8 4bpp = 32 bytes per tile
TILES_IN_VRAM = VRAM_SIZE // TILE_SIZE_BYTES  # 2048 tiles max

# Default Genesis grayscale palette (for tiles without palette data)
GRAYSCALE_16 = [(i * 17, i * 17, i * 17) for i in range(16)]

# Cyberpunk-ish palette for better visualization
CYBER_PALETTE = [
    (0, 0, 0),       # 0: Black
    (0, 36, 36),     # 1: Dark teal
    (0, 72, 72),     # 2: Teal
    (0, 108, 108),   # 3: Bright teal
    (0, 144, 0),     # 4: Green
    (0, 180, 0),     # 5: Bright green
    (36, 36, 108),   # 6: Dark blue
    (72, 72, 144),   # 7: Blue
    (108, 108, 180), # 8: Light blue
    (144, 0, 0),     # 9: Dark red
    (180, 72, 0),    # A: Orange
    (216, 144, 0),   # B: Gold
    (180, 180, 180), # C: Light gray
    (216, 216, 0),   # D: Yellow
    (252, 252, 252), # E: White
    (252, 108, 180), # F: Pink
]


def decode_tile(tile_bytes):
    """Decode a Genesis 4bpp tile (32 bytes → 8x8 pixels)."""
    pixels = np.zeros((8, 8), dtype=np.uint8)
    for row in range(8):
        for col in range(4):
            byte = tile_bytes[row * 4 + col]
            pixels[row, col * 2] = (byte >> 4) & 0x0F
            pixels[row, col * 2 + 1] = byte & 0x0F
    return pixels


def render_tile(pixels, palette, scale=1):
    """Render an 8x8 tile to PIL Image."""
    img = Image.new('RGB', (8, 8))
    for y in range(8):
        for x in range(8):
            idx = pixels[y, x]
            img.putpixel((x, y), palette[min(idx, len(palette) - 1)])
    if scale > 1:
        img = img.resize((8 * scale, 8 * scale), Image.NEAREST)
    return img


def tile_entropy(tile_bytes):
    """Calculate Shannon entropy of a tile. Low entropy = likely real tile."""
    from collections import Counter
    counts = Counter(tile_bytes)
    total = len(tile_bytes)
    entropy = 0
    for count in counts.values():
        p = count / total
        if p > 0:
            entropy -= p * (p and __import__('math').log2(p))
    return entropy


def tile_is_interesting(tile_bytes):
    """Check if a tile contains meaningful data (not blank, not noise)."""
    # All zeros = blank
    if all(b == 0 for b in tile_bytes):
        return False
    # All same byte = solid fill (boring)
    if len(set(tile_bytes)) == 1:
        return False
    # Very high entropy = likely compressed/noise
    ent = tile_entropy(tile_bytes)
    if ent > 6.5:  # Random data ~= 8.0, real tiles ~= 2-5
        return False
    # Very low variety = probably not interesting
    unique = len(set(tile_bytes))
    if unique < 3:
        return False
    # Check for some structure - real tiles have repeating patterns
    return True


def extract_vram_from_savestate(savestate_path):
    """Extract VRAM data from a mednafen save state."""
    # Mednafen save states for MD/Genesis are typically raw or gzipped
    try:
        with gzip.open(savestate_path, 'rb') as f:
            data = f.read()
    except (gzip.BadGzipFile, OSError):
        with open(savestate_path, 'rb') as f:
            data = f.read()

    print(f"Save state size: {len(data)} bytes")

    # Search for VRAM in the save state
    # Genesis VRAM patterns: look for the "VDP" section marker or known data patterns
    # The VRAM is typically stored as a 64KB block

    # Strategy: find 64KB regions that contain valid tile data
    vram_candidates = []

    # Common markers in mednafen save states
    for marker in [b'VRAM', b'vram', b'VDP', b'\x00' * 32]:
        offset = 0
        while True:
            idx = data.find(marker, offset)
            if idx == -1:
                break
            # Check if there's a 64KB block nearby
            for start in range(max(0, idx - 256), min(len(data) - VRAM_SIZE, idx + 256)):
                block = data[start:start + VRAM_SIZE]
                # Count interesting tiles in this block
                interesting = 0
                for t in range(0, VRAM_SIZE, TILE_SIZE_BYTES):
                    tile = block[t:t + TILE_SIZE_BYTES]
                    if tile_is_interesting(tile):
                        interesting += 1
                if interesting > 100:  # At least 100 interesting tiles
                    vram_candidates.append((start, interesting))
            offset = idx + 1

    # Also try brute-force: scan every 64KB aligned block
    if not vram_candidates:
        print("No VRAM marker found, scanning all potential VRAM locations...")
        best_offset = 0
        best_count = 0
        for start in range(0, len(data) - VRAM_SIZE, 256):
            block = data[start:start + VRAM_SIZE]
            interesting = 0
            for t in range(0, min(VRAM_SIZE, len(block)), TILE_SIZE_BYTES):
                tile = block[t:t + TILE_SIZE_BYTES]
                if len(tile) == TILE_SIZE_BYTES and tile_is_interesting(tile):
                    interesting += 1
            if interesting > best_count:
                best_count = interesting
                best_offset = start
                if interesting > 200:
                    vram_candidates.append((start, interesting))

        if not vram_candidates and best_count > 50:
            vram_candidates.append((best_offset, best_count))

    if vram_candidates:
        vram_candidates.sort(key=lambda x: x[1], reverse=True)
        best = vram_candidates[0]
        print(f"Best VRAM candidate at offset 0x{best[0]:X} ({best[1]} interesting tiles)")
        return data[best[0]:best[0] + VRAM_SIZE]

    return None


def scan_rom_for_tiles(rom_path, output_dir):
    """Scan the ROM for regions of uncompressed tiles using entropy analysis."""
    os.makedirs(output_dir, exist_ok=True)

    with open(rom_path, 'rb') as f:
        rom_data = f.read()

    print(f"ROM size: {len(rom_data)} bytes ({len(rom_data) // 1024} KB)")
    print("Scanning for tile regions (entropy-filtered)...")

    # Scan in 32-byte chunks, find runs of "interesting" tiles
    regions = []
    current_start = None
    current_tiles = []

    for offset in range(0, len(rom_data) - TILE_SIZE_BYTES, TILE_SIZE_BYTES):
        tile_bytes = rom_data[offset:offset + TILE_SIZE_BYTES]
        if tile_is_interesting(tile_bytes):
            if current_start is None:
                current_start = offset
            current_tiles.append(decode_tile(tile_bytes))
        else:
            if current_tiles and len(current_tiles) >= 8:
                regions.append((current_start, current_tiles))
            current_start = None
            current_tiles = []

    if current_tiles and len(current_tiles) >= 8:
        regions.append((current_start, current_tiles))

    print(f"Found {len(regions)} tile regions ({sum(len(t) for _, t in regions)} total tiles)")

    # Render each region as a sprite sheet
    all_tiles = []
    for i, (offset, tiles) in enumerate(regions):
        if len(tiles) < 8:
            continue

        all_tiles.extend(tiles)

        # Render region sheet
        cols = min(32, len(tiles))
        rows = (len(tiles) + cols - 1) // cols
        scale = 2
        sheet = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (0, 0, 0))

        for j, tile_px in enumerate(tiles):
            r, c = j // cols, j % cols
            tile_img = render_tile(tile_px, CYBER_PALETTE, scale)
            sheet.paste(tile_img, (c * 8 * scale, r * 8 * scale))

        sheet_path = os.path.join(output_dir, f"region_{i:03d}_0x{offset:06X}_{len(tiles)}tiles.png")
        sheet.save(sheet_path)

    # Also render a master sheet of ALL interesting tiles
    if all_tiles:
        cols = 64
        rows = (len(all_tiles) + cols - 1) // cols
        scale = 2
        master = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (0, 0, 0))

        for j, tile_px in enumerate(all_tiles):
            r, c = j // cols, j % cols
            tile_img = render_tile(tile_px, CYBER_PALETTE, scale)
            master.paste(tile_img, (c * 8 * scale, r * 8 * scale))

        master_path = os.path.join(output_dir, "MASTER_all_tiles.png")
        master.save(master_path)
        print(f"Master tile sheet: {master_path} ({len(all_tiles)} tiles, {master.size[0]}x{master.size[1]})")

    return regions


def extract_with_palettes(rom_path, output_dir):
    """
    Extract tiles using actual palettes found in the ROM.
    Genesis palette: 4 lines x 16 colors x 2 bytes = 128 bytes
    Color format: 0000BBB0GGG0RRR0
    """
    os.makedirs(output_dir, exist_ok=True)

    with open(rom_path, 'rb') as f:
        rom_data = f.read()

    # Find palettes
    palettes = []
    for offset in range(0, len(rom_data) - 32, 2):
        # Check for a 16-color palette (32 bytes)
        valid = True
        colors = []
        for i in range(0, 32, 2):
            word = struct.unpack('>H', rom_data[offset + i:offset + i + 2])[0]
            if word & 0xF111:  # Invalid bits for Genesis color
                valid = False
                break
            b = ((word >> 9) & 0x07) * 36
            g = ((word >> 5) & 0x07) * 36
            r = ((word >> 1) & 0x07) * 36
            colors.append((r, g, b))

        if valid and len(colors) == 16:
            # Check it's not all zeros
            if any(c != (0, 0, 0) for c in colors[1:]):
                palettes.append({'offset': offset, 'colors': colors})

        # Skip ahead if we found one (avoid overlapping matches)
        if valid and len(colors) == 16:
            offset += 30  # Will increment by 2 more

    print(f"Found {len(palettes)} palette candidates")

    # Use the first few palettes to render tiles
    if palettes:
        # Pick up to 4 diverse palettes
        selected = palettes[:min(4, len(palettes))]

        for pal_idx, pal in enumerate(selected):
            pal_dir = os.path.join(output_dir, f"palette_{pal_idx}")
            os.makedirs(pal_dir, exist_ok=True)

            # Render all interesting tile regions with this palette
            regions = []
            current_start = None
            current_tiles = []

            for offset in range(0, len(rom_data) - TILE_SIZE_BYTES, TILE_SIZE_BYTES):
                tile_bytes = rom_data[offset:offset + TILE_SIZE_BYTES]
                if tile_is_interesting(tile_bytes):
                    if current_start is None:
                        current_start = offset
                    current_tiles.append(decode_tile(tile_bytes))
                else:
                    if current_tiles and len(current_tiles) >= 16:
                        regions.append((current_start, current_tiles))
                    current_start = None
                    current_tiles = []

            # Render top 10 largest regions
            regions.sort(key=lambda x: len(x[1]), reverse=True)
            for i, (offset, tiles) in enumerate(regions[:10]):
                cols = min(32, len(tiles))
                rows = (len(tiles) + cols - 1) // cols
                scale = 3
                sheet = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (0, 0, 0))

                for j, tile_px in enumerate(tiles):
                    r, c = j // cols, j % cols
                    tile_img = render_tile(tile_px, pal['colors'], scale)
                    sheet.paste(tile_img, (c * 8 * scale, r * 8 * scale))

                sheet_path = os.path.join(pal_dir, f"region_{i:02d}_0x{offset:06X}_{len(tiles)}t.png")
                sheet.save(sheet_path)
                print(f"  Palette {pal_idx} @ 0x{pal['offset']:06X}: region {i} at 0x{offset:06X} ({len(tiles)} tiles)")


def dump_vram_tiles(vram_data, output_dir, palette=None):
    """Decode all tiles from VRAM data and render them."""
    os.makedirs(output_dir, exist_ok=True)
    if palette is None:
        palette = CYBER_PALETTE

    tiles = []
    interesting_tiles = []

    for i in range(TILES_IN_VRAM):
        offset = i * TILE_SIZE_BYTES
        tile_bytes = vram_data[offset:offset + TILE_SIZE_BYTES]
        pixels = decode_tile(tile_bytes)
        tiles.append(pixels)
        if tile_is_interesting(tile_bytes):
            interesting_tiles.append((i, pixels))

    print(f"Total VRAM tiles: {len(tiles)}")
    print(f"Interesting tiles: {len(interesting_tiles)}")

    # Render full VRAM as tile sheet
    cols = 32
    rows = (len(tiles) + cols - 1) // cols
    scale = 2
    full_sheet = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (32, 0, 32))

    for i, pixels in enumerate(tiles):
        r, c = i // cols, i % cols
        tile_img = render_tile(pixels, palette, scale)
        full_sheet.paste(tile_img, (c * 8 * scale, r * 8 * scale))

    full_path = os.path.join(output_dir, "vram_full.png")
    full_sheet.save(full_path)
    print(f"Full VRAM sheet: {full_path}")

    # Render only interesting tiles
    if interesting_tiles:
        cols = 32
        rows = (len(interesting_tiles) + cols - 1) // cols
        int_sheet = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (0, 0, 0))

        for j, (tile_idx, pixels) in enumerate(interesting_tiles):
            r, c = j // cols, j % cols
            tile_img = render_tile(pixels, palette, scale)
            int_sheet.paste(tile_img, (c * 8 * scale, r * 8 * scale))

        int_path = os.path.join(output_dir, "vram_interesting.png")
        int_sheet.save(int_path)
        print(f"Interesting tiles sheet: {int_path}")

    return tiles


def main():
    import sys

    if '--rom' in sys.argv or len(sys.argv) == 1:
        print("=" * 60)
        print("ROM TILE SCAN (entropy-filtered)")
        print("=" * 60)
        scan_rom_for_tiles(ROM_PATH, os.path.join(OUTPUT_DIR, "rom_scan"))

    if '--palettes' in sys.argv or len(sys.argv) == 1:
        print("\n" + "=" * 60)
        print("ROM TILES WITH REAL PALETTES")
        print("=" * 60)
        extract_with_palettes(ROM_PATH, os.path.join(OUTPUT_DIR, "with_palettes"))

    if '--savestate' in sys.argv:
        idx = sys.argv.index('--savestate')
        if idx + 1 < len(sys.argv):
            ss_path = sys.argv[idx + 1]
        else:
            # Find most recent save state
            mcs_dir = os.path.expanduser('~/.mednafen/mcs/')
            files = sorted(os.listdir(mcs_dir), key=lambda f: os.path.getmtime(os.path.join(mcs_dir, f)), reverse=True)
            ss_path = os.path.join(mcs_dir, files[0]) if files else None

        if ss_path and os.path.exists(ss_path):
            print(f"\n{'=' * 60}")
            print(f"VRAM EXTRACTION FROM SAVE STATE")
            print(f"{'=' * 60}")
            vram = extract_vram_from_savestate(ss_path)
            if vram:
                dump_vram_tiles(vram, os.path.join(OUTPUT_DIR, "from_savestate"))
            else:
                print("Could not find VRAM in save state")
        else:
            print(f"Save state not found: {ss_path}")


if __name__ == '__main__':
    main()
