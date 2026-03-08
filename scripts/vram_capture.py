#!/usr/bin/env python3
"""
VRAM Capture — Run game to gameplay, save state, extract VRAM tiles.

Strategy:
1. Boot game through menus into isometric gameplay
2. Create mednafen save state (F5)
3. Parse save state to extract VRAM (64KB) and CRAM (128 bytes)
4. Render all tiles with correct game palettes
"""

import subprocess
import time
import os
import struct
import gzip
from PIL import Image
import numpy as np

ROM_PATH = "/root/shadowrun-vr/rom/Shadowrun (USA).md"
DISPLAY = ":99"
OUTPUT_DIR = "/root/shadowrun-vr/assets/vram_dump"
MCS_DIR = os.path.expanduser("~/.mednafen/mcs")

os.makedirs(OUTPUT_DIR, exist_ok=True)


def xdo(key, hold_ms=100):
    env = {**os.environ, "DISPLAY": DISPLAY}
    subprocess.run(f"xdotool key --delay {hold_ms} {key}", shell=True, env=env, capture_output=True)
    time.sleep(0.15)


def xdo_hold(key, duration_s=1.0):
    env = {**os.environ, "DISPLAY": DISPLAY}
    subprocess.run(f"xdotool keydown {key}", shell=True, env=env, capture_output=True)
    time.sleep(duration_s)
    subprocess.run(f"xdotool keyup {key}", shell=True, env=env, capture_output=True)
    time.sleep(0.2)


def capture(name):
    env = {**os.environ, "DISPLAY": DISPLAY}
    path = os.path.join(OUTPUT_DIR, f"{name}.png")
    subprocess.run(f"import -window root {path}", shell=True, env=env, capture_output=True, timeout=10)
    if os.path.exists(path):
        sz = os.path.getsize(path)
        print(f"  [{name}] {sz} bytes")
        return sz > 500
    return False


def navigate_to_gameplay():
    """Navigate from boot through ALL menus into actual isometric gameplay."""
    print("Phase 1: Boot through intro...")
    time.sleep(4)  # SEGA logo

    # Mash Start to skip intros
    for _ in range(8):
        xdo("Return")
        time.sleep(1.5)

    capture("01_after_intro_mash")

    print("Phase 2: Character selection...")
    # Should be at "Choose Archetype" - Samurai is default, press A to select
    xdo("KP_1")  # A button to select Samurai
    time.sleep(2)
    capture("02_after_archetype")

    # Might need another A press to confirm
    xdo("KP_1")
    time.sleep(2)

    print("Phase 3: Advancing intro story...")
    # Advance through intro text/cutscene
    for i in range(15):
        xdo("KP_1")  # A to advance text
        time.sleep(1.0)

    capture("03_after_story")

    # Try B button too (some menus use B)
    for i in range(5):
        xdo("KP_2")  # B button
        time.sleep(0.8)

    capture("04_after_b_presses")

    # The game shows the map, then stats screen
    # Need to press B or Start to exit stats and enter gameplay
    print("Phase 4: Exiting stats/map screens...")
    xdo("KP_2")  # B to exit
    time.sleep(2)
    xdo("Return")  # Start
    time.sleep(2)
    xdo("KP_2")  # B again
    time.sleep(2)

    capture("05_trying_to_enter_game")

    # Keep trying different buttons
    for btn in ["KP_1", "KP_2", "KP_3", "Return", "KP_1", "KP_2"]:
        xdo(btn)
        time.sleep(1.5)

    capture("06_more_button_mashing")

    # Try pressing Start repeatedly (might need it to dismiss overlays)
    for _ in range(5):
        xdo("Return")
        time.sleep(1)

    capture("07_after_starts")

    # Try C button (often opens/closes menus in Genesis games)
    xdo("KP_3")
    time.sleep(2)
    capture("08_after_c")

    # If we're in gameplay now, try moving
    print("Phase 5: Attempting movement...")
    xdo_hold("d", 2.0)  # Right
    capture("09_after_move_right")
    xdo_hold("w", 2.0)  # Up
    capture("10_after_move_up")
    xdo_hold("a", 2.0)  # Left
    capture("11_after_move_left")
    xdo_hold("s", 2.0)  # Down
    capture("12_after_move_down")

    # More exploration
    xdo_hold("d", 3.0)
    xdo_hold("s", 3.0)
    capture("13_explored")


