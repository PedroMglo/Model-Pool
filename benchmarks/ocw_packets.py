"""Audit video and audio packet identity across stream-copy segments."""

import json
import shutil
import subprocess
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

BASE = HERE.parent / "artifacts/benchmarks/v1/ocw"
VIDEO = "06236664b370ca2309aa5e74918a36a39512fad690ad9938d50b776217c02dcf"
CAPTIONS = "404eb34eff454f97932952f677ce4bec0457488616dc5548ed8be81f70210a9f"
SOURCE = "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016"


def probe(path, *args):
    return json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", *args, "-of", "json", str(path)]
        )
    )


def packets(path, track):
    info = probe(
        path,
        "-select_streams",
        track + ":0",
        "-show_packets",
        "-show_data_hash",
        "sha256",
        "-show_entries",
        "packet=pts_time,data_hash",
    )
    return [(float(p["pts_time"]), p["data_hash"]) for p in info["packets"]]


def inventory():
    verify()
    video = BASE / "lecture.mp4"
    require(
        digest(video) == VIDEO and digest(BASE / "captions.vtt") == CAPTIONS,
        "Source drift",
    )
    clips = sorted((BASE / "clips").glob("*.mp4"))
    require(len(clips) == 22, "Segments")
    entries = []
    for path in clips:
        meta = probe(
            path, "-show_entries", "stream=codec_name:format=start_time,duration"
        )
        require(
            [v["codec_name"] for v in meta["streams"]] == ["h264", "aac"],
            "Unexpected track",
        )
        duration = float(meta["format"]["duration"])
        require(0 < duration <= 300 and path.stat().st_size <= 16 * 1024**2, "Limits")
        entries.append(
            {
                "file": path.name,
                "sha256": digest(path),
                "start": float(meta["format"]["start_time"]),
                "duration": duration,
            }
        )
    totals = {}
    for track in ("a", "v"):
        reference = packets(video, track)
        position = 0
        for path, entry in zip(clips, entries, strict=True):
            part = packets(path, track)
            section = reference[position : position + len(part)]
            require(
                part and [x[1] for x in part] == [x[1] for x in section],
                "Packet mismatch",
            )
            offsets = [
                round(orig[0] - local[0] + entry["start"], 6)
                for orig, local in zip(section, part, strict=True)
            ]
            entry[track] = {
                "packets": len(part),
                "offset": min(offsets),
                "drift": max(offsets) - min(offsets),
            }
            position += len(part)
        require(position == len(reference), "Lost packets")
        totals[track] = position
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "tools": {k: digest(Path(shutil.which(k))) for k in ("ffmpeg", "ffprobe")},
        "video": "https://archive.org/download/MIT6.0001F16/MIT6_0001F16_Lecture_01_300k.mp4",
        "captions": SOURCE + "/a746f6bc380f5e6d807ffff5f56cd877_nykOeWgQcHM.vtt",
        "license": "CC BY-NC-SA 4.0, MIT OpenCourseWare. 6.0001 Fall 2016, Lecture 1, Ana Bell.",
        "original": VIDEO,
        "reference": CAPTIONS,
        "duration": float(
            probe(video, "-show_entries", "format=duration")["format"]["duration"]
        ),
        "command": "ffmpeg -v error -nostdin -n -i lecture.mp4 -map 0:v:0 -map 0:a:0 -map_metadata -1 -map_chapters -1 -sn -dn -c copy -f segment -segment_time 120 -reset_timestamps 1 clips/%03d.mp4",
        "totals": totals,
        "clips": entries,
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
