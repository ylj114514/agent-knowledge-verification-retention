"""Exercise both actor paths without provider calls; optionally save the historical startup amendment."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import run_workflow_method_vk as experiment
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.paper_reproduction_model import file_hash, write_new


def transport(payload):
    step = sum(m["role"]=="tool" for m in payload["messages"])
    actions = [("read_guide",{}),("read_target",{}),("submit_decision",{
        "decision":"keep","replacement":"","reason":"Engineering fixture","lines":[1]})]
    name, args = actions[step]
    mock = {"id":f"tool_{step}","type":"function","function":{"name":name,"arguments":json.dumps(args)}}
    return {"choices":[{"message":{"content":"","tool_calls":[mock]},"finish_reason":"tool_calls"}],
            "usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150,
                     "prompt_cache_hit_tokens":0,"prompt_cache_miss_tokens":100}}


def preflight(save_amendment=False):
    prior = experiment.OUT/"vk-freeze.public.json"
    freeze = experiment.read(prior)
    task = freeze["tasks"][0]
    seed = next(s for s in experiment.read(experiment.OLD.inputs)["seeds"] if s["seed_id"]==task["seed_id"])
    base = experiment.RUNTIME/("preflight-"+uuid4().hex[:8])/"mr-v8"
    ledger = base/"budget.sqlite3"
    auth = experiment.read(experiment.BASE/"authorization.json")
    auth.update(status="contract_test",ledger_path=str(ledger))
    write_new(base/"authorization.json",auth)
    budget = PaperMethodsBudget(ledger,base/"authorization.json",protocol="mr-v8",allow_contract=True)
    for group in ("V","K"):
        folder = base/group
        folder.mkdir()
        result = experiment.run_one(task,group,seed,budget,folder,transport=transport)
        if result["terminal"]!="submitted":
            raise ValueError(f"Preflight failed for {group}")
    if save_amendment:
        freeze["supersedes_sha256"] = file_hash(prior)
        freeze["amendment"] = ("0 paid requests before runtime registration error. Pre-registered actor before "
                               "creating its context. Same tasks, card, ledger, budget and scoring. Original folder retained.")
        runner=Path(experiment.__file__)
        freeze["files"][str(runner.relative_to(experiment.ROOT))] = file_hash(runner)
        write_new(experiment.OUT/"vk-freeze-v2.public.json",freeze)
    print("Passed both mock paths")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-amendment",action="store_true")
    preflight(parser.parse_args().save_amendment)

