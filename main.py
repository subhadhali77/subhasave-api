import os
import re
import json
import urllib.request
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import yt_dlp

app = FastAPI(title="SubhaSave HD API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ExtractRequest(BaseModel):
    url: str

def format_duration(seconds):
    if not seconds:
        return "HD"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

def extract_youtube_id(url):
    match = re.search(r"(?:v=|\/shorts\/|youtu\.be\/|\/embed\/)([0-9A-Za-z_-]{11})", url)
    return match.group(1) if match else None

def post_json_builtin(api_url, payload, timeout=12):
    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0"
        },
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))

def try_cobalt_fallback(video_url):
    cobalt_nodes = [
        "https://api.cobalt.tools/",
        "https://cobalt-api.kwiatekmiki.com/",
        "https://co.wuk.sh/"
    ]
    yt_id = extract_youtube_id(video_url)
    thumb = f"https://i.ytimg.com/vi/{yt_id}/hqdefault.jpg" if yt_id else ""

    for node in cobalt_nodes:
        try:
            data_vid = post_json_builtin(
                node,
                {"url": video_url, "videoQuality": "720", "filenameStyle": "basic"},
                timeout=12
            )
            vid_link = data_vid.get("url")

            if vid_link:
                formats = [{
                    "quality": "720p HD",
                    "ext": "MP4",
                    "type": "video",
                    "size": "Direct",
                    "url": vid_link
                }]

                try:
                    data_aud = post_json_builtin(
                        node,
                        {"url": video_url, "downloadMode": "audio", "audioFormat": "mp3"},
                        timeout=10
                    )
                    aud_link = data_aud.get("url")
                    if aud_link:
                        formats.append({
                            "quality": "128kbps",
                            "ext": "MP3",
                            "type": "audio",
                            "size": "Audio",
                            "url": aud_link
                        })
                except Exception:
                    pass

                return {
                    "success": True,
                    "data": {
                        "title": data_vid.get("filename", "YouTube HD Video").replace(".mp4", ""),
                        "thumbnail": thumb,
                        "duration": "HD",
                        "platform": "YouTube",
                        "formats": formats
                    }
                }
        except Exception:
            continue
    return None

@app.get("/")
def health_check():
    return {"status": "online", "engine": "SubhaSave HD v5"}

@app.post("/api/extract")
def extract_video(req: ExtractRequest):
    video_url = req.url.strip()
    if not video_url.startswith("http"):
        raise HTTPException(status_code=400, detail="Invalid URL")

    is_youtube = "youtube.com" in video_url or "youtu.be" in video_url

    if is_youtube:
        cobalt_result = try_cobalt_fallback(video_url)
        if cobalt_result:
            return cobalt_result

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "nocheckcertificate": True,
    }

    if os.path.exists("cookies.txt"):
        ydl_opts["cookiefile"] = "cookies.txt"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
            if not info:
                raise HTTPException(status_code=404, detail="Video not found")

            formats_out = []
            seen_qualities = set()

            for f in info.get("formats", []):
                vcodec = f.get("vcodec", "none")
                acodec = f.get("acodec", "none")
                url = f.get("url")
                ext = f.get("ext", "mp4")
                height = f.get("height")

                if url and vcodec != "none" and acodec != "none" and ext == "mp4":
                    q_label = f"{height}p" if height else "HD"
                    if q_label not in seen_qualities:
                        seen_qualities.add(q_label)
                        size_bytes = f.get("filesize") or f.get("filesize_approx")
                        size_str = f"{round(size_bytes / (1024 * 1024), 1)} MB" if size_bytes else "Fast"
                        formats_out.append({
                            "quality": q_label,
                            "ext": "MP4",
                            "type": "video",
                            "size": size_str,
                            "url": url
                        })

            if not formats_out and info.get("url"):
                formats_out.append({
                    "quality": "HD",
                    "ext": "MP4",
                    "type": "video",
                    "size": "Direct",
                    "url": info.get("url")
                })

            for f in reversed(info.get("formats", [])):
                vcodec = f.get("vcodec", "none")
                acodec = f.get("acodec", "none")
                url = f.get("url")
                if url and vcodec == "none" and acodec != "none":
                    size_bytes = f.get("filesize") or f.get("filesize_approx")
                    size_str = f"{round(size_bytes / (1024 * 1024), 1)} MB" if size_bytes else "Audio"
                    formats_out.append({
                        "quality": "128kbps",
                        "ext": "M4A/MP3",
                        "type": "audio",
                        "size": size_str,
                        "url": url
                    })
                    break

            return {
                "success": True,
                "data": {
                    "title": info.get("title", "Video"),
                    "thumbnail": info.get("thumbnail", ""),
                    "duration": format_duration(info.get("duration")),
                    "platform": info.get("extractor_key", "Video"),
                    "formats": formats_out
                }
            }

    except Exception as e:
        err_msg = str(e)
        if "429" in err_msg or "Too Many Requests" in err_msg:
            raise HTTPException(status_code=429, detail="RATE_LIMITED")
        raise HTTPException(status_code=400, detail=err_msg)
