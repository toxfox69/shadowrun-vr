#!/usr/bin/env python3
"""
Ghidra Headless Analyzer Script for Shadowrun Genesis ROM

Runs Ghidra in headless mode to:
1. Import the ROM as Motorola 68000
2. Auto-analyze
3. Export disassembly, function list, and cross-references
4. Look for known Shadowrun data structures

Usage:
    python ghidra_analyze.py <rom_path>

Requires GHIDRA_HOME to be set or Ghidra at /opt/ghidra/
"""

import os
import sys
import subprocess
import json
from pathlib import Path

GHIDRA_HOME = os.environ.get('GHIDRA_HOME', '/opt/ghidra')
PROJECT_DIR = '/root/shadowrun-vr/ghidra_project'
OUTPUT_DIR = '/root/shadowrun-vr/research'

# Known Shadowrun Genesis memory map regions (from community research)
KNOWN_REGIONS = {
    'vector_table': (0x000000, 0x000100, 'M68K vector table'),
    'rom_header': (0x000100, 0x000200, 'Genesis ROM header'),
    'game_code': (0x000200, None, 'Main game code (68000)'),
    # These offsets are approximate - need to verify per ROM version
    'tile_data_hint': (0x020000, 0x060000, 'Likely tile/sprite data region'),
    'map_data_hint': (0x060000, 0x080000, 'Likely map/level data region'),
    'text_data_hint': (0x080000, 0x090000, 'Likely text/dialogue data region'),
    'music_data_hint': (0x090000, None, 'Likely music/SFX data region'),
}

# Shadowrun-specific patterns to search for
SEARCH_PATTERNS = {
    'dialogue_marker': b'\x00\x00\xFF\xFF',  # Common dialogue terminator
    'map_header': b'\x00\x40',  # Common map width marker (64 tiles)
    'sprite_table': b'\x00\x00\x00\x00\x00\x00\x00\x00',  # Sprite attr table padding
}


def find_ghidra():
    """Locate Ghidra installation."""
    candidates = [
        GHIDRA_HOME,
        '/opt/ghidra',
        os.path.expanduser('~/ghidra'),
    ]

    # Check for extracted Ghidra dirs
    for base in ['/opt', '/tmp']:
        if os.path.isdir(base):
            for d in os.listdir(base):
                if d.startswith('ghidra_'):
                    candidates.append(os.path.join(base, d))

    for path in candidates:
        headless = os.path.join(path, 'support', 'analyzeHeadless')
        if os.path.exists(headless):
            return path

    return None


def run_headless_analysis(rom_path: str, ghidra_path: str):
    """Run Ghidra headless analysis on the ROM."""
    os.makedirs(PROJECT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    headless = os.path.join(ghidra_path, 'support', 'analyzeHeadless')

    # Write a Ghidra script to export analysis
    script_path = os.path.join(PROJECT_DIR, 'ExportAnalysis.java')
    with open(script_path, 'w') as f:
        f.write('''
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.io.*;

public class ExportAnalysis extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outDir = "%s";

        // Export function list
        PrintWriter fw = new PrintWriter(outDir + "/functions.txt");
        FunctionIterator funcs = currentProgram.getFunctionManager().getFunctions(true);
        while (funcs.hasNext()) {
            Function f = funcs.next();
            fw.printf("0x%%08X %%s (%%d bytes)\\n",
                f.getEntryPoint().getOffset(),
                f.getName(),
                f.getBody().getNumAddresses());
        }
        fw.close();

        // Export strings
        PrintWriter sw = new PrintWriter(outDir + "/strings.txt");
        DataIterator dataIter = currentProgram.getListing().getDefinedData(true);
        while (dataIter.hasNext()) {
            Data data = dataIter.next();
            if (data.getDataType().getName().contains("string")) {
                sw.printf("0x%%08X: %%s\\n",
                    data.getAddress().getOffset(),
                    data.getValue());
            }
        }
        sw.close();

        println("Analysis exported to " + outDir);
    }
}
''' % OUTPUT_DIR)

    cmd = [
        headless,
        PROJECT_DIR, 'ShadowrunGenesis',
        '-import', rom_path,
        '-processor', 'M68000',
        '-postScript', 'ExportAnalysis.java',
        '-scriptPath', PROJECT_DIR,
        '-overwrite',
        '-log', os.path.join(OUTPUT_DIR, 'ghidra_analysis.log'),
    ]

    print(f"Running Ghidra headless analysis...")
    print(f"  ROM: {rom_path}")
    print(f"  Processor: Motorola 68000")
    print(f"  Project: {PROJECT_DIR}")
    print(f"  Output: {OUTPUT_DIR}")
    print()

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)

    if result.returncode == 0:
        print("Analysis complete!")
        if os.path.exists(os.path.join(OUTPUT_DIR, 'functions.txt')):
            with open(os.path.join(OUTPUT_DIR, 'functions.txt')) as f:
                funcs = f.readlines()
            print(f"  Found {len(funcs)} functions")
    else:
        print(f"Ghidra analysis failed (exit {result.returncode})")
        print(result.stderr[:1000] if result.stderr else "No stderr")

    return result.returncode == 0


