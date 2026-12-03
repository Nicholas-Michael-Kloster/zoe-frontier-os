"""Zoe Frontier OS Unified 64-Bit SHA-512 / SHA-384 Engine & ZOEZ2 Cross-OS Codec.

Pure Python stdlib wrapper over OpenSSL's zero-syscall C SIMD fast path (AVX-512, AVX2,
SHA-NI, ARMv8 NEON/SHA2) providing:
  - Runtime CPU ISA crypto flag detection (x86_64 & aarch64)
  - Unified 128-byte aligned streaming digest interface (SHA-384 CNSA 2.0, SHA-512, SHA-256)
  - ZOEZ2 binary archive codec wire-compatible with Android (ZoeStorageOptimizer.java)
    and Apple (ZoeStorageOptimizer.swift), using RFC 1951 raw DEFLATE + constant-time
    SHA-384 / SHA-512 digest verification
  - Live throughput benchmarking across SHA-256, SHA-384, and SHA-512
"""
from __future__ import annotations

import dataclasses
import hashlib
import hmac
import pathlib
import platform
import struct
import time
import zlib
from typing import Dict, Iterable, List, Tuple

ZOEZ2_MAGIC = b"ZOEZ2"
ALG_SHA384_CODE = 0x38
ALG_SHA512_CODE = 0x52
ALIGNED_STREAM_CHUNK = 64 * 1024  # 65,536 bytes = 512 x 128-byte SHA-512 blocks

_ALG_TABLE: Dict[str, Tuple[int, int]] = {
    "sha384": (ALG_SHA384_CODE, 48),
    "sha512": (ALG_SHA512_CODE, 64),
}
_CODE_TO_ALG: Dict[int, Tuple[str, int]] = {
    ALG_SHA384_CODE: ("sha384", 48),
    ALG_SHA512_CODE: ("sha512", 64),
}


@dataclasses.dataclass(frozen=True)
class CpuCryptoProfile:
    arch: str
    model: str
    crypto_flags: Tuple[str, ...]
    dispatch_hint: str


@dataclasses.dataclass(frozen=True)
class BenchEntry:
    algorithm: str
    megabytes: int
    elapsed_ms: float
    mb_per_sec: float
    digest_prefix: str


def detect_cpu_crypto_profile() -> CpuCryptoProfile:
    """Inspect host CPU architecture and hardware crypto SIMD/ISA flags read-only."""
    arch = platform.machine() or "unknown"
    model = platform.processor() or arch
    found: List[str] = []
    interesting = (
        "sha512",
        "sha_ni",
        "sha2",
        "avx512f",
        "avx2",
        "vaes",
        "aes",
        "asimd",
        "pmull",
        "gfni",
    )
    cpuinfo = pathlib.Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        try:
            text = cpuinfo.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                low = line.lower()
                if low.startswith("model name") and ":" in line:
                    model = line.split(":", 1)[1].strip()
                if (low.startswith("flags") or low.startswith("features")) and ":" in line:
                    tokens = set(low.split(":", 1)[1].split())
                    for flag in interesting:
                        if flag in tokens and flag not in found:
                            found.append(flag)
                    break
        except OSError:
            pass

    if "sha512" in found:
        hint = "arm64-sha512-ce (zero-syscall hardware SHA-512)"
    elif "avx512f" in found or "avx2" in found:
        hint = "x86_64-avx-simd (zero-syscall 64-bit OpenSSL EVP)"
    elif "asimd" in found:
        hint = "arm64-neon-64bit (zero-syscall BoringSSL/OpenSSL)"
    else:
        hint = "portable-64bit-c (zero-syscall)"
    return CpuCryptoProfile(
        arch=arch,
        model=model,
        crypto_flags=tuple(found),
        dispatch_hint=hint,
    )


class ZoeDigestStream:
    """Unified digest_init / update / final streaming wrapper over 64-bit SHA-512 / SHA-384."""

    def __init__(self, algorithm: str = "sha384") -> None:
        alg = algorithm.lower().replace("-", "")
        if alg not in ("sha256", "sha384", "sha512"):
            raise ValueError(f"Unsupported digest algorithm: {algorithm}")
        self.algorithm = alg
        self._hasher = hashlib.new(alg)
        self.bytes_processed = 0

    def update(self, chunk: bytes | bytearray | memoryview) -> "ZoeDigestStream":
        if chunk:
            self._hasher.update(chunk)
            self.bytes_processed += len(chunk)
        return self

    def digest(self) -> bytes:
        return self._hasher.digest()

    def hexdigest(self) -> str:
        return self._hasher.hexdigest()

    @classmethod
    def hash_file(cls, path: pathlib.Path, algorithm: str = "sha384") -> str:
        stream = cls(algorithm)
        with path.open("rb") as fh:
            while True:
                buf = fh.read(ALIGNED_STREAM_CHUNK)
                if not buf:
                    break
                stream.update(buf)
        return stream.hexdigest()


