import requests
import json
from app.core.logging_config import logger
from app.core.config import settings
import re


def translate_text(query):
    url = "https://fanyi-api.baidu.com/ait/api/aiTextTranslate"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.baidu_key}",
    }
    data = {"appid": settings.baidu_appid, "from": "zh", "to": "en", "q": query}
    try:
        response = requests.post(url, headers=headers, data=json.dumps(data))
        r = response.json()["trans_result"][0]["dst"]
        r = re.sub(r"[^\w]", "", r.replace(" ", "_"))
        return r
    except Exception as e:
        logger.error(f"translate_text error: {e}")
    return ""