def scan_rom_patterns(rom_path: str):
    """Scan ROM for known data structure patterns without Ghidra."""
    with open(rom_path, 'rb') as f:
        data = f.read()

    results = {}

    # Find text strings (ASCII printable sequences >= 4 chars)
    strings = []
    current = bytearray()
    current_start = 0
    for i, b in enumerate(data):
        if 0x20 <= b <= 0x7E:
            if not current:
                current_start = i
            current.append(b)
        else:
            if len(current) >= 4:
                strings.append((current_start, current.decode('ascii')))
            current = bytearray()

    results['strings'] = strings[:500]  # First 500

    # Find potential pointer tables (sequences of 32-bit addresses pointing within ROM)
    rom_size = len(data)
    pointer_tables = []
    for offset in range(0, rom_size - 16, 4):
        ptrs = []
        for j in range(4):
            addr = int.from_bytes(data[offset + j*4:offset + j*4 + 4], 'big')
            if 0x200 <= addr < rom_size:
                ptrs.append(addr)
            else:
                break
        if len(ptrs) >= 4:
            pointer_tables.append((offset, ptrs))

    results['pointer_tables'] = pointer_tables[:100]

    # Save results
    output_path = os.path.join(OUTPUT_DIR, 'rom_scan_results.json')
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Convert to serializable format
    export = {
        'rom_path': rom_path,
        'rom_size': rom_size,
        'strings_found': len(results['strings']),
        'strings_sample': [(hex(off), s) for off, s in results['strings'][:100]],
        'pointer_tables_found': len(results['pointer_tables']),
        'pointer_tables_sample': [
            {'offset': hex(off), 'pointers': [hex(p) for p in ptrs]}
            for off, ptrs in results['pointer_tables'][:20]
        ],
    }

    with open(output_path, 'w') as f:
        json.dump(export, f, indent=2)

    print(f"ROM scan results saved to {output_path}")
    print(f"  Strings found: {len(results['strings'])}")
    print(f"  Pointer tables found: {len(results['pointer_tables'])}")
    print(f"\n  Sample strings:")
    for off, s in results['strings'][:20]:
        print(f"    0x{off:06X}: {s}")

    return results


def main():
    if len(sys.argv) < 2:
        print("Usage: python ghidra_analyze.py <rom_path> [--scan-only]")
        print("\nOptions:")
        print("  --scan-only   Skip Ghidra, just scan for patterns")
        sys.exit(1)

    rom_path = sys.argv[1]
    if not os.path.exists(rom_path):
        print(f"ROM not found: {rom_path}")
        sys.exit(1)

    if '--scan-only' in sys.argv:
        scan_rom_patterns(rom_path)
        return

    ghidra_path = find_ghidra()
    if ghidra_path:
        print(f"Found Ghidra at: {ghidra_path}")
        run_headless_analysis(rom_path, ghidra_path)
    else:
        print("Ghidra not found. Running pattern scan only.")
        print("Install Ghidra: unzip /tmp/ghidra.zip -d /opt/")
        scan_rom_patterns(rom_path)


if __name__ == '__main__':
    main()