def create_save_states():
    """Create save states at current position for VRAM extraction."""
    print("\nCreating save states...")
    env = {**os.environ, "DISPLAY": DISPLAY}

    # Mednafen: F5 = save state to current slot
    # 0-9 keys select save state slot
    # Let's save to slot 0 (default)
    subprocess.run("xdotool key F5", shell=True, env=env, capture_output=True)
    time.sleep(2)
    print("  Save state 0 created")

    # Move around and save more states for variety
    xdo_hold("d", 5.0)
    xdo_hold("w", 3.0)
    # Switch to slot 1 and save
    subprocess.run("xdotool key 1", shell=True, env=env, capture_output=True)
    time.sleep(0.3)
    subprocess.run("xdotool key F5", shell=True, env=env, capture_output=True)
    time.sleep(2)
    print("  Save state 1 created")

    # Move more
    xdo_hold("a", 5.0)
    xdo_hold("s", 5.0)
    subprocess.run("xdotool key 2", shell=True, env=env, capture_output=True)
    time.sleep(0.3)
    subprocess.run("xdotool key F5", shell=True, env=env, capture_output=True)
    time.sleep(2)
    print("  Save state 2 created")


def find_save_states():
    """Find mednafen save state files."""
    states = []
    for d in [MCS_DIR, os.path.expanduser("~/.mednafen/")]:
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith(('.mc0', '.mc1', '.mc2', '.mcx', '.mcs', '.nc0', '.nc1', '.nc2')):
                    path = os.path.join(d, f)
                    states.append(path)
                # Mednafen also uses .mcN format
                if 'Shadowrun' in f and any(f.endswith(f'.mc{i}') for i in range(10)):
                    path = os.path.join(d, f)
                    if path not in states:
                        states.append(path)
    # Also check for .ncX save states (newer mednafen format)
    for d in [MCS_DIR]:
        if os.path.isdir(d):
            for f in os.listdir(d):
                states.append(os.path.join(d, f))

    return list(set(states))


def parse_mednafen_savestate(path):
    """
    Parse a mednafen save state file.

    Mednafen save states have a header followed by sections.
    Each section has a name and data.
    The VDP section contains VRAM and CRAM.
    """
    # Try gzip first
    try:
        with gzip.open(path, 'rb') as f:
            data = f.read()
        print(f"  Loaded gzipped save state: {len(data)} bytes")
    except (gzip.BadGzipFile, OSError):
        with open(path, 'rb') as f:
            data = f.read()
        print(f"  Loaded raw save state: {len(data)} bytes")

    # Mednafen save state format:
    # - Header: "MDFNSVST" magic + version + other metadata
    # - Sections: each with name + size + data

    # Look for VRAM data patterns
    # Genesis VRAM is 64KB (0x10000 bytes)
    # CRAM is 128 bytes (64 colors x 2 bytes)

    vram = None
    cram = None

    # Method 1: Search for section markers
    # Mednafen uses section names like "VDP", "VRAM", etc.
    for marker in [b'VRAM', b'VDP\x00', b'vram', b'vdp\x00']:
        idx = data.find(marker)
        if idx >= 0:
            print(f"  Found marker '{marker}' at offset 0x{idx:X}")
            # VRAM data might follow after a size field
            for offset in range(idx, min(idx + 256, len(data) - 0x10000)):
                candidate = data[offset:offset + 0x10000]
                # Check if this looks like VRAM (has tile-like patterns)
                nonzero = sum(1 for b in candidate[:1024] if b != 0)
                if nonzero > 100:  # Has content
                    vram = candidate
                    print(f"  Potential VRAM at offset 0x{offset:X}")
                    break

    # Method 2: Search for CRAM (128 bytes of Genesis palette data)
    for marker in [b'CRAM', b'cram']:
        idx = data.find(marker)
        if idx >= 0:
            print(f"  Found marker '{marker}' at offset 0x{idx:X}")
            for offset in range(idx, min(idx + 64, len(data) - 128)):
                candidate = data[offset:offset + 128]
                # Check if it looks like valid Genesis colors
                valid = True
                for i in range(0, 128, 2):
                    word = struct.unpack('>H', candidate[i:i+2])[0]
                    if word & 0xF111:
                        valid = False
                        break
                if valid:
                    cram = candidate
                    print(f"  Found CRAM at offset 0x{offset:X}")
                    break

    # Method 3: Brute-force VRAM search
    if vram is None:
        print("  Brute-force scanning for VRAM...")
        best_offset = 0
        best_score = 0
        # Look for 64KB regions with tile-like content
        for offset in range(0, len(data) - 0x10000, 0x100):
            block = data[offset:offset + 0x10000]
            # Score: count non-zero tiles with reasonable entropy
            score = 0
            for t in range(0, 0x10000, 32):
                tile = block[t:t+32]
                unique = len(set(tile))
                nonzero = sum(1 for b in tile if b != 0)
                if 3 <= unique <= 12 and nonzero > 8:
                    score += 1
            if score > best_score:
                best_score = score
                best_offset = offset

        if best_score > 50:
            vram = data[best_offset:best_offset + 0x10000]
            print(f"  Best VRAM candidate at 0x{best_offset:X} (score: {best_score})")

    # Method 4: Brute-force CRAM search
    if cram is None:
        print("  Scanning for CRAM (palette data)...")
        for offset in range(0, len(data) - 128):
            candidate = data[offset:offset + 128]
            valid_colors = 0
            for i in range(0, 128, 2):
                word = struct.unpack('>H', candidate[i:i+2])[0]
                if not (word & 0xF111):  # Valid Genesis color
                    valid_colors += 1
            if valid_colors == 64:
                # Make sure it's not all zeros
                if any(b != 0 for b in candidate[2:]):
                    cram = candidate
                    print(f"  Found CRAM at offset 0x{offset:X}")
                    break

    return vram, cram