def constant_time_equal(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


def compress_zoez2(raw: bytes, algorithm: str = "sha384") -> bytes:
    """Pack raw bytes into a cross-OS ZOEZ2 container verified by SHA-384 or SHA-512."""
    alg = algorithm.lower().replace("-", "")
    if alg not in _ALG_TABLE:
        raise ValueError(f"ZOEZ2 requires sha384 or sha512, got: {algorithm}")
    code, _digest_len = _ALG_TABLE[alg]
    digest = hashlib.new(alg, raw).digest()
    compressor = zlib.compressobj(level=9, method=zlib.DEFLATED, wbits=-15)
    body = compressor.compress(raw) + compressor.flush()
    return ZOEZ2_MAGIC + bytes([code]) + struct.pack(">I", len(raw)) + digest + body


def decompress_zoez2(envelope: bytes) -> Tuple[bytes, str]:
    """Verify ZOEZ2 header, RFC 1951 bitstream, and constant-time SHA-384/SHA-512 digest."""
    if len(envelope) < 10:
        raise ValueError("ZOEZ2 archive truncated")
    if envelope[:5] != ZOEZ2_MAGIC:
        raise ValueError("Invalid ZOEZ2 magic header")
    code = envelope[5]
    if code not in _CODE_TO_ALG:
        raise ValueError(f"Unsupported ZOEZ2 digest algorithm byte: 0x{code:02x}")
    alg, digest_len = _CODE_TO_ALG[code]
    header_len = 10 + digest_len
    if len(envelope) < header_len:
        raise ValueError("ZOEZ2 archive truncated inside header")

    (expected_len,) = struct.unpack(">I", envelope[6:10])
    if expected_len > 64 * 1024 * 1024:
        raise ValueError(f"ZOEZ2 declared payload too large: {expected_len}")
    expected_digest = envelope[10:header_len]
    body = envelope[header_len:]

    decomp = zlib.decompressobj(-15)
    try:
        raw = decomp.decompress(body, max_length=expected_len + 1)
        if len(raw) > expected_len or decomp.unconsumed_tail:
            raise ValueError(
                f"ZOEZ2 decompressed payload exceeds declared length {expected_len}"
            )
        tail = decomp.flush()
    except zlib.error as err:
        raise ValueError("ZOEZ2 bitstream corrupted (bit-flip detected)") from err

    if tail:
        raise ValueError("ZOEZ2 bitstream has unexpected trailing flush data")
    if not decomp.eof:
        raise ValueError("ZOEZ2 bitstream truncated (missing end-of-block)")
    if decomp.unused_data:
        raise ValueError("ZOEZ2 bitstream contains unauthenticated trailing bytes")
    restored = raw

    if len(restored) != expected_len:
        raise ValueError(f"ZOEZ2 length mismatch: expected {expected_len}, got {len(restored)}")
    actual_digest = hashlib.new(alg, restored).digest()
    if not constant_time_equal(expected_digest, actual_digest):
        raise ValueError(f"ZOEZ2 {alg.upper()} integrity mismatch (bit-flip detected)")
    return restored, alg


def benchmark_algorithms(
    megabytes: int = 16,
    algorithms: Iterable[str] = ("sha256", "sha384", "sha512"),
) -> List[BenchEntry]:
    """Measure zero-syscall OpenSSL throughput over 128-byte aligned 1 MiB buffers."""
    mb = max(1, min(256, int(megabytes)))
    chunk = b"\x5a" * (1024 * 1024)
    results: List[BenchEntry] = []
    for alg in algorithms:
        stream = ZoeDigestStream(alg)
        t0 = time.perf_counter()
        for _ in range(mb):
            stream.update(chunk)
        hex_digest = stream.hexdigest()
        dt = max(1e-9, time.perf_counter() - t0)
        results.append(
            BenchEntry(
                algorithm=stream.algorithm.upper(),
                megabytes=mb,
                elapsed_ms=round(dt * 1000.0, 2),
                mb_per_sec=round(mb / dt, 1),
                digest_prefix=hex_digest[:16],
            )
        )
    return results
