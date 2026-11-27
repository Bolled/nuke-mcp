"""Premiere -> Nuke / After Effects shot setup.

In Premiere: put the VFX shots on their own video track and use
File > Export > Final Cut Pro XML. Then either

  * in Nuke:  Pipeline > Import shots from Premiere XML...
  * from a shell:
        python premiere_shots.py sequence.xml P:/projects/2026_CLIENT --track 2 --handles 8

For every clip on the chosen track this creates

  <project>/01_input/plates/SH010/                      (empty, for copied plates)
  <project>/03_work/nuke/SH010/<PROJ>_SH010_comp_v001.nk  Read (cut + handles) -> Write
  <project>/04_render/comp/SH010/                       Write target
  <project>/03_work/shots.json                          list of shots for After Effects

Shots start at frame 1001 (head handles included). Source media is not copied,
the Read points at the original file. Pure Python 3.7+, no Nuke needed except
for the menu.
"""

from __future__ import print_function

import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

try:  # Python 3
    from urllib.parse import unquote, urlparse
except ImportError:  # pragma: no cover
    from urllib import unquote
    from urlparse import urlparse

START_FRAME = 1001
HANDLES = 8
SHOT_STEP = 10
SEQ_EXTS = (".exr", ".dpx", ".tif", ".tiff", ".png", ".jpg", ".jpeg", ".tga", ".cin")
# Delivery / camera formats Nuke reads badly: transcoded to ProRes 422 HQ .mov on import
TRANSCODE_EXTS = (".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts", ".3gp", ".wmv", ".flv")
SHARED_FFMPEG = "P:/_pipeline/tools/ffmpeg/bin/ffmpeg.exe"


def find_ffmpeg():
    """Shared copy on P: first, then PATH."""
    import shutil
    root = os.environ.get("PIPE_ROOT", "P:/").replace("\\", "/").rstrip("/")
    for cand in (root + "/_pipeline/tools/ffmpeg/bin/ffmpeg.exe", SHARED_FFMPEG):
        if os.path.isfile(cand):
            return cand
    return shutil.which("ffmpeg")


def _fps_arg(fps):
    for nominal in (24, 30, 48, 60, 120):
        if abs(fps - nominal * 1000.0 / 1001.0) < 0.01:
            return "%d000/1001" % nominal
    return ("%.3f" % fps).rstrip("0").rstrip(".")


def transcode_shot(shot, out_path, ffmpeg):
    """Cut [src_first, src_last] of a movie to ProRes 422 HQ. Raises on failure."""
    import subprocess
    fps = shot["fps"]
    start = (shot["src_first"] - shot["file_first"]) / float(fps)
    frames = shot["src_last"] - shot["src_first"] + 1
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
           "-ss", "%.6f" % start, "-i", shot["source"],
           "-map", "0:v:0", "-an", "-frames:v", str(frames),
           "-r", _fps_arg(fps),
           "-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0",
           "-pix_fmt", "yuv422p10le", out_path]
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000          # no console window
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    _, err = p.communicate()
    if p.returncode != 0 or not os.path.isfile(out_path):
        raise RuntimeError("ffmpeg failed: %s" % err.decode("utf-8", "replace")[-400:])
    return frames


# ---------------------------------------------------------------- XML parsing
def _rate(el):
    """Frames per second from a <rate> element (handles NTSC 29.97 etc.)."""
    if el is None:
        return None
    tb = el.findtext("timebase")
    if not tb:
        return None
    fps = float(tb)
    if (el.findtext("ntsc") or "").strip().upper() == "TRUE":
        fps = round(fps * 1000.0 / 1001.0, 3)
    return fps


def _int(text, default=None):
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return default


def url_to_path(url):
    """file://localhost/C%3a/footage/A001.mov -> C:/footage/A001.mov"""
    if not url:
        return None
    p = urlparse(url)
    path = unquote(p.path if p.scheme else url)
    if p.netloc and p.netloc.lower() not in ("", "localhost"):
        path = "//" + p.netloc + path                # UNC: //server/share/...
    if re.match(r"^/[A-Za-z]:", path):
        path = path[1:]                              # /C:/x -> C:/x
    return path.replace("\\", "/")


def _seq_pattern(path):
    """A001.0123.exr -> (A001.%04d.exr, 123) for image sequences, else (path, None)."""
    base, ext = os.path.splitext(path)
    if ext.lower() not in SEQ_EXTS:
        return path, None
    m = re.search(r"(\d+)$", base)
    if not m:
        return path, None
    digits = m.group(1)
    return "%s%%0%dd%s" % (base[: m.start()], len(digits), ext), int(digits)


