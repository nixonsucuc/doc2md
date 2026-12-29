import base64
import io
import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import requests
from PIL import Image

from .settings import DEFAULTS

OTHER_KEY_VARIABLE = "DOC2MD_API_KEY"
CONNECT_TIMEOUT = 15
ANSWER_TIMEOUT = 300
UPLOADABLE = {"JPEG", "PNG", "WEBP"}


@dataclass(frozen=True)
class Answer:
    text: str = ""
    tokens: int = 0
    model: str = ""
    problem: str = ""


@dataclass(frozen=True)
class Service:
    name: str
    address: str
    key_variable: str
    model: str = ""
    options: dict = field(default_factory=dict)
    needs_key: bool = True

    @classmethod
    def find(cls, choice: str) -> "Service":
        known = DEFAULTS["services"].get(choice)
        if known:
            return cls(**known)
        address = choice.strip().rstrip("/")
        return cls(host_of(address) or address, address, OTHER_KEY_VARIABLE, needs_key=False)

    @property
    def key(self) -> str:
        return os.environ.get(self.key_variable, "").strip()

    @property
    def is_safe(self) -> bool:
        host = host_of(self.address)
        return bool(host) and (self.address.startswith("https://") or self.address.startswith("http://") and is_nearby(host))


def host_of(address: str) -> str:
    try:
        return urlsplit(address).hostname or ""
    except ValueError:
        return ""


def is_nearby(host: str) -> bool:
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def ask(service: Service, model: str, prompt: str, image: Path) -> Answer:
    try:
        response = requests.post(
            f"{service.address}/chat/completions",
            headers={"Authorization": f"Bearer {service.key}"} if service.key else {},
            json={
                "model": model,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_uri(image)}},
                ]}],
                **service.options,
            },
            timeout=(CONNECT_TIMEOUT, ANSWER_TIMEOUT),
            allow_redirects=False,
        )
    except requests.Timeout:
        return Answer(problem=f"{service.name} took too long to answer")
    except (requests.RequestException, UnicodeError):
        return Answer(problem=f"could not reach {service.name}")
    return read_answer(response, model, service.key)


def read_answer(response: requests.Response, model: str, key: str) -> Answer:
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, list) and body:
        body = body[0]
    if not isinstance(body, dict):
        return Answer(problem=f"unexpected answer, HTTP {response.status_code}")
    tokens = (body.get("usage") or {}).get("total_tokens") or 0
    try:
        text = (body["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        text = ""
    if response.ok and text:
        return Answer(text, tokens, body.get("model") or model)
    problem = complaint(body) or f"no description came back, HTTP {response.status_code}"
    return Answer(tokens=tokens, problem=problem.replace(key, "your key") if key else problem)


def complaint(body: dict) -> str:
    error = body.get("error")
    message = error.get("message") if isinstance(error, dict) else error
    return message if isinstance(message, str) else ""


def data_uri(image: Path) -> str:
    with Image.open(image) as opened:
        if opened.format in UPLOADABLE:
            data, mime_type = image.read_bytes(), opened.get_format_mimetype()
        else:
            buffer = io.BytesIO()
            opened.convert("RGB").save(buffer, "PNG")
            data, mime_type = buffer.getvalue(), "image/png"
    return f"data:{mime_type};base64,{base64.b64encode(data).decode()}"
