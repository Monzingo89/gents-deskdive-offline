"""Bounded, owner-started MLX QLoRA improvement. Only the tiny route classifier
is adapted; the vision workers and running application are never overwritten."""
import json,os,re,subprocess,sys,time,gc,hashlib
from pathlib import Path
from mlx_lm import load,generate
from mlx_lm.sample_utils import make_sampler
import mlx.core as mx

root=Path(__file__).resolve().parent; local=root/"local-data"; modelpath=local/"models/route-0.5b"; data=local/"route-labels-v1"
run=local/"training"/time.strftime("%Y%m%d-%H%M%S");run.mkdir(parents=True)
state=local/"training-state.json"
dataset_sha=hashlib.sha256(b"".join((data/(name+".jsonl")).read_bytes() for name in ("train","valid","test"))).hexdigest()
if state.exists():
    prior=json.loads(state.read_text())
    # The first successful local lab run predates this fingerprint field. It
    # is still a completed test and must not be silently repeated on v1.
    if prior.get("status")=="complete" and (prior.get("dataset_sha",dataset_sha)==dataset_sha):
        raise SystemExit("This frozen dataset already has a completed campaign. Collect independently labeled new data and create a new disjoint holdout before retraining.")

progress={"status":"running","phase":"baseline","attempt":0,"max_attempts":5,"model":"Qwen2.5-0.5B-Instruct QLoRA routing candidate only","history":[],"dataset_sha":dataset_sha}
def publish(**kw):
    progress.update(kw); tmp=state.with_suffix(".tmp");tmp.write_text(json.dumps(progress,indent=2)+"\n");tmp.replace(state)
    print(json.dumps(progress),flush=True)
def rows(split):return [json.loads(line) for line in (data/(split+".jsonl")).read_text().splitlines()]
def score(split,adapter=None):
    m,t=load(str(modelpath),adapter_path=str(adapter) if adapter else None,trust_remote_code=False)
    out=[]
    for row in rows(split):
        msg=row["messages"]
        prompt=t.apply_chat_template(msg[:-1],tokenize=False,add_generation_prompt=True)
        result=generate(m,t,prompt=prompt,max_tokens=8,sampler=make_sampler(temp=0),verbose=False).strip().lower()
        expected=msg[-1]["content"]
        pred=result.rstrip(".").strip()
        out.append({"task":msg[-2]["content"],"expected":expected,"response":result,"correct":pred==expected})
    del m,t;gc.collect();mx.clear_cache()
    return sum(x["correct"] for x in out),len(out),out
def evaluate(split,adapter,name):
    correct,n,events=score(split,adapter)
    (run/(name+".json")).write_text(json.dumps({"correct":correct,"total":n,"items":events},indent=2)+"\n")
    return correct,n
try:
    publish()
    initial,n=evaluate("valid",None,"baseline-validation")
    best=initial;previous=None;winner=None
    publish(baseline_validation=f"{initial}/{n}",phase="candidate_training")
    if initial>=n:publish(stop_reason="baseline perfect on this development set; no safe justification for fine-tuning")
    else:
        for attempt in range(1,6):
            adapter=run/f"candidate-{attempt}";adapter.mkdir()
            publish(attempt=attempt,phase="candidate_training")
            args=[sys.executable,"-m","mlx_lm.lora","--model",str(modelpath),"--train","--data",str(data),"--adapter-path",str(adapter),"--mask-prompt","--num-layers","4","--batch-size","4","--iters","40","--learning-rate","0.0001","--max-seq-length","256","--steps-per-report","10","--steps-per-eval","20","--val-batches","4","--save-every","40","--seed",str(100+attempt)]
            if previous:args.extend(["--resume-adapter-file",str(previous/"adapters.safetensors")])
            with (adapter/"train.log").open("w") as f:subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=240)
            if not (adapter/"adapters.safetensors").is_file():raise RuntimeError("MLX did not produce adapter weights")
            publish(phase="validation",attempt=attempt)
            correct,n=evaluate("valid",adapter,f"candidate-{attempt}-validation")
            progress["history"].append({"attempt":attempt,"correct":correct,"total":n,"improved":correct>best})
            if correct<best:publish(stop_reason="validation regressed; keep best prior model and collect data");break
            if correct==best:publish(stop_reason="no measured improvement; collect more independently labeled data");break
            best=correct;winner=adapter;previous=adapter
            if best==n:publish(stop_reason="validation target reached");break
        else:publish(stop_reason="maximum five attempts reached")
    # Test is never used to pick further candidates. One final independent check.
    if winner:
        publish(phase="heldout")
        baseline_test,tn=evaluate("test",None,"baseline-heldout")
        candidate_test,_=evaluate("test",winner,"candidate-heldout")
        publish(baseline_test=f"{baseline_test}/{tn}",candidate_test=f"{candidate_test}/{tn}",candidate_test_passed=candidate_test>baseline_test,selected_candidate=str(winner.relative_to(local)),promoted=False)
    else:
        publish(candidate_test_passed=False,promoted=False)
    publish(status="complete",phase="finished",best_validation=f"{best}/{n}")
except Exception as e:
    publish(status="failed",phase="stopped",stop_reason=type(e).__name__+": "+str(e)[:180],promoted=False)
    raise
