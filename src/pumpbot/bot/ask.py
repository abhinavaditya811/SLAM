"""Ask questions about the data in plain English.

    python run.py ask

A router picks a specialist (skill) for each question and turns follow-ups into
standalone questions. The specialist answers with its own tools or SQL, read-only.
Commands: /skills lists the specialists, /clear forgets the conversation, /exit quits.
"""
import os
import urllib.error

from pumpbot.bot.agent import run_skill, system_prompt
from pumpbot.bot.context import find_as_of, load
from pumpbot.bot.db import connect_for_bot
from pumpbot.bot.llm import MODEL, NUM_CTX, OLLAMA_URL
from pumpbot.bot.router import route
from pumpbot.bot.skills import load_skills

HISTORY_TURNS = int(os.environ.get("HISTORY_TURNS", "4"))  # earlier questions the router remembers


def main():
    ctx = load()
    con = connect_for_bot(ctx.allowed)
    find_as_of(ctx, con)
    skills = load_skills()

    largest = max(len(system_prompt(s, ctx)) // 4 for s in skills.values())  # ~4 characters per token
    print(f"Model: {MODEL}. Specialists: {', '.join(skills)}.")
    print(f"Largest specialist prompt is about {largest:,} tokens of a {NUM_CTX:,}-token window.")
    if largest > NUM_CTX * 0.6:
        print("Warning: prompts are large. Mark unneeded columns \"use\": false in schema.json, "
              "or run with NUM_CTX=32768.")
    print("Commands: /skills, /clear, /exit")

    history = []  # (standalone task, answer)
    while True:
        try:
            q = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            continue
        if q.startswith("/"):
            cmd = q.lower()
            if cmd in {"/exit", "/quit"}:
                break
            if cmd == "/clear":
                history = []
                print("Conversation cleared.")
            elif cmd == "/skills":
                for s in skills.values():
                    print(f"- {s.name}: {s.description}")
            else:
                print("Commands: /skills, /clear, /exit")
            continue
        try:
            name, task = route(q, history, skills)
            print(f"  [{name}] {task}")
            answer = run_skill(skills[name], task, con, ctx)
        except urllib.error.URLError as e:
            print(f"Can't reach Ollama at {OLLAMA_URL} ({e.reason}). Is the Ollama app running?")
            continue
        print(f"\nbot> {answer}")
        history = (history + [(task, answer)])[-HISTORY_TURNS:]


if __name__ == "__main__":
    main()