def parse_xml(xml_path):
    """Return {'name', 'fps', 'width', 'height', 'tracks': [[clip, ...], ...]} (tracks from V1 up)."""
    tree = ET.parse(xml_path)
    root = tree.getroot()
    seq = root.find(".//sequence") if root.tag != "sequence" else root
    if seq is None:
        raise ValueError("No <sequence> in %s - export File > Export > Final Cut Pro XML" % xml_path)

    seq_fps = _rate(seq.find("rate")) or 24.0
    fmt = seq.find("media/video/format/samplecharacteristics")
    seq_w = _int(fmt.findtext("width"), 1920) if fmt is not None else 1920
    seq_h = _int(fmt.findtext("height"), 1080) if fmt is not None else 1080

    files = {}                                       # file id -> info (later refs have only the id)
    for f in root.iter("file"):
        fid = f.get("id")
        url = f.findtext("pathurl")
        if fid and url and fid not in files:
            sc = f.find("media/video/samplecharacteristics")
            tc = f.find("timecode")
            files[fid] = {
                "path": url_to_path(url),
                "fps": _rate(f.find("rate")),
                "width": _int(sc.findtext("width")) if sc is not None else None,
                "height": _int(sc.findtext("height")) if sc is not None else None,
                "duration": _int(f.findtext("duration")),
                "tc_frame": _int(tc.findtext("frame")) if tc is not None else None,
            }

    tracks = []
    for track in seq.findall("media/video/track"):
        clips = []
        prev_end = 0
        for ci in track.findall("clipitem"):
            if (ci.findtext("enabled") or "TRUE").strip().upper() == "FALSE":
                continue
            if ci.find("sequence") is not None:      # nested sequence: skip
                continue
            fel = ci.find("file")
            info = files.get(fel.get("id")) if fel is not None else None
            if not info or not info.get("path"):
                continue
            start, end = _int(ci.findtext("start"), -1), _int(ci.findtext("end"), -1)
            src_in, src_out = _int(ci.findtext("in"), 0), _int(ci.findtext("out"), 0)
            if start < 0:                            # cut into a transition
                start = prev_end
            if end < 0:
                end = start + (src_out - src_in)
            prev_end = end
            if src_out <= src_in:
                continue
            clips.append({
                "name": ci.findtext("name") or os.path.basename(info["path"]),
                "rec_in": start, "rec_out": end,     # timeline frames, out exclusive
                "src_in": src_in, "src_out": src_out,  # 0-based source frames, out exclusive
                "file": info,
            })
        tracks.append(clips)
    return {"name": seq.findtext("name") or "sequence", "fps": seq_fps,
            "width": seq_w, "height": seq_h, "tracks": tracks}


# ---------------------------------------------------------------- shots
def make_shots(seq, track=None, handles=HANDLES, start=START_FRAME, step=SHOT_STEP):
    """Turn clips into shots. track: 1-based video track number, None = topmost track with clips."""
    tracks = seq["tracks"]
    if not any(tracks):
        raise ValueError("The sequence has no usable video clips")
    if track is None:
        track = max(i + 1 for i, t in enumerate(tracks) if t)
    if track < 1 or track > len(tracks) or not tracks[track - 1]:
        raise ValueError("Track V%d has no clips (tracks with clips: %s)" % (
            track, ", ".join("V%d" % (i + 1) for i, t in enumerate(tracks) if t)))
    clips = sorted(tracks[track - 1], key=lambda c: c["rec_in"])

    shots = []
    for i, c in enumerate(clips):
        f = c["file"]
        cut_len = c["src_out"] - c["src_in"]
        path, seq_first = _seq_pattern(f["path"])
        file_first = seq_first if seq_first is not None else 1     # Nuke numbers movies from 1
        first = file_first + c["src_in"] - handles                 # source frame at shot start
        last = file_first + c["src_out"] - 1 + handles
        clamp_head = max(0, file_first - first)
        if f.get("duration"):
            file_last = file_first + f["duration"] - 1
            clamp_tail = max(0, last - file_last)
        else:
            clamp_tail = 0
        shots.append({
            "shot": "SH%03d" % ((i + 1) * step),
            "clip": c["name"],
            "source": path,
            "source_file": f["path"],                 # real first file (for After Effects import)
            "file_first": file_first,                 # frame number of the first file / 1 for movies
            "is_sequence": seq_first is not None,
            "src_first": first + clamp_head,          # frames read from the file
            "src_last": last - clamp_tail,
            "handles": handles,
            "head_handles": handles - clamp_head,
            "tail_handles": handles - clamp_tail,
            "first": start + clamp_head,              # shot frame range (Nuke)
            "last": start + clamp_head + (last - clamp_tail - (first + clamp_head)),
            "cut_in": start + handles,
            "cut_out": start + handles + cut_len - 1,
            "fps": f.get("fps") or seq["fps"],
            "width": f.get("width") or seq["width"],
            "height": f.get("height") or seq["height"],
            "rec_in": c["rec_in"], "rec_out": c["rec_out"],
        })
    return shots


