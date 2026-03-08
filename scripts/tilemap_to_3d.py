#!/usr/bin/env python3
"""
Tilemap → 3D Scene Converter

Takes extracted Genesis tilemap data and converts it to 3D geometry
suitable for VR rendering. Outputs glTF format.

Shadowrun Genesis uses an isometric perspective with implied depth layers:
- Ground tiles (walkable surface)
- Wall/building tiles (vertical surfaces)
- Overhead tiles (ceilings, overhangs)
- Object tiles (furniture, items, NPCs)

This script assigns Z-depth based on tile type and generates a 3D scene.
"""

import json
import struct
import sys
import os
import math
from pathlib import Path

# glTF 2.0 minimal builder
class GLTFBuilder:
    """Build a minimal glTF 2.0 file with textured quads."""

    def __init__(self):
        self.nodes = []
        self.meshes = []
        self.materials = []
        self.textures = []
        self.images = []
        self.accessors = []
        self.buffer_views = []
        self.buffer_data = bytearray()

    def add_textured_quad(self, name: str, x: float, y: float, z: float,
                          width: float, height: float,
                          texture_path: str = None,
                          rotation: str = 'flat') -> int:
        """
        Add a textured quad to the scene.

        rotation: 'flat' (XZ plane, floor), 'wall' (XY plane, vertical),
                  'iso' (isometric angle ~30 degrees)
        """
        # Vertices for a quad
        if rotation == 'flat':
            vertices = [
                x, z, y,                    # bottom-left
                x + width, z, y,            # bottom-right
                x + width, z, y + height,   # top-right
                x, z, y + height,           # top-left
            ]
        elif rotation == 'wall':
            vertices = [
                x, y, z,
                x + width, y, z,
                x + width, y + height, z,
                x, y + height, z,
            ]
        else:  # iso - tilted at ~30 degrees
            angle = math.radians(30)
            h_proj = height * math.cos(angle)
            z_proj = height * math.sin(angle)
            vertices = [
                x, z, y,
                x + width, z, y,
                x + width, z + z_proj, y + h_proj,
                x, z + z_proj, y + h_proj,
            ]

        # UVs
        uvs = [0, 1, 1, 1, 1, 0, 0, 0]

        # Indices (two triangles)
        indices = [0, 1, 2, 0, 2, 3]

        # Normals (up for flat, forward for wall)
        if rotation == 'flat':
            normals = [0, 1, 0] * 4
        elif rotation == 'wall':
            normals = [0, 0, 1] * 4
        else:
            nx = 0
            ny = math.sin(math.radians(30))
            nz = math.cos(math.radians(30))
            normals = [nx, ny, nz] * 4

        # Pack into buffers
        vert_offset = len(self.buffer_data)
        for v in vertices:
            self.buffer_data.extend(struct.pack('<f', v))
        vert_length = len(self.buffer_data) - vert_offset

        norm_offset = len(self.buffer_data)
        for n in normals:
            self.buffer_data.extend(struct.pack('<f', n))
        norm_length = len(self.buffer_data) - norm_offset

        uv_offset = len(self.buffer_data)
        for u in uvs:
            self.buffer_data.extend(struct.pack('<f', u))
        uv_length = len(self.buffer_data) - uv_offset

        idx_offset = len(self.buffer_data)
        for i in indices:
            self.buffer_data.extend(struct.pack('<H', i))
        idx_length = len(self.buffer_data) - idx_offset

        # Pad to 4-byte alignment
        while len(self.buffer_data) % 4 != 0:
            self.buffer_data.append(0)

        # Buffer views
        bv_base = len(self.buffer_views)
        self.buffer_views.extend([
            {"buffer": 0, "byteOffset": vert_offset, "byteLength": vert_length, "target": 34962},
            {"buffer": 0, "byteOffset": norm_offset, "byteLength": norm_length, "target": 34962},
            {"buffer": 0, "byteOffset": uv_offset, "byteLength": uv_length, "target": 34962},
            {"buffer": 0, "byteOffset": idx_offset, "byteLength": idx_length, "target": 34963},
        ])

        # Accessors
        acc_base = len(self.accessors)
        # Compute min/max for vertices
        vx = vertices[0::3]
        vy = vertices[1::3]
        vz = vertices[2::3]
        self.accessors.extend([
            {"bufferView": bv_base, "componentType": 5126, "count": 4, "type": "VEC3",
             "max": [max(vx), max(vy), max(vz)], "min": [min(vx), min(vy), min(vz)]},
            {"bufferView": bv_base + 1, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": bv_base + 2, "componentType": 5126, "count": 4, "type": "VEC2"},
            {"bufferView": bv_base + 3, "componentType": 5123, "count": 6, "type": "SCALAR"},
        ])

        # Material
        mat_idx = len(self.materials)
        mat = {
            "pbrMetallicRoughness": {
                "baseColorFactor": [1, 1, 1, 1],
                "metallicFactor": 0,
                "roughnessFactor": 1,
            },
            "name": f"mat_{name}"
        }

        if texture_path and os.path.exists(texture_path):
            img_idx = len(self.images)
            self.images.append({"uri": texture_path})
            tex_idx = len(self.textures)
            self.textures.append({
                "source": img_idx,
                "sampler": 0  # nearest-neighbor for pixel art
            })
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": tex_idx}

        self.materials.append(mat)

        # Mesh
        mesh_idx = len(self.meshes)
        self.meshes.append({
            "name": name,
            "primitives": [{
                "attributes": {
                    "POSITION": acc_base,
                    "NORMAL": acc_base + 1,
                    "TEXCOORD_0": acc_base + 2,
                },
                "indices": acc_base + 3,
                "material": mat_idx,
            }]
        })

        # Node
        node_idx = len(self.nodes)
        self.nodes.append({"mesh": mesh_idx, "name": name})

        return node_idx

    def export(self, output_path: str):
        """Export the scene as a .gltf file."""
        import base64

        buffer_b64 = base64.b64encode(bytes(self.buffer_data)).decode('ascii')

        gltf = {
            "asset": {"version": "2.0", "generator": "TIAMAT Shadowrun VR Converter"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(self.nodes)))}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{
                "uri": f"data:application/octet-stream;base64,{buffer_b64}",
                "byteLength": len(self.buffer_data),
            }],
            "samplers": [{
                "magFilter": 9728,  # NEAREST - crucial for pixel art
                "minFilter": 9728,
            }],
        }

        if self.textures:
            gltf["textures"] = self.textures
        if self.images:
            gltf["images"] = self.images

        with open(output_path, 'w') as f:
            json.dump(gltf, f, indent=2)

        print(f"Exported glTF: {output_path}")
        print(f"  Nodes: {len(self.nodes)}")
        print(f"  Meshes: {len(self.meshes)}")
        print(f"  Materials: {len(self.materials)}")
        print(f"  Buffer: {len(self.buffer_data)} bytes")