def genesis_color_to_rgb(word):
    """Convert Genesis 9-bit color (0000BBB0GGG0RRR0) to RGB tuple."""
    b = ((word >> 9) & 0x07) * 36
    g = ((word >> 5) & 0x07) * 36
    r = ((word >> 1) & 0x07) * 36
    return (r, g, b)


def decode_cram_palettes(cram_data):
    """Decode CRAM into 4 palette lines of 16 colors each."""
    palettes = []
    for line in range(4):
        colors = []
        for c in range(16):
            offset = (line * 16 + c) * 2
            word = struct.unpack('>H', cram_data[offset:offset + 2])[0]
            colors.append(genesis_color_to_rgb(word))
        palettes.append(colors)
    return palettes


def render_vram_sheet(vram_data, palettes, output_path, scale=2):
    """Render all VRAM tiles as a sheet using actual game palettes."""
    num_tiles = len(vram_data) // 32
    cols = 32
    rows = (num_tiles + cols - 1) // cols

    # Render with each palette line
    for pal_idx, palette in enumerate(palettes):
        sheet = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (0, 0, 0))

        interesting_count = 0
        for i in range(num_tiles):
            tile_bytes = vram_data[i * 32:(i + 1) * 32]
            pixels = np.zeros((8, 8), dtype=np.uint8)
            for row in range(8):
                for col in range(4):
                    byte = tile_bytes[row * 4 + col]
                    pixels[row, col * 2] = (byte >> 4) & 0x0F
                    pixels[row, col * 2 + 1] = byte & 0x0F

            # Render with palette
            tile_img = Image.new('RGB', (8, 8))
            for y in range(8):
                for x in range(8):
                    idx = pixels[y, x]
                    tile_img.putpixel((x, y), palette[min(idx, 15)])

            if scale > 1:
                tile_img = tile_img.resize((8 * scale, 8 * scale), Image.NEAREST)

            r, c = i // cols, i % cols
            sheet.paste(tile_img, (c * 8 * scale, r * 8 * scale))

            if any(b != 0 for b in tile_bytes):
                interesting_count += 1

        pal_path = output_path.replace('.png', f'_pal{pal_idx}.png')
        sheet.save(pal_path)
        print(f"  Palette {pal_idx}: {pal_path} ({interesting_count} non-empty tiles)")

    # Also render a "best palette per tile" version
    # Each tile uses the palette that gives the most visible contrast
    sheet = Image.new('RGB', (cols * 8 * scale, rows * 8 * scale), (0, 0, 0))
    for i in range(num_tiles):
        tile_bytes = vram_data[i * 32:(i + 1) * 32]
        if all(b == 0 for b in tile_bytes):
            continue

        pixels = np.zeros((8, 8), dtype=np.uint8)
        for row in range(8):
            for col in range(4):
                byte = tile_bytes[row * 4 + col]
                pixels[row, col * 2] = (byte >> 4) & 0x0F
                pixels[row, col * 2 + 1] = byte & 0x0F

        # Pick palette with best contrast for this tile
        best_pal = 0
        best_variance = 0
        for p_idx, palette in enumerate(palettes):
            tile_colors = [palette[min(pixels[y, x], 15)] for y in range(8) for x in range(8)]
            luminance = [0.299 * r + 0.587 * g + 0.114 * b for r, g, b in tile_colors]
            if len(set(luminance)) > 1:
                variance = np.var(luminance)
                if variance > best_variance:
                    best_variance = variance
                    best_pal = p_idx

        tile_img = Image.new('RGB', (8, 8))
        for y in range(8):
            for x in range(8):
                idx = pixels[y, x]
                tile_img.putpixel((x, y), palettes[best_pal][min(idx, 15)])
        if scale > 1:
            tile_img = tile_img.resize((8 * scale, 8 * scale), Image.NEAREST)

        r, c = i // cols, i % cols
        sheet.paste(tile_img, (c * 8 * scale, r * 8 * scale))

    best_path = output_path.replace('.png', '_best.png')
    sheet.save(best_path)
    print(f"  Best-palette sheet: {best_path}")


