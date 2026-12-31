"""Exact-match local, human-curated motion library. No generative substitution."""
from pathlib import Path
from .core import StudioError,valid_id,rights,resolve_asset,sha,validate_plan,STYLES

def char_ids(value):
    if not isinstance(value,list) or not 1<=len(value)<=8:raise StudioError("Curated character identities required")
    ids=[valid_id(x) for x in value]
    if len(ids)!=len(set(ids)):raise StudioError("Duplicate character identity")
    return tuple(sorted(ids))

def compile_curated_plan(library,request,root:Path):
    """Compile an explicit, hash-pinned clip selection; review metadata is local curator input, not proof of external rights or visual quality."""
    if not isinstance(library,dict) or library.get("version")!=1:raise StudioError("Unknown curated library version")
    clips=library.get("clips")
    if not isinstance(clips,list) or not 1<=len(clips)<=10000:raise StudioError("Missing bounded motion library")
    if not isinstance(request,dict) or request.get("style") not in STYLES:raise StudioError("Explicit supported style required")
    inventory={}
    for c in clips:
        if not isinstance(c,dict):raise StudioError("Invalid motion record")
        cid=valid_id(c.get("id"))
        if cid in inventory:raise StudioError("Duplicate curated clip ID")
        inventory[cid]=c
    scenes=request.get("scenes")
    if not isinstance(scenes,list) or not 1<=len(scenes)<=100:raise StudioError("Bounded curated shot sequence required")
    selected=[];seen=set()
    for s in scenes:
        if not isinstance(s,dict):raise StudioError("Invalid curated scene")
        cid=valid_id(s.get("clip_id"));c=inventory.get(cid)
        if c is None or cid in seen:raise StudioError("Unknown or repeated curated clip")
        seen.add(cid)
        if c.get("style")!=request["style"] or valid_id(c.get("action_id"))!=valid_id(s.get("action_id")) or char_ids(c.get("character_ids"))!=char_ids(s.get("character_ids")):
            raise StudioError("No exact style, physical action and character match")
        frames=s.get("frames")
        if type(frames) is not int or type(c.get("frames")) is not int or frames!=c["frames"] or not 12<=frames<=1440:raise StudioError("Exact reviewed scene duration required")
        rights(c);p=resolve_asset(root,c.get("file"));h=sha(p);r=c.get("review")
        if c.get("sha256")!=h or not isinstance(r,dict) or r.get("state")!="approved" or r.get("reviewed_sha256")!=h or not isinstance(r.get("reviewer"),str) or not r["reviewer"].strip():
            raise StudioError("No exact local human-curated approval for this clip")
        rec={"id":valid_id(s.get("id")),"duration":frames/24,"clip":c["file"],"rights":c["rights"],"action_id":c["action_id"],"character_ids":list(char_ids(c["character_ids"])),"curated_review":r}
        if "rights_evidence" in c:rec["rights_evidence"]=c["rights_evidence"]
        selected.append(rec)
    plan={"id":request.get("id"),"title":request.get("title"),"style":request["style"],"preview":False,"fps":24,"size":request.get("size",[1280,720]),"scenes":selected,"audio":request.get("audio"),"publish_authorized":False}
    return validate_plan(plan,root)
