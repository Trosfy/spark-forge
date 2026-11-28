#!/usr/bin/env python3
"""Merge the shards of one safetensors checkpoint into a single file, or prove a merged file.

    merge_safetensors_shards.py [--index model.safetensors.index.json] OUTPUT SHARD [SHARD ...]
    merge_safetensors_shards.py --verify [--index model.safetensors.index.json] OUTPUT SHARD [SHARD ...]

Merging writes a fresh header (keys sorted, dtype and shape unchanged, new contiguous offsets, space-padded to a
multiple of 8) and copies each tensor's bytes through one 16 MiB buffer, so memory stays near one chunk. The
output's __metadata__ is the union of the shards' maps; a key with different values in two shards, or a value
that is not a string, is refused. The file is built as OUTPUT.partial, fsynced, then renamed. Every refusal
happens before anything is created; an existing OUTPUT or OUTPUT.partial is never overwritten; a run that fails
while copying leaves its .partial for inspection. --verify re-reads OUTPUT and the shards and requires the same
key set (and the index's), equal dtype and shape, and an equal sha256 for every tensor. Standard library only.
"""
import argparse
import contextlib
import hashlib
import json
import math
import os
import struct
import sys
from collections import namedtuple

CHUNK_BYTES = 16 * 1024 * 1024
MAX_HEADER_BYTES = 100_000_000
DTYPE_BITS = {
    **dict.fromkeys(("BOOL", "U8", "I8", "F8_E5M2", "F8_E4M3", "F8_E8M0"), 8),
    **dict.fromkeys(("I16", "U16", "F16", "BF16"), 16),
    **dict.fromkeys(("I32", "U32", "F32"), 32),
    **dict.fromkeys(("I64", "U64", "F64", "C64"), 64),
    "F4": 4, "F6_E2M3": 6, "F6_E3M2": 6,
}
Shard = namedtuple("Shard", "path data_start tensors metadata")


class MergeError(Exception):
    pass


def span(entry):
    begin, end = entry["data_offsets"]
    return end - begin


def stream(f, position, length, *sinks):
    """Pass length bytes of f from position to every sink, through one reusable chunk buffer."""
    f.seek(position)
    buffer = memoryview(bytearray(min(length, CHUNK_BYTES)))
    while length:
        count = f.readinto(buffer[: min(length, len(buffer))])
        if not count:
            raise MergeError(f"{f.name}: ended {length} bytes early (truncated, or changed while reading)")
        for sink in sinks:
            sink(buffer[:count])
        length -= count


def digest(f, position, length, *sinks):
    tensor_hash = hashlib.sha256()
    stream(f, position, length, tensor_hash.update, *sinks)
    return tensor_hash.hexdigest()


def check_entry(path, key, entry):
    try:
        bits = DTYPE_BITS[entry["dtype"]]
        numbers = [*entry["shape"], *entry["data_offsets"]]
        valid = len(entry["data_offsets"]) == 2 and all(type(n) is int and n >= 0 for n in numbers)
    except (KeyError, TypeError):
        valid = False
    if not valid:
        raise MergeError(f"{path}: tensor {key!r} has a malformed entry or an unsupported dtype: {entry!r:.120}")
    if span(entry) * 8 != math.prod(entry["shape"]) * bits:
        raise MergeError(f"{path}: tensor {key!r} spans {span(entry)} bytes, not its shape times {entry['dtype']}")


def check_layout(path, tensors, data_length):
    """Require the offsets to tile the data region exactly: inside it, without overlap, hole or leftover."""
    for key, entry in tensors.items():
        check_entry(path, key, entry)
    expected = 0
    for key, entry in sorted(tensors.items(), key=lambda item: item[1]["data_offsets"]):
        begin, end = entry["data_offsets"]
        if end > data_length:
            raise MergeError(f"{path}: tensor {key!r} ends at byte {end} but the data region has {data_length}: "
                             "the file is truncated or its offsets are out of range")
        if begin < expected:
            raise MergeError(f"{path}: tensor {key!r} overlaps the one before it (starts at {begin}, that ends at "
                             f"{expected})")
        if begin > expected:
            raise MergeError(f"{path}: {begin - expected} bytes before tensor {key!r} belong to no tensor")
        expected = end
    if expected != data_length:
        raise MergeError(f"{path}: the last {data_length - expected} bytes belong to no tensor")


def is_string_map(value):
    return isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items())


def read_header(path):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        prefix = f.read(8)
        if len(prefix) < 8:
            raise MergeError(f"{path}: truncated, {size} bytes is too short for the 8-byte header length")
        (header_bytes,) = struct.unpack("<Q", prefix)
        if header_bytes > MAX_HEADER_BYTES:
            raise MergeError(f"{path}: header length {header_bytes} is implausible; not a safetensors file")
        if 8 + header_bytes > size:
            raise MergeError(f"{path}: truncated, the header needs {header_bytes} bytes and the file has {size - 8}")
        raw = f.read(header_bytes)
    try:
        header = json.loads(raw)
    except ValueError as error:
        raise MergeError(f"{path}: header is not valid JSON: {error}") from None
    if not isinstance(header, dict):
        raise MergeError(f"{path}: header is not a JSON object")
    metadata = header.pop("__metadata__", {})
    if not is_string_map(metadata):
        raise MergeError(f"{path}: __metadata__ is not a map of strings to strings; it cannot be carried")
    check_layout(path, header, size - 8 - header_bytes)
    return Shard(path, 8 + header_bytes, header, metadata)


