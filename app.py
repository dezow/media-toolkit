"""MediaKit — local media manipulation backend (FastAPI + FFmpeg + yt-dlp + Pillow)."""
import asyncio
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Optional

import aiofiles
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE = Path(__file__).parent
UPLOADS = BASE / "workspace" / "uploads"
OUTPUT = BASE / "workspace" / "output"
UPLOADS.mkdir(parents=True, exist_ok=True)
OUTPUT.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="MediaKit")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


# ── Resolve external tool paths ───────────────────────────────────────────────
# static-ffmpeg downloads a self-contained ffmpeg+ffprobe on first run.
# yt-dlp is in the venv Scripts directory.

import static_ffmpeg
static_ffmpeg.add_paths()  # adds ffmpeg + ffprobe to PATH for this process

FFMPEG_BIN  = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "ffprobe"
# yt-dlp may not have a .exe on Windows — invoke as `python -m yt_dlp` instead
YTDLP_CMD   = [sys.executable, "-m", "yt_dlp"]

print(f"  ffmpeg  → {FFMPEG_BIN}")
print(f"  ffprobe → {FFPROBE_BIN}")
print(f"  yt-dlp  → {sys.executable} -m yt_dlp")


# ── Helpers ───────────────────────────────────────────────────────────────────

def new_id() -> str:
    return uuid.uuid4().hex[:12]


def ffmpeg(*args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    cmd = [FFMPEG_BIN, "-y", *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-2000:])
    return result


def probe(path: Path) -> dict:
    result = subprocess.run(
        [FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def duration_of(path: Path) -> float:
    data = probe(path)
    return float(data["format"].get("duration", 0))


def cleanup_old_files():
    """Remove files older than 1 hour from uploads and output."""
    import time
    cutoff = time.time() - 3600
    for folder in [UPLOADS, OUTPUT]:
        for f in folder.iterdir():
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)


# ── Root ──────────────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return FileResponse(BASE / "static" / "index.html")


# ── Upload ────────────────────────────────────────────────────────────────────

@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    cleanup_old_files()
    ext = Path(file.filename).suffix.lower()
    file_id = new_id()
    dest = UPLOADS / f"{file_id}{ext}"
    async with aiofiles.open(dest, "wb") as f:
        content = await file.read()
        await f.write(content)

    # Detect media type
    image_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif"}
    audio_exts = {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".opus"}
    video_exts = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".ts", ".m4v"}
    if ext in image_exts:
        media_type = "image"
        img = Image.open(dest)
        extra = {"width": img.width, "height": img.height, "mode": img.mode}
    elif ext in audio_exts:
        media_type = "audio"
        extra = {"duration": duration_of(dest)}
    elif ext in video_exts:
        media_type = "video"
        info = probe(dest)
        vstream = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
        extra = {
            "duration": float(info["format"].get("duration", 0)),
            "width": vstream.get("width", 0),
            "height": vstream.get("height", 0),
        }
    else:
        media_type = "unknown"
        extra = {}

    return {"id": file_id, "filename": file.filename, "ext": ext, "type": media_type, **extra}


# ── Download processed file ───────────────────────────────────────────────────

@app.get("/api/download/{file_id}")
async def download(file_id: str):
    matches = list(OUTPUT.glob(f"{file_id}*"))
    if not matches:
        raise HTTPException(404, "File not found")
    path = matches[0]
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


# ── IMAGE ─────────────────────────────────────────────────────────────────────

@app.post("/api/image/process")
async def image_process(
    file_id: str = Form(...),
    src_ext: str = Form(...),
    out_format: str = Form("png"),
    quality: int = Form(90),
    # crop
    crop: str = Form(""),          # "x,y,w,h" in pixels, empty = no crop
    # resize
    resize_w: int = Form(0),
    resize_h: int = Form(0),
    # transform
    rotate: int = Form(0),         # 0, 90, 180, 270
    flip_h: bool = Form(False),
    flip_v: bool = Form(False),
):
    src = UPLOADS / f"{file_id}{src_ext}"
    if not src.exists():
        raise HTTPException(404, "Source file not found")

    img = Image.open(src)

    # Convert RGBA → RGB for JPG output
    if out_format.lower() in ("jpg", "jpeg") and img.mode in ("RGBA", "P"):
        img = img.convert("RGB")

    if crop:
        parts = [int(v) for v in crop.split(",")]
        x, y, w, h = parts
        img = img.crop((x, y, x + w, y + h))

    if resize_w > 0 and resize_h > 0:
        img = img.resize((resize_w, resize_h), Image.LANCZOS)
    elif resize_w > 0:
        ratio = resize_w / img.width
        img = img.resize((resize_w, int(img.height * ratio)), Image.LANCZOS)
    elif resize_h > 0:
        ratio = resize_h / img.height
        img = img.resize((int(img.width * ratio), resize_h), Image.LANCZOS)

    rotation_map = {90: Image.ROTATE_90, 180: Image.ROTATE_180, 270: Image.ROTATE_270}
    if rotate in rotation_map:
        img = img.transpose(rotation_map[rotate])
    if flip_h:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    if flip_v:
        img = img.transpose(Image.FLIP_TOP_BOTTOM)

    out_id = new_id()
    ext_map = {"jpg": ".jpg", "jpeg": ".jpg", "png": ".png", "webp": ".webp", "bmp": ".bmp", "gif": ".gif"}
    out_ext = ext_map.get(out_format.lower(), ".png")
    out_path = OUTPUT / f"{out_id}{out_ext}"

    save_kwargs = {}
    if out_format.lower() in ("jpg", "jpeg"):
        save_kwargs["quality"] = quality
    elif out_format.lower() == "webp":
        save_kwargs["quality"] = quality

    img.save(out_path, **save_kwargs)
    return {"out_id": out_id, "filename": out_path.name, "width": img.width, "height": img.height}


