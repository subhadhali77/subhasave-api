import os
import time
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

@app.get("/")
def health_check():
    return {"status": "online", "engine": "SubhaSave HD v2"}

@app.post("/api/extract")
def extract_video(req: ExtractRequest):
    video_url = req.url.strip()
    if not video_url.startswith("http"):
        raise HTTPException(status_code=400, detail="Invalid URL")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "nocheckcertificate": True,
        # YouTube IP block bypass using mobile client emulation
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "ios", "web"],
                "skip": ["hls", "dash"]
            }
        },
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
        }
    }

    # If cookies.txt exists in the repository, use it automatically
    if os.path.exists("cookies.txt"):
        ydl_opts["cookiefile"] = "cookies.txt"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
            if not info:
                raise HTTPException(status_code=404, detail="Video not found")

            formats_out = []
            seen_qualities = set()

            # Collect combined video+audio formats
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

            # Fallback single direct URL if no combined formats listed
            if not formats_out and info.get("url"):
                formats_out.append({
                    "quality": "HD",
                    "ext": "MP4",
                    "type": "video",
                    "size": "Direct",
                    "url": info.get("url")
                })

            # Collect best M4A/MP3 audio format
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
