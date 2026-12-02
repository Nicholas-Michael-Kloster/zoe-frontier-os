"""Tests for Zoe Frontier OS unified 64-bit SHA-512 / SHA-384 engine and ZOEZ2 wire codec."""
from __future__ import annotations

import pathlib

import pytest

from zoe_frontier_os.core.crypto_engine import (
    ZoeDigestStream,
    benchmark_algorithms,
    compress_zoez2,
    constant_time_equal,
    decompress_zoez2,
    detect_cpu_crypto_profile,
)


def test_nist_fips_180_4_vectors_sha384_and_sha512() -> None:
    s512 = ZoeDigestStream("sha512").update(b"abc").hexdigest()
    assert s512 == (
        "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
        "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"
    )
    s384 = ZoeDigestStream("sha384").update(b"abc").hexdigest()
    assert s384 == (
        "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded1631a8b605a43ff5bed"
        "8086072ba1e7cc2358baeca134c825a7"
    )


def test_zoez2_sha384_and_sha512_round_trip_and_savings() -> None:
    payload = (b'{"os":"zoe_frontier","cnsa":2.0,"hash":"sha384"}\n') * 120
    packed384 = compress_zoez2(payload, "sha384")
    assert packed384[:5] == b"ZOEZ2"
    assert packed384[5] == 0x38
    assert len(packed384) < len(payload) // 2
    restored384, alg384 = decompress_zoez2(packed384)
    assert restored384 == payload
    assert alg384 == "sha384"

    packed512 = compress_zoez2(payload, "sha512")
    assert packed512[5] == 0x52
    restored512, alg512 = decompress_zoez2(packed512)
    assert restored512 == payload
    assert alg512 == "sha512"


def test_zoez2_rejects_single_flipped_bit_in_digest_or_stream() -> None:
    payload = b"Zoe Frontier OS bit-flip guard verification " * 30
    packed = bytearray(compress_zoez2(payload, "sha512"))

    corrupted_digest = bytearray(packed)
    corrupted_digest[25] ^= 0x01
    with pytest.raises(ValueError, match="integrity mismatch"):
        decompress_zoez2(bytes(corrupted_digest))

    corrupted_stream = bytearray(packed)
    corrupted_stream[-4] ^= 0x01
    with pytest.raises(ValueError, match="bit-flip|mismatch|corrupted"):
        decompress_zoez2(bytes(corrupted_stream))


def test_file_streaming_profile_and_live_benchmark(tmp_path: pathlib.Path) -> None:
    sample = tmp_path / "boot_manifest.bin"
    raw = b"ZOE-FRONTIER-OS-64BIT" * 10_000
    sample.write_bytes(raw)
    digest_file = ZoeDigestStream.hash_file(sample, "sha384")
    digest_mem = ZoeDigestStream("sha384").update(raw).hexdigest()
    assert constant_time_equal(digest_file.encode(), digest_mem.encode())

    profile = detect_cpu_crypto_profile()
    assert profile.arch
    assert profile.dispatch_hint

    bench = benchmark_algorithms(megabytes=4)
    assert [b.algorithm for b in bench] == ["SHA256", "SHA384", "SHA512"]
    assert all(b.mb_per_sec > 0.0 for b in bench)
