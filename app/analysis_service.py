import base64

from app.file_parser import parse_file, UnsupportedFormatError, EmptyContentError
from app.infin_client import InfiniSynapseClient, InfiniSynapseError

_client = InfiniSynapseClient()

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


async def analyze_contract(file_bytes: bytes = None, filename: str = None, text: str = None, image_bytes_list: list = None) -> dict:
    images = []
    contract_text = ""

    if image_bytes_list:
        for img_bytes in image_bytes_list:
            b64 = base64.b64encode(img_bytes).decode("utf-8")
            images.append({"data": b64, "mimeType": "image/png"})

    if file_bytes and filename:
        from pathlib import Path
        ext = Path(filename).suffix.lower()
        if ext in _IMAGE_EXTS:
            b64 = base64.b64encode(file_bytes).decode("utf-8")
            images.append({"data": b64, "mimeType": f"image/{ext[1:]}"})
        else:
            contract_text = parse_file(file_bytes, filename)
    elif text:
        contract_text = text.strip()
        if len(contract_text) < 10:
            raise ValueError("合同内容不能为空或过短。")

    if not contract_text and not images:
        raise ValueError("请上传合同文件或输入合同文本。")

    try:
        result = await _client.invoke(contract_text, images if images else None)
        return result
    except InfiniSynapseError as e:
        raise e
    except UnsupportedFormatError as e:
        raise e
    except EmptyContentError as e:
        raise e