def main():
    print("=" * 60)
    print("SHADOWRUN GENESIS — VRAM CAPTURE")
    print("=" * 60)

    # Kill existing processes
    subprocess.run("pkill -9 mednafen; pkill -9 Xvfb", shell=True, capture_output=True)
    time.sleep(1)

    # Start Xvfb
    xvfb = subprocess.Popen(
        ["Xvfb", DISPLAY, "-screen", "0", "800x600x24"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(1)

    # Start mednafen
    env = {**os.environ, "DISPLAY": DISPLAY, "SDL_AUDIODRIVER": "dummy"}
    med = subprocess.Popen(
        ["mednafen", "-video.driver", "softfb", "-sound.driver", "sdl",
         "-md.videoip", "0", "-video.fs", "0", ROM_PATH],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(3)
    print(f"Emulator PID: {med.pid}")

    try:
        navigate_to_gameplay()
        create_save_states()

        # Check for save states
        time.sleep(2)
        states = []
        if os.path.isdir(MCS_DIR):
            for f in sorted(os.listdir(MCS_DIR)):
                states.append(os.path.join(MCS_DIR, f))
        print(f"\nFound {len(states)} save states: {states}")

        # Extract VRAM from each save state
        for ss_path in states:
            print(f"\nProcessing: {ss_path}")
            vram, cram = parse_mednafen_savestate(ss_path)

            if vram:
                base = os.path.basename(ss_path).replace('.', '_')
                if cram:
                    palettes = decode_cram_palettes(cram)
                    print(f"  Palettes decoded:")
                    for i, pal in enumerate(palettes):
                        print(f"    Line {i}: {pal[:4]}...")
                else:
                    # Fallback palette
                    palettes = [
                        [(i * 17, i * 17, i * 17) for i in range(16)],
                        [(0, i * 17, 0) for i in range(16)],  # Green
                        [(0, 0, i * 17) for i in range(16)],  # Blue
                        [(i * 17, 0, 0) for i in range(16)],  # Red
                    ]
                    print("  Using fallback palettes (no CRAM found)")

                render_vram_sheet(
                    vram, palettes,
                    os.path.join(OUTPUT_DIR, f"vram_{base}.png"),
                    scale=2
                )
            else:
                print("  No VRAM found in save state")

    finally:
        med.terminate()
        time.sleep(1)
        xvfb.terminate()

    # Summary
    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)
    for f in sorted(os.listdir(OUTPUT_DIR)):
        path = os.path.join(OUTPUT_DIR, f)
        print(f"  {f}: {os.path.getsize(path):,} bytes")


if __name__ == '__main__':
    main()
