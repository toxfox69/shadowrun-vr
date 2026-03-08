#!/usr/bin/env python3
"""
Automated Shadowrun Genesis Gameplay Capture

Launches mednafen in Xvfb, navigates menus, enters gameplay,
and captures frames from the isometric game world.

Mednafen key bindings (from config):
  Start = Return, Up = w, Down = s, Left = a, Right = d
  A = KP_1, B = KP_2, C = KP_3
  F9 = screenshot (internal), F5 = save state, F7 = load state
"""

import subprocess
import time
import os
import sys
import signal

ROM_PATH = "/root/shadowrun-vr/rom/Shadowrun (USA).md"
CAPTURE_DIR = "/root/shadowrun-vr/assets/gameplay"
DISPLAY = ":99"

os.makedirs(CAPTURE_DIR, exist_ok=True)


def run(cmd, **kwargs):
    """Run a command and return result."""
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, **kwargs)


def xdo(key, hold_ms=100):
    """Send a keypress via xdotool."""
    env = {**os.environ, "DISPLAY": DISPLAY}
    # Key down + sleep + key up for proper recognition
    subprocess.run(
        f"xdotool key --delay {hold_ms} {key}",
        shell=True, env=env, capture_output=True
    )
    time.sleep(0.15)


def xdo_hold(key, duration_s=1.0):
    """Hold a key for a duration (for movement)."""
    env = {**os.environ, "DISPLAY": DISPLAY}
    subprocess.run(
        f"xdotool keydown {key}",
        shell=True, env=env, capture_output=True
    )
    time.sleep(duration_s)
    subprocess.run(
        f"xdotool keyup {key}",
        shell=True, env=env, capture_output=True
    )
    time.sleep(0.2)


def capture(name):
    """Capture the current screen."""
    env = {**os.environ, "DISPLAY": DISPLAY}
    path = os.path.join(CAPTURE_DIR, f"{name}.png")
    # Use import from ImageMagick to capture the root window
    subprocess.run(
        f"import -window root {path}",
        shell=True, env=env, capture_output=True, timeout=10
    )
    # Check file size to verify capture
    if os.path.exists(path):
        size = os.path.getsize(path)
        print(f"  Captured: {name}.png ({size} bytes)")
        return size > 500  # Non-trivial capture
    return False


def cleanup():
    """Kill existing mednafen and Xvfb processes."""
    run("pkill -f 'mednafen.*Shadowrun' 2>/dev/null")
    run("pkill -f 'Xvfb :99' 2>/dev/null")
    time.sleep(1)


