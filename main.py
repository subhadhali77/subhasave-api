import os
import uuid
from urllib.parse import quote
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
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

DOWNLOAD_DIR = "/tmp/subhasave_downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
BASE_API_URL = "https://subhasave-api.onrender.com"

class ExtractRequest(BaseModel):
    url: str

def format_duration(seconds):
    if not seconds:
        return "HD"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

def cleanup_file(path: str):
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass

@app.get("/")
def health_check():
    return {"status": "online", "service": "SubhaSave HD Social Video API"}

@app.get("/api/direct-mp4")
def download_merged_mp4(url: str, height: int = 720, background_tasks: BackgroundTasks = None):
    job_id = str(uuid.uuid4())
    out_template = os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/best[height<={height}][ext=mp4]/best",
        "merge_output_format": "mp4",
        "outtmpl": out_template,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)

        final_file = None
        for fname in os.listdir(DOWNLOAD_DIR):
            if fname.startswith(job_id):
                final_file = os.path.join(DOWNLOAD_DIR, fname)
                break

        if not final_file or not os.path.exists(final_file):
            raise HTTPException(status_code=500, detail="ভিডিও প্রসেস করা সম্ভব হয়নি।")

        if background_tasks:
            background_tasks.add_task(cleanup_file, final_file)

        return FileResponse(
            path=final_file,
            media_type="video/mp4",
            filename=f"SubhaSave_HD_{height}p.mp4"
        )
    except Exception:
        raise HTTPException(status_code=400, detail="এই ভিডিওটি প্রাইভেট বা সুরক্ষিত হওয়ায় ডাউনলোড করা যাচ্ছে না।")

@app.post("/api/extract")
def extract_video(req: ExtractRequest):
    url = req.url.strip()
    if not url.startswith("http"):
        raise HTTPException(status_code=400, detail="সঠিক ভিডিও লিঙ্ক দিন (https://...)")

    lower_url = url.lower()
    if "youtube.com" in lower_url or "youtu.be" in lower_url:
        raise HTTPException(
            status_code=400,
            detail="কপিরাইট ও প্ল্যাটফর্ম নীতির কারণে YouTube লিঙ্ক সাপোর্ট করে না। অনুগ্রহ করে Facebook, Instagram Reels, X বা Pinterest লিঙ্ক দিন।"
        )

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats_out = []
            seen_qualities = set()
            has_video_only = False

            for f in info.get("formats", []):
                vcodec = f.get("vcodec", "none")
                acodec = f.get("acodec", "none")
                f_url = f.get("url")
                ext = f.get("ext", "mp4")
                height = f.get("height")

                if not f_url or "manifest" in f_url or ext == "mhtml":
                    continue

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
                elif vcodec != "none" and acodec == "none" and height:
                    has_video_only = True
                elif vcodec == "none" and acodec != "none" and "audio" not in seen_qualities:
                    seen_qualities.add("audio")
                    formats_out.append({
                        "quality": "MP3 / Audio",
                        "ext": "m4a",
                        "url": f_url,
                        "note": "High Quality Audio"
                    })

            if has_video_only or not any(item["ext"] == "mp4" for item in formats_out):
                encoded = quote(url, safe="")
                formats_out.insert(0, {
                    "quality": "1080p Full HD",
                    "ext": "mp4",
                    "url": f"{BASE_API_URL}/api/direct-mp4?url={encoded}&height=1080",
                    "note": "Merged Video + Audio"
                })
                formats_out.insert(1, {
                    "quality": "720p HD",
                    "ext": "mp4",
                    "url": f"{BASE_API_URL}/api/direct-mp4?url={encoded}&height=720",
                    "note": "Merged Video + Audio"
                })

            if not formats_out:
                raise Exception("No streams found")

            return {
                "title": info.get("title", "SubhaSave Social Video"),
                "thumbnail": info.get("thumbnail", ""),
                "duration": format_duration(info.get("duration")),
                "platform": info.get("extractor_key", "HD VIDEO"),
                "formats": formats_out
            }

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="এই ভিডিওটি পাওয়া যায়নি। লিঙ্কটি পাবলিক (Public) আছে কি না দেখে আবার চেষ্টা করুন।"
        )