# ── AUDIO ─────────────────────────────────────────────────────────────────────

@app.post("/api/audio/extract")
async def audio_extract(file_id: str = Form(...), src_ext: str = Form(...), out_format: str = Form("wav")):
    src = UPLOADS / f"{file_id}{src_ext}"
    if not src.exists():
        raise HTTPException(404, "Source file not found")
    out_id = new_id()
    out_path = OUTPUT / f"{out_id}.{out_format}"
    ffmpeg("-i", str(src), "-vn", "-acodec", "copy" if out_format == "aac" else f"pcm_s16le" if out_format == "wav" else out_format, str(out_path))
    return {"out_id": out_id, "filename": out_path.name, "duration": duration_of(out_path)}


@app.post("/api/audio/trim")
async def audio_trim(
    file_id: str = Form(...),
    src_ext: str = Form(...),
    start: float = Form(0.0),
    end: float = Form(-1.0),
    out_format: str = Form(""),
):
    src = UPLOADS / f"{file_id}{src_ext}"
    if not src.exists():
        raise HTTPException(404, "Source file not found")

    out_ext = f".{out_format}" if out_format else src_ext
    out_id = new_id()
    out_path = OUTPUT / f"{out_id}{out_ext}"

    args = ["-i", str(src), "-ss", str(start)]
    if end > 0:
        args += ["-to", str(end)]
    args += ["-acodec", "copy" if out_ext == src_ext else "libmp3lame", str(out_path)]
    try:
        ffmpeg(*args)
    except RuntimeError:
        # fallback: re-encode
        args2 = ["-i", str(src), "-ss", str(start)]
        if end > 0:
            args2 += ["-to", str(end)]
        args2 += [str(out_path)]
        ffmpeg(*args2)
    return {"out_id": out_id, "filename": out_path.name, "duration": duration_of(out_path)}


@app.post("/api/audio/convert")
async def audio_convert(
    file_id: str = Form(...),
    src_ext: str = Form(...),
    out_format: str = Form("mp3"),
    bitrate: str = Form("192k"),
    gain_db: float = Form(0.0),
):
    src = UPLOADS / f"{file_id}{src_ext}"
    if not src.exists():
        raise HTTPException(404, "Source file not found")
    out_id = new_id()
    out_path = OUTPUT / f"{out_id}.{out_format}"
    args = ["-i", str(src)]
    if gain_db != 0.0:
        args += ["-af", f"volume={gain_db}dB"]
    if out_format == "mp3":
        args += ["-b:a", bitrate]
    elif out_format == "flac":
        args += ["-compression_level", "8"]
    args.append(str(out_path))
    ffmpeg(*args)
    return {"out_id": out_id, "filename": out_path.name, "duration": duration_of(out_path)}


# ── VIDEO — download ──────────────────────────────────────────────────────────

