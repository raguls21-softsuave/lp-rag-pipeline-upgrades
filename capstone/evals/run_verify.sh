#!/usr/bin/env bash
# Verification run for the shipping candidate: agent prompt v1 (v2 was rejected) + retrieval r3 +
# every tool / resolver fix, temperature pinned to 0. Resumable.
cd "$(dirname "$0")/../.."
.venv/Scripts/python.exe -X utf8 -u -m capstone.evals.run_suite --label after_agent_v1 --prompt v1 --retrieval r3 --no-judge --cooldown 10
.venv/Scripts/python.exe -X utf8 -u -m capstone.evals.run_suite --judge-only after_agent_v1 --judge-model qwen/qwen3.8-27b
.venv/Scripts/python.exe -X utf8 -m capstone.reports.build_reports