def tilemap_to_scene(tilemap_data: dict, tile_images_dir: str, output_path: str):
    """
    Convert a tilemap to a 3D scene.

    tilemap_data format:
    {
        "width": 64,
        "height": 64,
        "tile_size": 8,
        "layers": [
            {
                "name": "ground",
                "depth": 0.0,
                "rotation": "flat",
                "tiles": [[tile_id, ...], ...]
            },
            {
                "name": "walls",
                "depth": 0.0,
                "rotation": "wall",
                "tiles": [[tile_id, ...], ...]
            }
        ]
    }
    """
    builder = GLTFBuilder()
    tile_size = tilemap_data.get('tile_size', 8)
    scale = 1.0 / tile_size  # Normalize to unit size

    for layer in tilemap_data.get('layers', []):
        layer_name = layer['name']
        depth = layer.get('depth', 0.0)
        rotation = layer.get('rotation', 'flat')
        tiles = layer.get('tiles', [])

        for row_idx, row in enumerate(tiles):
            for col_idx, tile_id in enumerate(row):
                if tile_id == 0:  # Empty tile
                    continue

                x = col_idx * scale
                y = row_idx * scale
                z = depth

                # For isometric, apply the 2:1 diamond transform
                iso_x = (col_idx - row_idx) * scale * 0.5
                iso_y = (col_idx + row_idx) * scale * 0.25

                tile_img = os.path.join(tile_images_dir, f'tile_{tile_id:04d}.png')
                name = f"{layer_name}_{row_idx}_{col_idx}"

                builder.add_textured_quad(
                    name=name,
                    x=iso_x, y=iso_y, z=z,
                    width=scale, height=scale,
                    texture_path=tile_img if os.path.exists(tile_img) else None,
                    rotation=rotation
                )

    builder.export(output_path)


def demo():
    """Generate a demo scene to test the pipeline."""
    builder = GLTFBuilder()

    # Create a 4x4 grid of floor tiles
    for row in range(4):
        for col in range(4):
            iso_x = (col - row) * 0.5
            iso_y = (col + row) * 0.25
            builder.add_textured_quad(
                name=f"floor_{row}_{col}",
                x=iso_x, y=iso_y, z=0,
                width=0.5, height=0.5,
                rotation='flat'
            )

    # Add some walls
    for i in range(4):
        builder.add_textured_quad(
            name=f"wall_{i}",
            x=(i - 0) * 0.5, y=(i + 0) * 0.25, z=0,
            width=0.5, height=0.5,
            rotation='wall'
        )

    output = '/root/shadowrun-vr/assets/demo_scene.gltf'
    builder.export(output)
    print(f"\nDemo scene: {output}")
    print("Open in https://gltf-viewer.donmccurdy.com/ to preview")


if __name__ == '__main__':
    if '--demo' in sys.argv:
        demo()
    elif len(sys.argv) >= 4:
        tilemap_path = sys.argv[1]
        tiles_dir = sys.argv[2]
        output = sys.argv[3]
        with open(tilemap_path) as f:
            tilemap = json.load(f)
        tilemap_to_scene(tilemap, tiles_dir, output)
    else:
        print("Usage:")
        print("  python tilemap_to_3d.py <tilemap.json> <tiles_dir> <output.gltf>")
        print("  python tilemap_to_3d.py --demo")
