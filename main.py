from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import yt_dlp
import time
import asyncio

app = FastAPI(title="Subha Video Downloader API", version="1.0.0")

# Allow requests from Blogger and custom domains
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple in-memory concurrency limiter to protect Render Free Tier (512MB RAM)
MAX_CONCURRENT_EXTRACTIONS = 4
active_extractions = 0

class VideoRequest(BaseModel):
    url: str

@app.get("/")
def health_check():
    return {
        "status": "online",
        "service": "Subha Universal Video Downloader API",
        "active_jobs": active_extractions,
        "timestamp": int(time.time())
    }

def extract_video_info(url: str):
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "extract_flat": False,
        "geo_bypass": True,
        "nocheckcertificate": True,
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if "entries" in info and info["entries"]:
            info = info["entries"][0]

        formats_out = []
        seen_labels = set()

        for f in info.get("formats", []):
            direct_url = f.get("url")
            if not direct_url or direct_url.startswith("m3u8") or ".m3u8" in direct_url:
                continue

            ext = f.get("ext", "mp4")
            vcodec = f.get("vcodec", "none")
            acodec = f.get("acodec", "none")
            height = f.get("height")
            filesize = f.get("filesize") or f.get("filesize_approx") or 0
            size_mb = f"{round(filesize / (1024 * 1024), 1)} MB" if filesize > 0 else "HD Stream"

            # Video with audio (Progressive MP4/WebM)
            if vcodec != "none" and acodec != "none" and height:
                label = f"{height}p ({ext.upper()})"
                if label not in seen_labels:
                    seen_labels.add(label)
                    formats_out.append({
                        "type": "video",
                        "quality": f"{height}p",
                        "ext": ext.upper(),
                        "size": size_mb,
                        "url": direct_url,
                        "height": height
                    })

            # Audio only
            elif vcodec == "none" and acodec != "none":
                abr = int(f.get("abr") or 128)
                label = f"Audio {abr}kbps ({ext.upper()})"
                if label not in seen_labels and ext in ["m4a", "mp3", "webm", "ogg"]:
                    seen_labels.add(label)
                    formats_out.append({
                        "type": "audio",
                        "quality": f"{abr} kbps",
                        "ext": "MP3/M4A" if ext == "m4a" else ext.upper(),
                        "size": size_mb,
                        "url": direct_url,
                        "height": 0
                    })

        # Fallback if platform only exposes combined best url
        if not formats_out and info.get("url"):
            formats_out.append({
                "type": "video",
                "quality": "Best HD",
                "ext": info.get("ext", "MP4").upper(),
                "size": "Direct",
                "url": info.get("url"),
                "height": 720
            })

        # Sort videos highest resolution first, then audio
        videos = sorted([x for x in formats_out if x["type"] == "video"], key=lambda x: x["height"], reverse=True)
        audios = [x for x in formats_out if x["type"] == "audio"][:2]

        return {
            "title": info.get("title", "Downloaded Video"),
            "thumbnail": info.get("thumbnail", ""),
            "duration": info.get("duration_string") or "",
            "platform": info.get("extractor_key", "Web"),
            "formats": videos + audios
        }

@app.post("/api/extract")
async def get_video_links(req: VideoRequest):
    global active_extractions
    clean_url = req.url.strip()
    if not clean_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="INVALID_URL")

    if active_extractions >= MAX_CONCURRENT_EXTRACTIONS:
        raise HTTPException(status_code=429, detail="SERVER_BUSY")

    active_extractions += 1
    try:
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(None, extract_video_info, clean_url)
        if not data["formats"]:
            raise HTTPException(status_code=422, detail="NO_FORMATS_FOUND")
        return {"success": True, "data": data}
    except HTTPException:
        raise
    except Exception as e:
        err_msg = str(e).lower()
        if "429" in err_msg or "rate" in err_msg or "sign in" in err_msg or "blocked" in err_msg:
            raise HTTPException(status_code=429, detail="PLATFORM_RATE_LIMIT")
        raise HTTPException(status_code=400, detail="EXTRACTION_FAILED")
    finally:
        active_extractions = max(0, active_extractions - 1)