def tensors_by_key(shards):
    owners = {}
    for shard in shards:
        for key, entry in shard.tensors.items():
            if key in owners:
                raise MergeError(f"duplicate key {key!r} in {owners[key][0].path} and {shard.path}")
            owners[key] = (shard, entry)
    return owners


def merged_metadata(shards):
    merged = {}
    for shard in shards:
        for key, value in shard.metadata.items():
            if merged.setdefault(key, value) != value:
                raise MergeError(f"__metadata__ key {key!r} is {merged[key]!r} in one shard and {value!r} in "
                                 f"{shard.path}; it cannot be carried")
    return merged


def check_index(index_path, owners):
    try:
        with open(index_path, "rb") as f:
            index = json.load(f)
    except ValueError as error:
        raise MergeError(f"{index_path}: not valid JSON: {error}") from None
    weight_map = index.get("weight_map") if isinstance(index, dict) else None
    if not isinstance(weight_map, dict):
        raise MergeError(f"{index_path}: no weight_map")
    keys = set(owners)
    if set(weight_map) != keys:
        raise MergeError(f"{index_path} and the tensors disagree: missing from the index "
                         f"{sorted(keys - set(weight_map))[:3]}, only in the index "
                         f"{sorted(set(weight_map) - keys)[:3]}")
    total = (index.get("metadata") or {}).get("total_size")
    data_bytes = sum(span(entry) for _, entry in owners.values())
    if total is not None and total != data_bytes:
        raise MergeError(f"{index_path} says total_size {total} but the tensors hold {data_bytes} bytes")


def build_header(owners, metadata):
    header = {"__metadata__": metadata} if metadata else {}
    offset = 0
    for key in sorted(owners):
        entry = owners[key][1]
        header[key] = {"dtype": entry["dtype"], "shape": entry["shape"],
                       "data_offsets": [offset, offset + span(entry)]}
        offset += span(entry)
    body = json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body += b" " * (-len(body) % 8)
    return struct.pack("<Q", len(body)) + body


def merge(output, shard_paths, index_path=None):
    partial = output + ".partial"
    for path in (output, partial):
        if os.path.lexists(path):
            raise MergeError(f"{path} already exists; not overwriting it")
    shards = [read_header(path) for path in shard_paths]
    owners = tensors_by_key(shards)
    if index_path:
        check_index(index_path, owners)
    header = build_header(owners, merged_metadata(shards))
    whole = hashlib.sha256()
    with contextlib.ExitStack() as stack:
        sources = {shard.path: stack.enter_context(open(shard.path, "rb", buffering=0)) for shard in shards}
        destination = stack.enter_context(open(partial, "xb"))
        sinks = (destination.write, whole.update)
        for sink in sinks:
            sink(header)
        for key in sorted(owners):
            shard, entry = owners[key]
            stream(sources[shard.path], shard.data_start + entry["data_offsets"][0], span(entry), *sinks)
        destination.flush()
        os.fsync(destination.fileno())
    os.rename(partial, output)
    return (f"merged {len(shards)} shards, {len(owners)} tensors{' (index agrees)' if index_path else ''} "
            f"into {output}: size={os.path.getsize(output)} sha256={whole.hexdigest()}")


def verify(output, shard_paths, index_path=None):
    shards = [read_header(path) for path in shard_paths]
    owners = tensors_by_key(shards)
    merged = read_header(output)
    if set(merged.tensors) != set(owners):
        raise MergeError(f"key sets differ: only in the output {sorted(set(merged.tensors) - set(owners))[:3]}, "
                         f"only in the shards {sorted(set(owners) - set(merged.tensors))[:3]}")
    if merged.metadata != merged_metadata(shards):
        raise MergeError(f"{output}: __metadata__ is not the union of the shards' metadata")
    if index_path:
        check_index(index_path, owners)
    whole = hashlib.sha256()
    with contextlib.ExitStack() as stack:
        sources = {shard.path: stack.enter_context(open(shard.path, "rb", buffering=0)) for shard in shards}
        merged_file = stack.enter_context(open(output, "rb", buffering=0))
        stream(merged_file, 0, merged.data_start, whole.update)
        for key, entry in sorted(merged.tensors.items(), key=lambda item: item[1]["data_offsets"]):
            shard, source = owners[key]
            if (entry["dtype"], entry["shape"]) != (source["dtype"], source["shape"]):
                raise MergeError(f"tensor {key!r} differs in dtype or shape: the output has {entry['dtype']} "
                                 f"{entry['shape']} but the shard has {source['dtype']} {source['shape']}")
            expected = digest(sources[shard.path], shard.data_start + source["data_offsets"][0], span(source))
            actual = digest(merged_file, merged.data_start + entry["data_offsets"][0], span(entry), whole.update)
            if actual != expected:
                raise MergeError(f"tensor {key!r}: sha256 differs, shard {expected}, output {actual}")
    return (f"verified {output} against {len(shards)} shards{' and the index' if index_path else ''}: "
            f"{len(owners)} tensors with equal key set, dtype, shape and per-tensor sha256: "
            f"size={os.path.getsize(output)} sha256={whole.hexdigest()}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", help="the merged file to write, or with --verify to check")
    parser.add_argument("shards", nargs="+", help="the shard files, in any order")
    parser.add_argument("--index", help="model.safetensors.index.json; its weight_map must name exactly the tensors")
    parser.add_argument("--verify", action="store_true", help="prove an existing OUTPUT against the shards")
    args = parser.parse_args(argv)
    try:
        print((verify if args.verify else merge)(args.output, args.shards, args.index))
    except (MergeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