# ---------------------------------------------------------------- writing
def _nk_escape(s):
    return s.replace("\\", "/").replace('"', '\\"')


def nk_text(shot, proj, nk_path, render_dir):
    w, h, fps = shot["width"], shot["height"], shot["fps"]
    name = "%s_%s" % (proj, shot["shot"])
    write_file = "%s/%s_comp_v001.####.exr" % (render_dir, name)
    return """#! nuke
version 13.0 v1
Root {
 inputs 0
 name "%(nk)s"
 frame %(first)d
 first_frame %(first)d
 last_frame %(last)d
 lock_range true
 fps %(fps)s
 format "%(w)d %(h)d 0 0 %(w)d %(h)d 1 %(fmt)s"
 label "%(clip)s  cut %(cut_in)d-%(cut_out)d  handles %(hh)d/%(th)d"
}
Read {
 inputs 0
 file "%(src)s"
 first %(src_first)d
 last %(src_last)d
 origfirst %(src_first)d
 origlast %(src_last)d
 frame_mode "start at"
 frame %(first)d
 origset true
 on_error black
 name PLATE
 label "%(clip)s\\ncut \\[%(cut_in)d-%(cut_out)d\\]"
 xpos 0
 ypos -150
}
Dot {
 name WORK_here
 label "comp goes here"
 xpos 34
 ypos 0
}
Write {
 file "%(write)s"
 file_type exr
 create_directories true
 first %(first)d
 last %(last)d
 use_limit true
 name WRITE_comp
 xpos 0
 ypos 150
}
Viewer {
 frame %(cut_in)d
 frame_range %(first)d-%(last)d
 name Viewer1
 xpos 0
 ypos 250
}
""" % {
        "nk": _nk_escape(nk_path), "first": shot["first"], "last": shot["last"],
        "fps": ("%g" % fps), "w": w, "h": h, "fmt": "%s_%dx%d" % (proj, w, h),
        "clip": _nk_escape(shot["clip"]), "cut_in": shot["cut_in"], "cut_out": shot["cut_out"],
        "hh": shot["head_handles"], "th": shot["tail_handles"],
        "src": _nk_escape(shot["source"]), "src_first": shot["src_first"],
        "src_last": shot["src_last"], "write": _nk_escape(write_file),
    }


