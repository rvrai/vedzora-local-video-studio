"""Validated local manifests, immutable-source receipts, and budget math."""
from __future__ import annotations
import hashlib, json, math, os, re, tempfile
from pathlib import Path

class StudioError(ValueError): pass
RIGHTS = {"owned-original", "user-provided", "public-domain-verified", "licensed"}
SAFE_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
STYLES={"cartoon","anime","realistic","jingle","documentary"}
def sha(path: Path)->str:
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def stable_hash(value)->str:
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def atomic_json(path:Path, value)->None:
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=path.name+".",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(value,f,indent=2,ensure_ascii=False,sort_keys=True);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)
def resolve_asset(root:Path, relative:str)->Path:
    if not isinstance(relative,str) or not relative or "://" in relative or "\\" in relative or ":" in relative:
        raise StudioError("Only local relative asset paths are accepted")
    p=Path(relative)
    if p.is_absolute() or ".." in p.parts:
        raise StudioError("Asset cannot escape project directory")
    base=root.resolve(); target=(base/p).resolve()
    if not target.is_relative_to(base) or not target.is_file() or target.stat().st_size==0:
        raise StudioError("Missing/empty or out-of-scope local asset")
    return target
def valid_id(v):
    if not isinstance(v,str) or not SAFE_ID.fullmatch(v):raise StudioError("Invalid job/scene identifier")
    return v
def rights(record):
    if record.get("rights") not in RIGHTS:raise StudioError("Source rights not declared")
    if record["rights"] in ("licensed","public-domain-verified") and not record.get("rights_evidence"):
        raise StudioError("License/public-domain evidence is required")
def validate_plan(plan,root:Path)->dict:
    if not isinstance(plan,dict):raise StudioError("Plan must be an object")
    valid_id(plan.get("id"))
    if not isinstance(plan.get("title"),str) or not plan["title"].strip():raise StudioError("Title required")
    if plan.get("style") not in STYLES:raise StudioError("Unknown channel style")
    if type(plan.get("preview",False)) is not bool:raise StudioError("preview must be boolean")
    fps=plan.get("fps",24)
    if fps!=24:raise StudioError("24fps required")
    dims=plan.get("size",[1280,720])
    if dims not in ([1280,720],[720,1280],[1920,1080],[1080,1920]):raise StudioError("Unsupported canvas")
    scenes=plan.get("scenes")
    if not isinstance(scenes,list) or not 1<=len(scenes)<=100:raise StudioError("At least one bounded scene required")
    seen=set();normalized=[]
    for scene in scenes:
        if not isinstance(scene,dict):raise StudioError("Scene object required")
        sid=valid_id(scene.get("id"))
        if sid in seen:raise StudioError("Duplicate scene ID")
        seen.add(sid);rights(scene)
        duration=scene.get("duration")
        if type(duration) not in (int,float) or not math.isfinite(duration) or not .5<=duration<=60:raise StudioError("Scene duration outside bounded range")
        if "poses" in scene and "clip" in scene:raise StudioError("Choose exactly one motion source")
        source=dict(scene)
        if "poses" in scene:
            ps=scene["poses"]
            if not isinstance(ps,list) or not 2<=len(ps)<=120:raise StudioError("Actual animation requires two or more authored poses")
            hs=[sha(resolve_asset(root,x)) for x in ps]
            if len(set(hs))<2:raise StudioError("Identical poses cannot represent motion")
            source["source_hashes"]=hs
        elif "clip" in scene:
            source["source_hashes"]=[sha(resolve_asset(root,scene["clip"]))]
        else:raise StudioError("No approved motion media supplied")
        source["frame_count"]=round(duration*fps);normalized.append(source)
    if sum(s["frame_count"] for s in normalized)>fps*600:raise StudioError("Maximum 10 minutes per job")
    audio=plan.get("audio")
    if not plan.get("preview",False) and not audio:raise StudioError("Final video requires supplied narration/song")
    if audio:
        if not isinstance(audio,dict):raise StudioError("Audio record required")
        rights(audio);audio=dict(audio)
        if audio.get("kind") not in ("narration","original-song","authorized-audio"):raise StudioError("Explicit audio kind required")
        audio["sha256"]=sha(resolve_asset(root,audio.get("file")))
    return {**plan,"preview":plan.get("preview",False),"fps":fps,"size":dims,"scenes":normalized,"audio":audio}
def estimate_capacity(seconds:float,per_video_seconds:float,overhead_fraction:float=0)->int:
    if not all(math.isfinite(x) for x in (seconds,per_video_seconds,overhead_fraction)) or seconds<0 or per_video_seconds<=0 or not 0<=overhead_fraction<1:raise StudioError("Invalid budget")
    return math.floor(seconds*(1-overhead_fraction)/per_video_seconds)
def write_receipt(receipt:Path,output:Path,input_digest:str,details:dict):
    if not output.is_file() or output.stat().st_size==0:raise StudioError("Cannot receipt absent output")
    atomic_json(receipt,{"input_sha256":input_digest,"output_sha256":sha(output),"size":output.stat().st_size,"details":details})
def load_receipt(receipt:Path,output:Path,input_digest:str):
    try:
        d=json.loads(receipt.read_text(encoding="utf-8"))
        if d["input_sha256"]!=input_digest or d["size"]!=output.stat().st_size or d["output_sha256"]!=sha(output):return None
        return d
    except (OSError, ValueError, TypeError, KeyError):return None
