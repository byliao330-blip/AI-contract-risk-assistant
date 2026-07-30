from pathlib import Path

from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from typing import List

from app.analysis_service import analyze_contract
from app.file_parser import UnsupportedFormatError, EmptyContentError
from app.infin_client import InfiniSynapseError
from app.config import settings

app = FastAPI(title="合同明镜 API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent.parent / "static"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    return FileResponse(index_file, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.get("/health")
async def health():
    return {"status": "ok", "service": "合同明镜", "version": "1.0.0"}


@app.post("/api/analyze")
async def analyze(
    file: UploadFile = File(default=None),
    images: List[UploadFile] = File(default=[]),
    text: str = Form(default=None),
):
    try:
        if file:
            file_bytes = await file.read()
            img_bytes_list = []
            for img in images:
                img_bytes_list.append(await img.read())
            result = await analyze_contract(
                file_bytes=file_bytes,
                filename=file.filename or "unknown",
                image_bytes_list=img_bytes_list if img_bytes_list else None,
            )
        elif images:
            img_bytes_list = []
            for img in images:
                img_bytes_list.append(await img.read())
            result = await analyze_contract(
                image_bytes_list=img_bytes_list,
            )
        elif text:
            result = await analyze_contract(text=text)
        else:
            raise HTTPException(
                status_code=400,
                detail={"error": "缺少合同内容", "suggestion": "请上传合同文件或输入合同文本。"},
            )
        return result
    except (UnsupportedFormatError, EmptyContentError, ValueError) as e:
        raise HTTPException(
            status_code=400,
            detail={"error": str(e)},
        )
    except InfiniSynapseError as e:
        raise HTTPException(
            status_code=502,
            detail={"error": str(e)},
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"error": f"服务器内部错误: {str(e)}"},
        )
