import os
import sys

from official import judge_simulator as judge

judge.BOT_URL = os.getenv("BOT_URL", judge.BOT_URL)
judge.LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq")
judge.LLM_API_KEY = os.getenv("LLM_API_KEY", "")
judge.LLM_MODEL = os.getenv("LLM_MODEL", "")
judge.TEST_SCENARIO = os.getenv("TEST_SCENARIO", "all")
if __name__ == "__main__":
    if "--replays" in sys.argv:
        runner = judge.JudgeSimulator(judge.create_provider())
        sys.exit(0 if runner.run("all") else 1)
    judge.main()
