"""Create and verify a complete local Windows transfer archive (no network)."""
import hashlib
import json
import os
from pathlib import Path
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "transfer"
NAME = "IAST-Requirements-Translator-FULL-Windows-x64.zip"


def status(phase: str, **values: object) -> None:
    record = {"phase": phase, **values}
    (OUT / "packaging-status.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record), flush=True)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    final = OUT / NAME
    partial = OUT / (NAME + ".partial")
    if final.exists() or partial.exists():
        raise RuntimeError("Refusing to overwrite an existing transfer archive.")
    files, directories = [], []
    for parent, dirs, names in os.walk(ROOT):
        if Path(parent) == ROOT:
            dirs[:] = [name for name in dirs if name != "transfer"]
        for name in dirs:
            if (Path(parent) / name).is_symlink():
                raise RuntimeError("Review linked directories before packaging.")
        directories.append(Path(parent))
        for name in names:
            path = Path(parent) / name
            if path.is_symlink() and not path.resolve(strict=True).is_relative_to(ROOT):
                raise RuntimeError("Linked file points outside the project.")
            files.append(path)
    files.sort()
    total = sum(p.stat().st_size for p in files)
    status("writing", files=len(files), source_bytes=total)
    started = time.monotonic()
    copied = 0
    last_report = started
    manifest = []
    with zipfile.ZipFile(partial, "x", allowZip64=True) as archive:
        for directory in directories:
            name = "Requirements_Translator/" + directory.relative_to(ROOT).as_posix().strip(".")
            archive.writestr(name.rstrip("/") + "/", b"")
        for path in files:
            relative = path.relative_to(ROOT).as_posix()
            info = zipfile.ZipInfo.from_file(path, "Requirements_Translator/" + relative)
            # Large weights/build archives are costly to recompress for little gain.
            info.compress_type = zipfile.ZIP_STORED if info.file_size >= 16 * 1024**2 else zipfile.ZIP_DEFLATED
            digest = hashlib.sha256()
            size = 0
            with path.open("rb") as source, archive.open(info, "w", force_zip64=True) as target:
                while block := source.read(4 * 1024**2):
                    target.write(block)
                    digest.update(block)
                    size += len(block)
            entry = {"path": relative, "size": size, "sha256": digest.hexdigest()}
            if path.is_symlink():
                entry["original_link"] = os.readlink(path)
                entry["packaged_as"] = "regular file containing exact target bytes"
            manifest.append(entry)
            copied += size
            if time.monotonic() - last_report >= 20:
                status("writing", completed_files=len(manifest), total_files=len(files), copied_bytes=copied, source_bytes=total)
                last_report = time.monotonic()
        archive.writestr("Requirements_Translator/TRANSFER_MANIFEST.json", json.dumps({
            "schema_version": 1, "files": manifest, "excluded": ["transfer/ (packaging output)"]
        }, indent=2))
    status("verifying_crc", archive_bytes=partial.stat().st_size)
    with zipfile.ZipFile(partial) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError("ZIP CRC verification failed: " + bad)
        if len([i for i in archive.infolist() if not i.is_dir()]) != len(files) + 1:
            raise RuntimeError("Archive file count mismatch.")
    status("hashing_archive", archive_bytes=partial.stat().st_size)
    digest = hashlib.sha256()
    with partial.open("rb") as handle:
        while block := handle.read(8 * 1024**2):
            digest.update(block)
    partial.rename(final)
    checksum = digest.hexdigest()
    (OUT / (NAME + ".sha256")).write_text(checksum + "  " + NAME + "\n", encoding="ascii")
    status("complete", archive=str(final), archive_bytes=final.stat().st_size,
           source_bytes=copied, file_count=len(files), crc_verified=True,
           sha256=checksum, elapsed_seconds=round(time.monotonic() - started, 1))


if __name__ == "__main__":
    main()