@app.post("/api/video/formats")
async def video_formats(url: str = Form(...)):
    result = subprocess.run(
        [*YTDLP_CMD, "--dump-json", "--no-download", url],
        capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        raise HTTPException(400, f"yt-dlp error: {result.stderr[:500]}")
    info = json.loads(result.stdout)
    formats = []
    seen = set()
    for f in info.get("formats", []):
        label = f.get("format_note") or f.get("resolution") or f.get("format_id", "")
        ext = f.get("ext", "mp4")
        vcodec = f.get("vcodec", "none")
        acodec = f.get("acodec", "none")
        if label in seen:
            continue
        seen.add(label)
        formats.append({
            "id": f["format_id"],
            "label": label,
            "ext": ext,
            "has_video": vcodec != "none",
            "has_audio": acodec != "none",
            "filesize": f.get("filesize") or f.get("filesize_approx"),
        })
    return {"title": info.get("title", ""), "thumbnail": info.get("thumbnail", ""), "formats": formats}


@app.post("/api/video/download")
async def video_download(url: str = Form(...), format_id: str = Form("bestvideo+bestaudio/best")):
    out_id = new_id()
    out_template = str(UPLOADS / f"{out_id}.%(ext)s")
    result = subprocess.run(
        [*YTDLP_CMD, "-f", format_id, "--merge-output-format", "mp4", "-o", out_template, url],
        capture_output=True, text=True, timeout=300
    )
    if result.returncode != 0:
        raise HTTPException(400, f"yt-dlp error: {result.stderr[-1000:]}")
    matches = list(UPLOADS.glob(f"{out_id}.*"))
    if not matches:
        raise HTTPException(500, "Download succeeded but file not found")
    path = matches[0]
    info = probe(path)
    vstream = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    return {
        "id": out_id,
        "filename": path.name,
        "ext": path.suffix,
        "type": "video",
        "duration": float(info["format"].get("duration", 0)),
        "width": vstream.get("width", 0),
        "height": vstream.get("height", 0),
    }


# ── VIDEO — process ───────────────────────────────────────────────────────────

@app.post("/api/video/process")
async def video_process(
    file_id: str = Form(...),
    src_ext: str = Form(...),
    out_format: str = Form("mp4"),
    # trim
    trim_start: float = Form(0.0),
    trim_end: float = Form(-1.0),
    # crop (pixels on original)
    crop: str = Form(""),        # "x,y,w,h"
    # scale
    scale_w: int = Form(0),
    scale_h: int = Form(0),
    # quality
    crf: int = Form(23),
):
    src = UPLOADS / f"{file_id}{src_ext}"
    if not src.exists():
        raise HTTPException(404, "Source file not found")

    out_id = new_id()
    out_path = OUTPUT / f"{out_id}.{out_format}"

    args = ["-i", str(src)]

    if trim_start > 0:
        args = ["-ss", str(trim_start)] + args
    if trim_end > 0:
        args += ["-to", str(trim_end - trim_start) if trim_start > 0 else str(trim_end)]

    filters = []
    if crop:
        x, y, w, h = [int(v) for v in crop.split(",")]
        filters.append(f"crop={w}:{h}:{x}:{y}")
    if scale_w > 0 and scale_h > 0:
        filters.append(f"scale={scale_w}:{scale_h}")
    elif scale_w > 0:
        filters.append(f"scale={scale_w}:-2")
    elif scale_h > 0:
        filters.append(f"scale=-2:{scale_h}")

    if filters:
        args += ["-vf", ",".join(filters)]

    if out_format == "gif":
        args += ["-loop", "0"]
    else:
        args += ["-crf", str(crf), "-preset", "fast", "-movflags", "+faststart"]

    args.append(str(out_path))
    ffmpeg(*args, timeout=600)

    info = probe(out_path)
    vstream = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    return {
        "out_id": out_id,
        "filename": out_path.name,
        "duration": float(info["format"].get("duration", 0)),
        "width": vstream.get("width", 0),
        "height": vstream.get("height", 0),
    }


@app.post("/api/video/extract-audio")
async def video_extract_audio(
    file_id: str = Form(...),
    src_ext: str = Form(...),
    out_format: str = Form("mp3"),
    bitrate: str = Form("192k"),
):
    src = UPLOADS / f"{file_id}{src_ext}"
    if not src.exists():
        raise HTTPException(404, "Source file not found")
    out_id = new_id()
    out_path = OUTPUT / f"{out_id}.{out_format}"
    args = ["-i", str(src), "-vn"]
    if out_format == "mp3":
        args += ["-b:a", bitrate]
    elif out_format == "wav":
        args += ["-acodec", "pcm_s16le"]
    args.append(str(out_path))
    ffmpeg(*args)
    return {"out_id": out_id, "filename": out_path.name, "duration": duration_of(out_path)}


# ── Serve uploaded file for in-browser preview (Range-request aware) ─────────

@app.get("/api/preview/{file_id}")
async def preview(file_id: str, request: Request):
    matches = list(UPLOADS.glob(f"{file_id}.*"))
    if not matches:
        raise HTTPException(404, "File not found")
    path = matches[0]
    file_size = path.stat().st_size
    media_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    range_header = request.headers.get("range")

    if range_header:
        m = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else file_size - 1
            end = min(end, file_size - 1)
            chunk = end - start + 1

            def _iter():
                with open(path, "rb") as f:
                    f.seek(start)
                    remaining = chunk
                    while remaining > 0:
                        data = f.read(min(65536, remaining))
                        if not data:
                            break
                        remaining -= len(data)
                        yield data

            headers = {
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk),
            }
            return StreamingResponse(_iter(), status_code=206, headers=headers, media_type=media_type)

    return FileResponse(path, media_type=media_type, headers={"Accept-Ranges": "bytes"})


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    print("MediaKit running at http://localhost:7842")
    uvicorn.run("app:app", host="0.0.0.0", port=7842, reload=False)
