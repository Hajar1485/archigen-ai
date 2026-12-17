"""Fetch selected members of the official CubiCasa5K ZIP via HTTP byte ranges."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path, PurePosixPath
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile
from zlib import crc32

URL = "https://zenodo.org/api/records/2613548/files/cubicasa5k.zip/content"
SIZE = 5_469_495_706
MAX_READ = 32 * 1024 * 1024


class RemoteZip(io.RawIOBase):
    def __init__(self):
        self.position = 0
        self.start = 0
        self.buffer = b""

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = (0, self.position, SIZE)[whence] + offset
        if self.position < 0:
            raise ValueError("Negative ZIP offset")
        return self.position

    def read(self, size=-1):
        start = self.position
        size = max(0, min(SIZE-start, size if size >= 0 else SIZE))
        if not size:
            return b""
        stop = start + size
        if not (self.start <= start and stop <= self.start+len(self.buffer)):
            end = min(SIZE, start + max(32*1024, size))
            if end-start > MAX_READ:
                raise ValueError("ZIP member or directory exceeds the range budget")
            expected = f"bytes {start}-{end-1}/{SIZE}"
            # Include the range in the URL to prevent shared caches from serving a different range.
            request = Request(f"{URL}?archigen_range={start}-{end-1}",
                              headers={"Range": f"bytes={start}-{end-1}", "Accept-Encoding": "identity"})
            for attempt in range(3):
                try:
                    with urlopen(request, timeout=30) as response:
                        if response.status != 206 or response.headers.get("Content-Range") != expected:
                            raise ValueError("Archive server did not honor the requested byte range")
                        self.buffer = response.read(end-start+1)
                    if len(self.buffer) != end-start:
                        raise OSError("Truncated archive range")
                    break
                except HTTPError as exc:
                    if exc.code != 429 or attempt == 2:
                        raise
                    retry_after = exc.headers.get("Retry-After", "")
                    delay = int(retry_after) if retry_after.isdecimal() else 15 * (attempt + 1)
                    if delay > 60:
                        raise
                    time.sleep(delay)
                except (URLError, OSError):
                    if attempt == 2:
                        raise
                    time.sleep(1+attempt)
            self.start = start
        self.position = stop
        return self.buffer[start-self.start:stop-self.start]


def extract(output, limit, expected_samples=None, selection=None, *, annotations_only=False,
            workers=1, split="val", local_archive=None):
    def open_archive():
        return ZipFile(local_archive if local_archive is not None else RemoteZip())

    with open_archive() as archive:
        members = set(archive.namelist())
        roots = [PurePosixPath(name).parent for name in members
                 if PurePosixPath(name).name == "val.txt"]
        prefix, = [path for path in roots if all(str(path / f"{split}.txt") in members
                                                 for split in ("train", "val", "test"))]
        split_data = {split: archive.read(str(prefix / f"{split}.txt"))
                      for split in ("train", "val", "test")}
        official = [line.strip().strip("/") for line in split_data[split].decode("utf-8-sig").splitlines()
                    if line.strip()]
        names = official[:limit] if selection is None else selection
        if len(set(names)) != len(names) or not set(names) <= set(official):
            raise ValueError(f"Requested sample IDs must be unique official {split} IDs")
        if expected_samples is not None and names != expected_samples:
            raise ValueError("The requested selection does not match the exported experiment cohort")
        output.mkdir(parents=True, exist_ok=True)
        for split, data in split_data.items():
            (output / f"{split}.txt").write_bytes(data)
        def extract_members(reader, batch):
            for name in batch:
                sample = PurePosixPath(name)
                if not sample.parts or sample.is_absolute() or ".." in sample.parts or "\\" in name or ":" in name:
                    raise ValueError(f"Invalid sample path: {name!r}")
                target = output.joinpath(*sample.parts)
                target.mkdir(parents=True, exist_ok=True)
                second_floor = str(prefix / sample / "F2_scaled.png") in members
                if annotations_only and second_floor:
                    (target / "F2.present").touch()
                files = ["model.svg"]
                if not annotations_only:
                    files += ["F1_scaled.png"] + (["F2_scaled.png"] if second_floor else [])
                for file in files:
                    path = target / file
                    info = reader.getinfo(str(prefix / sample / file))
                    if path.is_file() and path.stat().st_size == info.file_size:
                        if crc32(path.read_bytes()) == info.CRC:
                            continue
                    if info.file_size > MAX_READ:
                        raise ValueError(f"Unexpected member size: {info.filename}")
                    path.write_bytes(reader.read(info))  # zipfile checks member CRC
                print(name, flush=True)

        if workers == 1:
            extract_members(archive, names)
        else:
            def extract_batch(batch):
                with open_archive() as reader:
                    extract_members(reader, batch)

            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(extract_batch, (names[i::workers] for i in range(workers))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--cohort", type=Path, help="Expected benchmark sample.json")
    parser.add_argument("--selection", type=Path, help="An explicit official sample.json")
    parser.add_argument("--split", choices=("train", "val", "test"), default="val")
    parser.add_argument("--archive", type=Path, help="Reuse an existing local official ZIP")
    parser.add_argument("--annotations-only", action="store_true", help="Fetch SVG and second-floor presence only")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    if not 1 <= args.limit <= 400:
        parser.error("--limit must be in [1, 400]")
    samples = json.loads(args.cohort.read_bytes())["samples"] if args.cohort else None
    selection = json.loads(args.selection.read_bytes()) if args.selection else None
    if selection is not None and selection["split"] != args.split:
        parser.error("The selection split must match --split")
    extract(args.output, args.limit, samples, selection and selection["samples"],
            annotations_only=args.annotations_only, workers=args.workers,
            split=args.split, local_archive=args.archive)
