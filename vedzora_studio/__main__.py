"""Command line: no server required for queue; model runner uses loopback only."""
from __future__ import annotations
import argparse,contextlib,ctypes,json,os,time
from pathlib import Path
from .core import StudioError,atomic_json,estimate_capacity,valid_id
from .pipeline import validate_config,run_topic
from .render import run_queue
from .curated import compile_curated_plan

@contextlib.contextmanager
def keep_awake(enabled):
    if enabled and os.name=="nt":
        # Request awake only for this process. Does not alter Windows settings.
        win=ctypes.windll.kernel32
        if not win.SetThreadExecutionState(0x80000001):raise StudioError("Could not set temporary awake request")
        try:yield
        finally:win.SetThreadExecutionState(0x80000000)
    else:yield

def main():
    p=argparse.ArgumentParser(prog="vedzora_studio")
    sp=p.add_subparsers(dest="cmd",required=True)
    a=sp.add_parser("preflight");a.add_argument("--config",required=True)
    a=sp.add_parser("render-batch");a.add_argument("plans",nargs="+");a.add_argument("--out",required=True);a.add_argument("--hours",type=float,default=8);a.add_argument("--rife");a.add_argument("--rife-model");a.add_argument("--keep-awake",action="store_true")
    a=sp.add_parser("overnight");a.add_argument("--topics",required=True,help="JSON array of topic/id/style/language objects");a.add_argument("--config",required=True);a.add_argument("--out",required=True);a.add_argument("--hours",type=float,choices=[8.,10.],default=8.);a.add_argument("--per-video-minutes",type=float,default=20.);a.add_argument("--keep-awake",action="store_true")
    a=sp.add_parser("asset-plan");a.add_argument("--library",required=True);a.add_argument("--selection",required=True);a.add_argument("--out",required=True)
    a=sp.add_parser("capacity");a.add_argument("--hours",type=float,required=True);a.add_argument("--measured-minutes",type=float,required=True);a.add_argument("--reserve",type=float,default=.15)
    args=p.parse_args()
    if args.cmd=="preflight":
        validate_config(json.loads(Path(args.config).read_text(encoding="utf-8")))
        print(json.dumps({"status":"local_config_verified","model_bytes_verified":True,"inference_benchmarked":False}));return
    if args.cmd=="asset-plan":
        library=Path(args.library).resolve();out=Path(args.out).resolve()
        if out.parent!=library.parent:raise StudioError("Curated plan must remain beside its asset manifest")
        r=compile_curated_plan(json.loads(library.read_text(encoding="utf-8")),json.loads(Path(args.selection).read_text(encoding="utf-8")),library.parent)
        atomic_json(out,r);print(json.dumps({"status":"curated_plan_ready_review_required","publish_authorized":False},ensure_ascii=False));return
    if args.cmd=="capacity":
        print(json.dumps({"estimated_from_supplied_measured_average":estimate_capacity(args.hours*3600,args.measured_minutes*60,args.reserve),"guaranteed":False}));return
    if args.cmd=="render-batch":
        with keep_awake(args.keep_awake):r=run_queue([Path(p) for p in args.plans],Path(args.out),args.hours*3600,args.rife,args.rife_model)
        atomic_json(Path(args.out)/"morning-report.json",r);print(json.dumps(r,ensure_ascii=False,indent=2));return
    cfg=validate_config(json.loads(Path(args.config).read_text(encoding="utf-8")))
    q=json.loads(Path(args.topics).read_text(encoding="utf-8"))
    if not isinstance(q,list) or len(q)>100 or any(not isinstance(v,dict) for v in q):raise StudioError("Bounded topics array required")
    ids=[valid_id(x.get("id")) for x in q]
    if len(ids)!=len(set(ids)):raise StudioError("Duplicate job IDs in batch")
    if not 1<=args.per_video_minutes<=120:raise StudioError("Invalid per-video budget")
    out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+args.hours*3600;results=[];start=time.monotonic()
    with keep_awake(args.keep_awake):
        for idx,j in enumerate(q):
            remaining=deadline-time.monotonic()
            if remaining<=0:
                results.extend({"id":x["id"],"status":"deferred"} for x in q[idx:]);break
            try:
                result=run_topic(j["topic"],j["id"],j.get("style","cartoon"),j.get("language","hi"),out,cfg,min(remaining,args.per_video_minutes*60))
                results.append({"id":j["id"],**result})
            except (StudioError,OSError,ValueError,KeyError) as e:
                results.append({"id":j["id"],"status":"held","reason":str(e)})
            atomic_json(out/"morning-report.json",{"results":results,"publish_ready":0,"partial":True})
    r={"results":results,"elapsed_seconds":round(time.monotonic()-start,3),"technical_review_candidates":sum(x["status"]=="technical_ready_review_required" for x in results),"held":sum(x["status"]=="held" for x in results),"deferred":sum(x["status"]=="deferred" for x in results),"publish_ready":0,"partial":False}
    atomic_json(out/"morning-report.json",r);print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":
    try:main()
    except StudioError as e:raise SystemExit(f"Held: {e}")