def start_emulator():
    """Start Xvfb and mednafen."""
    env = {**os.environ, "DISPLAY": DISPLAY, "SDL_AUDIODRIVER": "dummy"}

    # Start Xvfb
    xvfb = subprocess.Popen(
        ["Xvfb", DISPLAY, "-screen", "0", "800x600x24"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(1)

    # Start mednafen
    mednafen = subprocess.Popen(
        ["mednafen", "-video.driver", "softfb",
         "-sound.driver", "sdl",
         "-md.videoip", "0",
         "-video.fs", "0",
         ROM_PATH],
        env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(2)
    print(f"Emulator started (PID {mednafen.pid})")
    return xvfb, mednafen


def navigate_to_gameplay():
    """Navigate from boot through menus to actual gameplay."""

    print("\n--- Phase 1: Boot sequence ---")
    time.sleep(3)  # SEGA logo
    capture("01_sega_logo")

    print("Pressing Start to skip intro...")
    xdo("Return")
    time.sleep(2)
    capture("02_after_first_start")

    xdo("Return")  # Skip any additional splash
    time.sleep(3)
    capture("03_shaman_or_title")

    # Keep pressing Start to get through all intro screens
    for i in range(5):
        xdo("Return")
        time.sleep(2)
    capture("04_should_be_menu")

    print("\n--- Phase 2: Menu navigation ---")
    # At the Start Options menu, "New Game" should be selected by default
    # Press A button (KP_1) or Start (Return) to select
    time.sleep(1)
    capture("05_menu_before_select")

    print("Selecting New Game...")
    xdo("Return")  # Select "New Game"
    time.sleep(3)
    capture("06_after_new_game")

    # The game might have a character naming screen or go straight to gameplay
    # Shadowrun Genesis starts with a text crawl / intro scene
    # Keep pressing buttons to advance through any dialogue
    for i in range(8):
        xdo("KP_1")  # A button to advance text
        time.sleep(1.5)
        if i % 3 == 0:
            capture(f"07_dialogue_{i}")

    xdo("Return")
    time.sleep(2)
    capture("08_entering_game")

    # More dialogue/text advances
    for i in range(5):
        xdo("KP_2")  # B button
        time.sleep(1)
    for i in range(5):
        xdo("KP_1")  # A button
        time.sleep(1)

    capture("09_should_be_gameplay")


def capture_gameplay():
    """Capture the isometric game world from multiple angles/locations."""

    print("\n--- Phase 3: Gameplay capture ---")
    capture("10_gameplay_start")

    # Try moving in each direction and capturing
    directions = [
        ("w", "up"),
        ("d", "right"),
        ("s", "down"),
        ("a", "left"),
    ]

    for i, (key, name) in enumerate(directions):
        print(f"Moving {name}...")
        xdo_hold(key, 2.0)  # Hold direction for 2 seconds
        time.sleep(0.5)
        capture(f"11_move_{name}")

    # Try pressing A to interact with things
    xdo("KP_1")
    time.sleep(1)
    capture("12_interact_a")

    # Move around more to explore
    print("\nExploring...")
    movements = [
        ("d", 3.0), ("w", 2.0), ("d", 2.0), ("s", 3.0),
        ("a", 2.0), ("w", 3.0), ("a", 2.0), ("s", 2.0),
    ]

    for i, (key, dur) in enumerate(movements):
        xdo_hold(key, dur)
        time.sleep(0.3)
        capture(f"13_explore_{i:02d}")

    # Press C button (menu/action in Shadowrun)
    xdo("KP_3")
    time.sleep(2)
    capture("14_c_button_menu")

    # More exploration - larger movements
    print("\nDeep exploration...")
    big_moves = [
        ("d", 5.0), ("w", 5.0),  # Go far upper-right
        ("d", 5.0), ("s", 5.0),  # Go far lower-right
        ("a", 10.0),             # Go far left
        ("w", 5.0),              # Go far up
    ]

    for i, (key, dur) in enumerate(big_moves):
        xdo_hold(key, dur)
        time.sleep(0.5)
        capture(f"15_deep_{i:02d}")

    # Try Start button to open game menu
    xdo("Return")
    time.sleep(2)
    capture("16_game_menu")

    # Close menu
    xdo("KP_2")
    time.sleep(1)

    # Final panoramic captures - walk in a big circle
    print("\nPanoramic sweep...")
    for angle in range(8):
        key = ["w", "w", "d", "d", "s", "s", "a", "a"][angle]
        xdo_hold(key, 3.0)
        time.sleep(0.3)
        capture(f"17_panorama_{angle:02d}")


def advanced_gameplay():
    """Try to get deeper into the game - enter buildings, trigger events."""

    print("\n--- Phase 4: Advanced exploration ---")

    # In Shadowrun Genesis, A button = action/talk, B = magic, C = item menu
    # Start = pause/status. The game starts in a building.

    # Try mashing A near objects/NPCs to trigger dialogue
    for i in range(4):
        # Walk a bit then try to interact
        xdo_hold("d", 1.5)
        xdo("KP_1")  # A = interact
        time.sleep(2)
        capture(f"18_interact_{i:02d}")

        # Advance any dialogue
        for j in range(3):
            xdo("KP_1")
            time.sleep(1)

    # Try to exit building (usually by walking to a door/exit)
    print("Attempting to find exit...")
    xdo_hold("s", 4.0)  # Walk down
    xdo_hold("d", 4.0)  # Walk right
    capture("19_finding_exit")

    xdo_hold("s", 4.0)  # More down
    capture("20_more_south")

    xdo_hold("a", 4.0)  # Walk left
    capture("21_going_left")

    xdo_hold("w", 6.0)  # Walk up far
    capture("22_going_north")

    # Final captures
    capture("23_final_position")


def main():
    print("=" * 60)
    print("SHADOWRUN GENESIS - Automated Gameplay Capture")
    print("=" * 60)

    cleanup()
    xvfb, mednafen = start_emulator()

    try:
        navigate_to_gameplay()
        capture_gameplay()
        advanced_gameplay()
    except KeyboardInterrupt:
        print("\nInterrupted by user")
    except Exception as e:
        print(f"\nError: {e}")
    finally:
        print("\n--- Cleanup ---")
        mednafen.terminate()
        time.sleep(1)
        xvfb.terminate()

        # Count captures
        captures = [f for f in os.listdir(CAPTURE_DIR) if f.endswith('.png')]
        print(f"\nTotal captures: {len(captures)}")
        print(f"Saved to: {CAPTURE_DIR}")

        # Show file sizes
        total_size = 0
        for f in sorted(captures):
            path = os.path.join(CAPTURE_DIR, f)
            size = os.path.getsize(path)
            total_size += size
            marker = " ***" if size > 5000 else ""
            print(f"  {f}: {size:,} bytes{marker}")
        print(f"\nTotal: {total_size:,} bytes")


if __name__ == '__main__':
    main()