def build_shots(xml_path, project_root, track=None, handles=HANDLES, start=START_FRAME,
                overwrite=False, transcode=True, progress=None):
    """Create shot folders, .nk files and shots.json. Returns the manifest dict.
    transcode: mp4/mkv/... sources are cut to ProRes .mov plates in 01_input/plates/SHxxx.
    progress: optional callback(index, total, text) -> False to cancel."""
    project_root = project_root.replace("\\", "/").rstrip("/")
    proj = os.path.basename(project_root)
    seq = parse_xml(xml_path)
    shots = make_shots(seq, track, handles, start)

    ffmpeg = find_ffmpeg() if transcode else None
    for idx, s in enumerate(shots):
        if progress is not None and progress(idx, len(shots), s["shot"]) is False:
            raise RuntimeError("Cancelled")
        work = "%s/03_work/nuke/%s" % (project_root, s["shot"])
        render = "%s/04_render/comp/%s" % (project_root, s["shot"])
        plates = "%s/01_input/plates/%s" % (project_root, s["shot"])
        for d in (work, render, plates):
            if not os.path.isdir(d):
                os.makedirs(d)

        s["plate_status"] = "original"
        ext = os.path.splitext(s["source"])[1].lower()
        if transcode and not s["is_sequence"] and ext in TRANSCODE_EXTS:
            mov = "%s/%s_%s_plate_v001.mov" % (plates, proj, s["shot"])
            if not ffmpeg:
                s["plate_status"] = "NOT transcoded: ffmpeg not found (put it in P:/_pipeline/tools/ffmpeg)"
            else:
                frames = s["src_last"] - s["src_first"] + 1
                if not (os.path.isfile(mov) and not overwrite):
                    transcode_shot(s, mov, ffmpeg)
                    s["plate_status"] = "transcoded to ProRes"
                else:
                    s["plate_status"] = "ProRes plate kept (already exists)"
                s["original_source"] = s["source"]
                s["original_src_range"] = [s["src_first"], s["src_last"]]
                s["source"] = s["source_file"] = mov
                s["file_first"] = 1
                s["src_first"], s["src_last"] = 1, frames
        nk = "%s/%s_%s_comp_v001.nk" % (work, proj, s["shot"])
        s["nk"] = nk
        s["render_dir"] = render
        if os.path.exists(nk) and not overwrite:
            s["nk_status"] = "kept (already exists)"
            continue
        with io.open(nk, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(nk_text(s, proj, nk, render))
        s["nk_status"] = "created"

    manifest = {"project": proj, "project_root": project_root, "sequence": seq["name"],
                "xml": xml_path.replace("\\", "/"), "start_frame": start, "handles": handles,
                "shots": shots}
    man_dir = "%s/03_work" % project_root
    if not os.path.isdir(man_dir):
        os.makedirs(man_dir)
    with io.open("%s/shots.json" % man_dir, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(manifest, indent=2, ensure_ascii=False))
    return manifest


# ---------------------------------------------------------------- Nuke UI
def import_from_premiere_ui():
    import nuke
    xml = nuke.getFilename("Premiere XML (File > Export > Final Cut Pro XML)", "*.xml")
    if not xml:
        return
    seq = parse_xml(xml)
    with_clips = ["V%d (%d clips)" % (i + 1, len(t)) for i, t in enumerate(seq["tracks"]) if t]
    if not with_clips:
        nuke.message("No usable video clips in this XML.")
        return
    guess = os.environ.get("PIPE_ROOT", "P:/").replace("\\", "/").rstrip("/") + "/projects/"
    xml_dir = os.path.dirname(xml).replace("\\", "/")
    m = re.search(r"^(.*/projects/[^/]+)", xml_dir)
    if m:
        guess = m.group(1)

    p = nuke.Panel("Import shots from Premiere")
    p.addFilenameSearch("Project folder", guess)
    p.addEnumerationPulldown("Track", " ".join(x.split(" ")[0] for x in reversed(with_clips)))
    p.addSingleLineInput("Handles", str(HANDLES))
    p.addSingleLineInput("Start frame", str(START_FRAME))
    p.addBooleanCheckBox("Transcode mp4/mkv/avi... to ProRes mov", True)
    p.addBooleanCheckBox("Overwrite existing .nk and plates", False)
    if not p.show():
        return
    project = p.value("Project folder").rstrip("/")
    track = int(p.value("Track").lstrip("V"))
    task = nuke.ProgressTask("Import shots from Premiere")

    def _progress(i, total, text):
        if task.isCancelled():
            return False
        task.setProgress(int(100.0 * i / max(total, 1)))
        task.setMessage("%s (%d/%d)" % (text, i + 1, total))
        return True

    try:
        man = build_shots(xml, project, track, int(p.value("Handles")), int(p.value("Start frame")),
                          p.value("Overwrite existing .nk and plates"),
                          p.value("Transcode mp4/mkv/avi... to ProRes mov"), _progress)
    finally:
        del task
    lines = ["%s  %s  %d-%d  -> %s, plate: %s" % (s["shot"], s["clip"], s["first"], s["last"],
                                                  s["nk_status"], s["plate_status"])
             for s in man["shots"]]
    first = man["shots"][0]
    msg = ("Created %d shots in %s\n\n%s\n\nshots.json for After Effects:\n%s/03_work/shots.json"
           "\n\nThe current script is not changed - every shot is its own .nk."
           "\nOpen %s now?" % (len(man["shots"]), project, "\n".join(lines), project, first["shot"]))
    if nuke.ask(msg):
        nuke.scriptOpen(first["nk"])


def register_menu():
    import nuke
    m = nuke.menu("Nuke").addMenu("Pipeline")
    m.addCommand("Import shots from Premiere XML...",
                 "import premiere_shots; premiere_shots.import_from_premiere_ui()")


# ---------------------------------------------------------------- CLI
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Premiere XML -> Nuke shots + shots.json")
    ap.add_argument("xml")
    ap.add_argument("project", help="project folder, e.g. P:/projects/2026_CLIENT")
    ap.add_argument("--track", type=int, help="video track number (default: topmost with clips)")
    ap.add_argument("--handles", type=int, default=HANDLES)
    ap.add_argument("--start", type=int, default=START_FRAME)
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--no-transcode", action="store_true", help="keep mp4/mkv sources as they are")
    a = ap.parse_args(argv)
    man = build_shots(a.xml, a.project, a.track, a.handles, a.start, a.overwrite,
                      not a.no_transcode)
    for s in man["shots"]:
        print("%s  %-24s %d-%d  %s  plate: %s" % (s["shot"], s["clip"], s["first"], s["last"],
                                                  s["nk_status"], s["plate_status"]))
    print("shots.json -> %s/03_work/shots.json" % man["project_root"])


if __name__ == "__main__":
    main()
