import os
import re
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import yt_dlp

app = FastAPI()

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
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

@app.get("/")
def health_check():
    return {"status": "online", "service": "SubhaSave HD API"}

@app.post("/api/extract")
def extract_video(req: ExtractRequest):
    url = req.url.strip()
    if not url.startswith("http"):
        raise HTTPException(status_code=400, detail="Invalid URL")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "web", "tv_embedded"]
            }
        }
    }

    if os.path.exists("cookies.txt"):
        ydl_opts["cookiefile"] = "cookies.txt"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats_out = []
            seen_qualities = set()

            for f in info.get("formats", []):
                vcodec = f.get("vcodec", "none")
                acodec = f.get("acodec", "none")
                f_url = f.get("url")
                ext = f.get("ext", "mp4")
                height = f.get("height")

                if not f_url or "manifest" in f_url or ext == "mhtml":
                    continue

                # Video with Audio (Progressive MP4)
                if vcodec != "none" and acodec != "none" and height:
                    q_label = f"{height}p"
                    if q_label not in seen_qualities:
                        seen_qualities.add(q_label)
                        formats_out.append({
                            "quality": q_label,
                            "ext": ext,
                            "url": f_url,
                            "note": "Video + Audio (Direct)"
                        })

                # Audio Only
                elif vcodec == "none" and acodec != "none" and "audio" not in seen_qualities:
                    seen_qualities.add("audio")
                    formats_out.append({
                        "quality": "MP3 / Audio",
                        "ext": "m4a",
                        "url": f_url,
                        "note": "High Quality Audio"
                    })

            if not formats_out:
                raise Exception("No direct streams found for this link.")

            return {
                "title": info.get("title", "SubhaSave Video"),
                "thumbnail": info.get("thumbnail", ""),
                "duration": format_duration(info.get("duration")),
                "platform": info.get("extractor_key", "HD Video"),
                "formats": formats_out
            }

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
