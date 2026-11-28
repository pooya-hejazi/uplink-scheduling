"""Verify the published subset against the frozen computational audit records."""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CERTIFICATE_MANIFEST = "CERTIFICATE_SHA256SUMS"
CERTIFICATE_DIGEST = "9275b98ba753892404a4be0005d46bc8962a643cbb36084b06b2a9a28e4440d6"
CERTIFICATE_JSON = "Gate_4_Audit_Certificate.json"
EVIDENCE_MANIFEST = "EVIDENCE_SHA256SUMS"
OMITTED_EVIDENCE = {
    "README.md",
    "issue.py",
    "results/build.log",
    "results/environment_setup.log",
    "results/exact_small.log",
    "results/fixtures.log",
    "results/hardware.log",
    "results/negative_controls.log",
    "results/package_check.log",
    "results/primary_reconstruction.svg",
    "results/receipts.log",
    "results/renew_ranges.log",
    "results/sample_dp.log",
    "results/statistics.log",
}


def check_file(name, expected_digest):
    path = ROOT / name
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected_digest:
        raise ValueError(f"SHA-256 mismatch for {name}")


def read_manifest(name):
    records = {}
    for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            raise ValueError(f"Malformed record in {name}")
        digest, filename = match.groups()
        if filename in records:
            raise ValueError(f"Duplicate record in {name}: {filename}")
        records[filename] = digest
    return records


def main():
    check_file(CERTIFICATE_MANIFEST, CERTIFICATE_DIGEST)
    certificate_files = read_manifest(CERTIFICATE_MANIFEST)
    for name in (CERTIFICATE_JSON, EVIDENCE_MANIFEST):
        check_file(name, certificate_files[name])

    certificate = json.loads((ROOT / CERTIFICATE_JSON).read_text(encoding="utf-8"))
    if certificate["evidence_sha256"] != certificate_files[EVIDENCE_MANIFEST]:
        raise ValueError("Certificate and manifest disagree on the evidence digest")
    evidence = read_manifest(EVIDENCE_MANIFEST)
    if len(evidence) != certificate["evidence_files"]:
        raise ValueError("Certificate and manifest disagree on the evidence count")
    if not OMITTED_EVIDENCE.issubset(evidence):
        raise ValueError("Unexpected list of omitted evidence records")
    for name, digest in evidence.items():
        if name not in OMITTED_EVIDENCE:
            check_file(name, digest)
    print(f"Verified the historical certificate JSON, both manifests and "
          f"{len(evidence) - len(OMITTED_EVIDENCE)} published evidence files. "
          f"Excluded {len(OMITTED_EVIDENCE)} historical evidence entries "
          "and the certificate Markdown rendering.")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("Usage: python verify_records.py")
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Verification failed: {error}")
