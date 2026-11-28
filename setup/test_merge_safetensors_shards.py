"""merge_safetensors_shards: the merged file read back independently, every refusal, and the memory bound."""
import contextlib
import hashlib
import importlib.util
import io
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SETUP_DIR = Path(__file__).resolve().parent
TOOL = SETUP_DIR / "merge_safetensors_shards.py"
sys.path.insert(0, str(SETUP_DIR))

import merge_safetensors_shards as tool  # noqa: E402
from merge_safetensors_shards import MergeError  # noqa: E402

# Runs the tool in a fresh interpreter and prints that process's own peak resident set (KiB) as the last line.
PEAK_PROBE = """
import re, sys
sys.path.insert(0, sys.argv[1])
import merge_safetensors_shards as tool
code = tool.main(sys.argv[2:])
print(re.search(r"VmHWM:\\s+(\\d+) kB", open("/proc/self/status").read()).group(1))
sys.exit(code)
"""
ITEMSIZE = {"F32": 4, "BF16": 2, "I64": 8, "U8": 1, "BOOL": 1, "F16": 2}


def tensor(dtype, shape, seed):
    return dtype, shape, bytes((seed + i * 7) % 251 for i in range(math.prod(shape) * ITEMSIZE[dtype]))


def shard_bytes(header, data):
    """A safetensors file from a header object and data bytes, with no check that they agree."""
    body = json.dumps(header).encode()
    body += b" " * (-len(body) % 8)
    return struct.pack("<Q", len(body)) + body + data


def forged(size, **entries):
    """A shard of `size` zero bytes whose header lists entries = (dtype, shape, begin, end), right or not."""
    header = {key: {"dtype": dtype, "shape": shape, "data_offsets": [begin, end]}
              for key, (dtype, shape, begin, end) in entries.items()}
    return shard_bytes(header, bytes(size))


def write_shard(path, tensors, metadata=None):
    """Tensors are laid out, and listed in the header, in the order given (not sorted)."""
    header, data = ({"__metadata__": metadata} if metadata is not None else {}), b""
    for key, (dtype, shape, content) in tensors.items():
        header[key] = {"dtype": dtype, "shape": shape, "data_offsets": [len(data), len(data) + len(content)]}
        data += content
    Path(path).write_bytes(shard_bytes(header, data))


def read_independently(path):
    """Parse a safetensors file from the format's definition: u64 LE header size, JSON header, raw bytes."""
    blob = Path(path).read_bytes()
    (size,) = struct.unpack_from("<Q", blob)
    raw = blob[8 : 8 + size]
    assert size % 8 == 0 and raw[:1] == b"{" and raw.rstrip(b" ").endswith(b"}")
    header, data = json.loads(raw), blob[8 + size :]
    metadata = header.pop("__metadata__", {})
    assert list(header) == sorted(header)
    tensors, cursor = {}, 0
    for key, entry in sorted(header.items(), key=lambda item: item[1]["data_offsets"]):
        begin, end = entry["data_offsets"]
        assert begin == cursor and end - begin == math.prod(entry["shape"]) * ITEMSIZE[entry["dtype"]]
        tensors[key] = (entry["dtype"], entry["shape"], data[begin:end])
        cursor = end
    assert cursor == len(data) and list(tensors) == sorted(tensors)
    return tensors, metadata


SHARD_A = {
    "zeta.weight": tensor("F32", [2, 3], 1),
    "alpha.bias": tensor("BF16", [4], 2),
    "scalar": tensor("I64", [], 3),
    "empty": tensor("F32", [0, 4], 4),
}
SHARD_B = {
    "mid.mask": tensor("BOOL", [5], 5),
    "beta.half": tensor("F16", [3, 2], 6),
    "gamma.bytes": tensor("U8", [7], 7),
}


class MergeShardsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.shard_a, self.shard_b = str(self.dir / "a.safetensors"), str(self.dir / "b.safetensors")
        write_shard(self.shard_a, SHARD_A, {"format": "pt"})
        write_shard(self.shard_b, SHARD_B, {"format": "pt", "origin": "b"})
        self.out = str(self.dir / "merged.safetensors")

    def merge(self, *shards, **kwargs):
        return tool.merge(self.out, list(shards or (self.shard_a, self.shard_b)), **kwargs)

    def corrupt(self, edit):
        blob = bytearray(Path(self.out).read_bytes())
        edit(blob)
        Path(self.out).write_bytes(blob)

    def test_merged_file_holds_every_tensor_byte_for_byte_and_leaves_no_partial(self):
        summary = self.merge()
        tensors, metadata = read_independently(self.out)
        self.assertEqual(tensors, {**SHARD_A, **SHARD_B})
        self.assertEqual(metadata, {"format": "pt", "origin": "b"})
        self.assertEqual(sorted(os.listdir(self.dir)), ["a.safetensors", "b.safetensors", "merged.safetensors"])
        blob = Path(self.out).read_bytes()
        self.assertIn(f"size={len(blob)} sha256={hashlib.sha256(blob).hexdigest()}", summary)
        self.assertEqual(tool.verify(self.out, [self.shard_b, self.shard_a]).split(": ")[-1], summary.split(": ")[-1])

    @unittest.skipUnless(importlib.util.find_spec("safetensors"), "safetensors is not installed")
    def test_safetensors_library_reads_the_merged_file(self):
        from safetensors import safe_open

        self.merge()
        for framework in ("pt", "np"):
            try:
                handle = safe_open(self.out, framework=framework)
                break
            except ModuleNotFoundError:
                continue
        else:
            self.skipTest("neither torch nor numpy is installed")
        with handle:
            self.assertEqual(sorted(handle.keys()), sorted({**SHARD_A, **SHARD_B}))
            self.assertEqual(handle.get_slice("zeta.weight").get_shape(), [2, 3])
            self.assertEqual(handle.get_slice("alpha.bias").get_dtype(), "BF16")

    def test_main_prints_the_summary_and_reports_a_refusal_as_exit_code_1(self):
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(tool.main([self.out, self.shard_a, self.shard_b]), 0)
        self.assertIn("merged 2 shards, 7 tensors", stdout.getvalue())
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(tool.main([self.out, self.shard_a, self.shard_b]), 1)
        self.assertIn("error: ", stderr.getvalue())

    def test_index_must_name_exactly_the_tensors_and_their_byte_total(self):
        keys, total = {**SHARD_A, **SHARD_B}, sum(len(content) for _, _, content in {**SHARD_A, **SHARD_B}.values())
        index = self.dir / "index.json"
        for label, weight_map, size, message in (
            ("extra key", {**dict.fromkeys(keys, "x"), "ghost": "x"}, total, r"only in the index \['ghost'\]"),
            ("missing key", dict.fromkeys(list(keys)[1:], "x"), total, r"missing from the index \['zeta.weight'\]"),
            ("wrong total", dict.fromkeys(keys, "x"), total + 1, "total_size"),
        ):
            with self.subTest(label):
                index.write_text(json.dumps({"metadata": {"total_size": size}, "weight_map": weight_map}))
                with self.assertRaisesRegex(MergeError, message):
                    self.merge(index_path=str(index))
        index.write_text(json.dumps({"metadata": {"total_size": total}, "weight_map": dict.fromkeys(keys, "x")}))
        self.merge(index_path=str(index))
        tool.verify(self.out, [self.shard_a, self.shard_b], str(index))

    def test_refuses_bad_inputs_and_creates_nothing(self):
        good = Path(self.shard_a).read_bytes()
        cases = {
            "truncated data": (good[:-3], "ends at byte"),
            "truncated header": (good[:20], "truncated, the header needs"),
            "shorter than the length prefix": (good[:5], "too short"),
            "not safetensors": (b"\xff" * 64, "implausible"),
            "overlap": (forged(12, x=("F32", [2], 0, 8), y=("F32", [2], 4, 12)), "overlaps"),
            "gap": (forged(20, x=("F32", [2], 0, 8), y=("F32", [2], 12, 20)), "belong to no tensor"),
            "trailing bytes": (forged(12, x=("F32", [2], 0, 8)), "last 4 bytes"),
            "length is not shape times dtype": (forged(8, x=("F32", [3], 0, 8)), "shape times F32"),
            "unknown dtype": (forged(8, x=("F99", [2], 0, 8)), "unsupported dtype"),
            "non-string metadata value": (shard_bytes({"__metadata__": {"n": 1}}, b""), "cannot be carried"),
        }
        for label, (content, message) in cases.items():
            with self.subTest(label):
                bad = self.dir / "bad.safetensors"
                bad.write_bytes(content)
                with self.assertRaisesRegex(MergeError, message):
                    self.merge(self.shard_a, str(bad))
        write_shard(self.dir / "dup.safetensors", {"alpha.bias": SHARD_A["alpha.bias"]})
        write_shard(self.dir / "clash.safetensors", {"other": SHARD_B["gamma.bytes"]}, {"format": "flax"})
        for shard, message in (("dup", "duplicate key 'alpha.bias'"), ("clash", "'format' is 'pt'")):
            with self.assertRaisesRegex(MergeError, message):
                self.merge(self.shard_a, str(self.dir / f"{shard}.safetensors"))
        self.assertFalse(os.path.exists(self.out) or os.path.exists(self.out + ".partial"))
        for blocker in ("taken.safetensors", "held.safetensors.partial"):
            (self.dir / blocker).write_bytes(b"keep")
            with self.assertRaisesRegex(MergeError, "already exists"):
                tool.merge(str(self.dir / blocker.removesuffix(".partial")), [self.shard_a])
            self.assertEqual((self.dir / blocker).read_bytes(), b"keep")

    def test_verify_rejects_a_missing_key_a_changed_shape_and_a_flipped_byte(self):
        tool.merge(self.out, [self.shard_a])
        with self.assertRaisesRegex(MergeError, "key sets differ.*only in the shards"):
            tool.verify(self.out, [self.shard_a, self.shard_b])
        self.out = str(self.dir / "complete.safetensors")
        self.merge()
        tool.verify(self.out, [self.shard_a, self.shard_b])

        def reshape(blob):
            at = blob.index(b'"shape":[2,3]')
            blob[at : at + 13] = b'"shape":[3,2]'

        def flip_first_byte_of_alpha_bias(blob):
            (size,) = struct.unpack_from("<Q", blob)
            begin = json.loads(blob[8 : 8 + size])["alpha.bias"]["data_offsets"][0]
            blob[8 + size + begin] ^= 0xFF

        for label, edit, message in (
            ("shape", reshape, "tensor 'zeta.weight'.*shape"),
            ("byte", flip_first_byte_of_alpha_bias, "tensor 'alpha.bias': sha256 differs"),
        ):
            with self.subTest(label):
                good = Path(self.out).read_bytes()
                self.corrupt(edit)
                with self.assertRaisesRegex(MergeError, message):
                    tool.verify(self.out, [self.shard_a, self.shard_b])
                Path(self.out).write_bytes(good)

    @unittest.skipUnless(sys.platform == "linux", "reads VmHWM from /proc")
    def test_peak_memory_stays_near_one_chunk_for_a_tensor_six_chunks_long(self):
        big = tool.CHUNK_BYTES * 6
        write_shard(self.dir / "big.safetensors", {"big": ("U8", [big], os.urandom(big))})
        for extra in ([], ["--verify"]):
            with self.subTest(extra or "merge"):
                arguments = [*extra, self.out, str(self.dir / "big.safetensors"), self.shard_a]
                run = subprocess.run([sys.executable, "-I", "-c", PEAK_PROBE, str(SETUP_DIR), *arguments],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertLess(int(run.stdout.splitlines()[-1]) * 1024, 3 * tool.CHUNK_BYTES)


if __name__ == "__main__":
    unittest.main()
