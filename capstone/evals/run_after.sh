#!/usr/bin/env bash
# The "after" runs, resumable. They need gpt-oss-120b daily quota, so they advance as Groq's
# 24-hour window frees tokens (groq_retry sleeps exactly as long as Groq's 429 says).
cd "$(dirname "$0")/../.."
PY=.venv/Scripts/python.exe
$PY -X utf8 -u -m capstone.evals.run_suite --label after_fixed_f4 --prompt f4 --retrieval r3 --no-judge --cooldown 3 --extra week11/eval_case_termination_get_out.json
$PY -X utf8 -u -m capstone.evals.run_suite --label after_agent --prompt v2 --retrieval r3 --no-judge --cooldown 10
