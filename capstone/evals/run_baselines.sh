#!/usr/bin/env bash
# Baseline runs, in order, resumable (each run skips cases already in its results file).
cd "$(dirname "$0")/../.."
PY=.venv/Scripts/python.exe
$PY -X utf8 -m capstone.evals.run_suite --label before_fixed --prompt f1 --retrieval r1 --no-judge --cooldown 4 --only advice_cap_C045 advice_term_C027 advice_ind_C031
$PY -X utf8 -m capstone.evals.run_suite --label before_agent --prompt v1 --retrieval r1 --no-judge --cooldown 10
