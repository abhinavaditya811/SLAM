"""Talks to the local model through Ollama."""
import json
import os
import re
import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3:4b")
THINK = os.environ.get("THINK", "0") == "1"        # slower, sometimes more accurate
NUM_CTX = int(os.environ.get("NUM_CTX", "16384"))  # model's memory window, in tokens


def chat(messages, tools=None, fmt=None):
    """One request to the model. fmt can be a JSON schema the reply must follow."""
    body = {"model": MODEL, "messages": messages, "stream": False, "think": THINK,
            "options": {"temperature": 0.1, "num_ctx": NUM_CTX}}
    if tools:
        body["tools"] = tools
    if fmt:
        body["format"] = fmt
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["message"]


def clean_answer(text):
    """Remove the model's reasoning if it leaks into the reply (<think>...</think>)."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[1]
    return text.strip()