"""2Captcha solver module — Normal CAPTCHA (ImageToTextTask)
Solves BotDetect image CAPTCHAs used by NMLS Consumer Access.
"""

import base64, time, json
from typing import Optional
import httpx

API_URL = "https://api.2captcha.com"

class TwoCaptchaSolver:
    def __init__(self, api_key: str, timeout: int = 120):
        self.api_key = api_key
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout)

    def solve_image(self, image_bytes: bytes, case_sensitive: bool = True) -> Optional[str]:
        b64 = base64.b64encode(image_bytes).decode()
        task = {
            "clientKey": self.api_key,
            "task": {
                "type": "ImageToTextTask",
                "body": b64,
                "phrase": False,
                "case": case_sensitive,
                "numeric": 0,
                "math": False,
            }
        }
        resp = self.client.post(f"{API_URL}/createTask", json=task)
        result = resp.json()
        if result.get("errorId") != 0:
            raise RuntimeError(f"2Captcha createTask error: {result.get('errorDescription')}")
        task_id = result["taskId"]
        return self._poll(task_id)

    def _poll(self, task_id: int) -> Optional[str]:
        payload = {"clientKey": self.api_key, "taskId": task_id}
        wait = 5
        time.sleep(wait)
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            resp = self.client.post(f"{API_URL}/getTaskResult", json=payload)
            result = resp.json()
            if result.get("errorId") != 0:
                raise RuntimeError(f"2Captcha getTaskResult error: {result.get('errorDescription')}")
            if result.get("status") == "ready":
                return result["solution"]["text"]
            time.sleep(wait)
        raise TimeoutError(f"2Captcha task {task_id} timed out after {self.timeout}s")

    def get_balance(self) -> float:
        resp = self.client.post(f"{API_URL}/getBalance", json={"clientKey": self.api_key})
        return resp.json().get("balance", 0.0)