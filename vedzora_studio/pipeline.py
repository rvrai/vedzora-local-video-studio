"""Local-only topic-to-draft pipeline. One planning/VLM process at a time."""
from __future__ import annotations
import contextlib,json,os,secrets,subprocess,tempfile,time,urllib.request,wave
from pathlib import Path
from .core import StudioError,valid_id,stable_hash,atomic_json,sha
from .agents import LocalChat,plan_topic,validate_story,inspect_scene,inspect_anchor,acceptable_verdict
from .providers import ModelFile,ImageAdapter,KokoroAdapter,WhisperAdapter
from .render import render_job,run_local,remaining,job_lock

def pinned(rec):
    if not isinstance(rec,dict) or not {"path","sha256"}<=rec.keys():raise StudioError("Local file pin required")
    return ModelFile(Path(rec["path"]),rec["sha256"]).check()

def image_profile(raw=None):
    base={"width":512,"height":320,"steps":12,"sampler":"euler","cfg_scale":7.0}
    if raw is not None and (not isinstance(raw,dict) or not raw.keys()<=base.keys()):raise StudioError("Unknown local image profile field")
    v={**base,**(raw or {})}
    if any(type(v[k]) is not int or not 256<=v[k]<=768 or v[k]%64 for k in ("width","height")) or type(v["steps"]) is not int or not 4<=v["steps"]<=32 or v["sampler"] not in {"euler","euler_a","dpm++2m"} or type(v["cfg_scale"]) not in (float,int) or not 1<=v["cfg_scale"]<=12:raise StudioError("Invalid local image profile")
    return v

def validate_config(c):
    if not isinstance(c,dict) or c.get("cloud_fallback") not in (None,False):raise StudioError("Cloud fallback is forbidden")
    try:
        p=c["llm"]; i=c["image"];t=c["tts"];r=c["rife"];image_profile(i.get("profile"))
        if "endpoint" in p:LocalChat(p["endpoint"])
        binaries=[p["binary"],i["binary"],t["python"],r["binary"]]
        if any(not Path(x).is_file() for x in binaries):raise StudioError("Missing local executable")
        for rec in (p["model"],p["mmproj"],i["model"]):pinned(rec)
        if c.get("planner"):
            planner=c["planner"];pinned(planner["model"])
            if not Path(planner["binary"]).is_file() or sha(Path(planner["binary"]).resolve())!=planner["binary_sha256"]:raise StudioError("Planner binary hash mismatch")
        if not Path(t["model_dir"]).is_dir() or not Path(r["model_dir"]).is_dir():raise StudioError("Missing local model directory")
        # Audio and interpolator checksum provenance is required explicitly.
        if not isinstance(t["pins"],dict) or not t["pins"]:raise StudioError("Missing TTS pins")
        for name,d in t["pins"].items():
            if Path(name).name!=name:raise StudioError("Invalid TTS pin filename")
            ModelFile(Path(t["model_dir"])/name,d).check()
        if not isinstance(r.get("pins"),dict) or not r["pins"]:raise StudioError("Missing RIFE model pins")
        actual={x.relative_to(Path(r["model_dir"])).as_posix():sha(x) for x in Path(r["model_dir"]).rglob("*") if x.is_file()}
        if actual!=r["pins"]:raise StudioError("RIFE model hash mismatch")
        for q in (p,i,r):
            if sha(Path(q["binary"]).resolve())!=q["binary_sha256"]:raise StudioError("Binary hash mismatch")
        if sha(Path(t["python"]).resolve())!=t["python_sha256"]:raise StudioError("TTS interpreter hash mismatch")
        if c.get("asr"):
            a=c["asr"]
            if not Path(a["binary"]).is_file() or sha(Path(a["binary"]).resolve())!=a["binary_sha256"]:raise StudioError("ASR binary hash mismatch")
            pinned(a["model"])
        return c
    except (KeyError,TypeError,ValueError,OSError) as e:raise StudioError("Complete validated local configuration required") from e

@contextlib.contextmanager
def model_server(cfg,log,deadline,planning=False):
    p=cfg.get("planner",cfg["llm"]) if planning else cfg["llm"];m=pinned(p["model"]);proj=pinned(p["mmproj"]) if p.get("mmproj") else None
    binary=Path(p["binary"]).resolve()
    if sha(binary)!=p["binary_sha256"]:raise StudioError("LLM executable hash mismatch")
    port=int(p.get("port",18437));base=f"http://127.0.0.1:{port}"
    if not 1024<=port<=65535:raise StudioError("Invalid local port")
    log=Path(log);log.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vedzora-llm-",dir=log.parent) as d:
        key=secrets.token_urlsafe(32);f=Path(d)/"api-key";f.write_text(key);os.chmod(f,0o600)
        env={**os.environ,"VEDZORA_LOCAL_LLM_KEY":key}
        old=os.environ.get("VEDZORA_LOCAL_LLM_KEY");os.environ["VEDZORA_LOCAL_LLM_KEY"]=key
        with log.open("w",encoding="utf-8") as lf:
            proc=None
            try:
                args=[str(binary),"-m",str(m),"--host","127.0.0.1","--port",str(port),"-c","8192","-t",str(min(8,max(1,int(p.get("threads",5))))),"-np","1","-ngl","0","--api-key-file",str(f),"--no-webui","--cors-origins","localhost"]
                if proj:args.extend(["--mmproj",str(proj),"--no-mmproj-offload","--image-max-tokens","1024"])
                proc=subprocess.Popen(args,stdout=lf,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,env=env)
                from .agents import NoRedirect
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
                start=time.monotonic()
                while time.monotonic()-start<90 and remaining(deadline)>0:
                    if proc.poll() is not None:raise StudioError("Local model server failed to start")
                    try:
                        with opener.open(base+"/health",timeout=1) as rr:
                            if rr.status==200:break
                    except OSError:time.sleep(1)
                else:raise StudioError("Local model server readiness timeout")
                if proc.poll() is not None:raise StudioError("Local model server stopped")
                yield LocalChat(base,timeout=min(240,max(1,remaining(deadline))))
            finally:
                if proc and proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
                if old is None:os.environ.pop("VEDZORA_LOCAL_LLM_KEY",None)
                else:os.environ["VEDZORA_LOCAL_LLM_KEY"]=old

def scene_prompt(story,scene,pose):
    by={c["id"]:c["description"] for c in story["characters"]}
    identities="; ".join(by[c] for c in scene["character_ids"])
    return f"Original {story['style']} 3D animation still, coherent stable same characters: {identities}. Setting: {scene['setting']}. Story action: {scene['action']}. Physical keyframe pose: {pose}. Same fixed camera, full bodies/heads in frame, grounded feet and props, clear daylight, natural hands, no text."

def combine_wav(scenes,output):
    details=[]
    with wave.open(str(output),"wb") as dest:
        dest.setnchannels(1);dest.setsampwidth(2);dest.setframerate(24000)
        for src,frames in scenes:
            with wave.open(str(src),"rb") as w:
                if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,24000):raise StudioError("Unexpected narration format")
                pcm=w.readframes(w.getnframes());target=frames*1000
                if len(pcm)//2>target:raise StudioError("Narration longer than planned frame count")
                dest.writeframes(pcm+b"\x00\x00"*(target-len(pcm)//2)); details.append(target)
    return sum(details)/24000

def make_captions(cues,output):
    """Scene-level captions from exact 24fps frame bounds (not word timing)."""
    def stamp(frames):
        ms=frames*1000//24
        h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);sec,ms=divmod(ms,1000)
        return f"{h:02}:{m:02}:{sec:02},{ms:03}"
    lines=[];elapsed=0
    for i,(text,frames) in enumerate(cues,1):
        if type(frames) is not int or frames<=0 or not isinstance(text,str) or not text.strip():raise StudioError("Invalid caption cue")
        # Strip control characters/newlines; no markup or subtitle commands.
        text=" ".join(text.split()).replace("<","&lt;").replace(">","&gt;")
        lines.append(f"{i}\n{stamp(elapsed)} --> {stamp(elapsed+frames)}\n{text}\n")
        elapsed+=frames
    if not lines:raise StudioError("Caption track must include cues")
    output=Path(output);temp=output.with_suffix(".part")
    temp.write_text("\n".join(lines),encoding="utf-8");os.replace(temp,output)
    return {"file":output.name,"sha256":sha(output),"cues":len(lines),"timing":"scene-level, frame-aligned"}

def synthesize_plan(story,job_id,folder,image,tts,deadline,anchor_gate=None,profile_config=None):
    validate_story(story);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);valid_id(job_id)
    scenes=[];waves=[];refs={};cues=[];profile=image_profile(profile_config)
    for idx,s in enumerate(story["scenes"]):
        sid=s["id"];sub=folder/sid;sub.mkdir(exist_ok=True)
        audio,sec=tts.speak(s["narration"],sub/"narration.wav",remaining(deadline))
        frames=max(12,int(__import__("math").ceil(sec*24)))
        if frames>24*60:raise StudioError("Narration exceeds scene budget")
        key=tuple(s["character_ids"]);base_seed=int(stable_hash({"title":story["title"],"chars":key})[:7],16)
        paths=[];anchor=None
        for j,pose in enumerate(s["pose_prompts"]):
            p=sub/f"pose-{j:02d}.png"
            ref=anchor if j else refs.get(key)
            image.generate(scene_prompt(story,s,pose),p,base_seed,ref,timeout=remaining(deadline),strength=.55 if j else .67,**profile)
            if j==0:
                if anchor_gate:
                    evidence=anchor_gate(story,s,pose,p,ref)
                    atomic_json(sub/"anchor-review.json",evidence)
                    if evidence.get("status")!="candidate_review":raise StudioError(f"Scene {sid} first-frame visual QA held; no subsequent poses rendered")
                anchor=p
                refs.setdefault(key,p)
            paths.append(p.relative_to(folder).as_posix())
        scenes.append({"id":sid,"duration":frames/24,"poses":paths,"rights":"owned-original","action":s["action"]})
        waves.append((audio,frames));cues.append((s["narration"],frames))
    a=folder/"voice.wav";combine_wav(waves,a)
    make_captions(cues,folder/"captions.srt")
    plan={"id":job_id,"title":story["title"],"style":story["style"],"preview":False,"fps":24,"scenes":scenes,"audio":{"file":"voice.wav","rights":"owned-original","kind":"narration"}}
    atomic_json(folder/"plan.json",plan);return plan

def run_topic(topic,job_id,style,language,root,config,timeout=1200):
    validate_config(config);valid_id(job_id)
    folder=Path(root).resolve()/job_id;folder.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+timeout;t0=time.monotonic()
    if language!="hi":raise StudioError("Only Hindi narration adapter verified for this initial workflow")
    runtime_lock=Path(config.get("runtime_lock_dir",Path(__file__).resolve().parent.parent/".runtime-lock"))
    with job_lock(runtime_lock),job_lock(folder):
        planner=config.get("planner",config["llm"]);key=stable_hash({"topic":topic,"style":style,"language":language,"model":planner["model"]["sha256"],"projector":planner.get("mmproj",{}).get("sha256"),"version":4})
        story_path=folder/"story.json";story=None
        try:
            d=json.loads(story_path.read_text(encoding="utf-8"))
            if d["input_digest"]==key and d["story_digest"]==stable_hash(d["story"]):story=validate_story(d["story"])
        except (OSError,KeyError,ValueError,TypeError):pass
        if story is None:
            with model_server(config,folder/"planning.log",deadline,planning=True) as client:story=plan_topic(topic,style,language,client)
            atomic_json(story_path,{"input_digest":key,"story_digest":stable_hash(story),"story":story})
        # The single planning VLM is unloaded before generation and TTS.
        i=config["image"];t=config["tts"]
        image=ImageAdapter(i["binary"],ModelFile(Path(i["model"]["path"]),i["model"]["sha256"]),i.get("threads",4))
        tts=KokoroAdapter(t["python"],t["model_dir"],t["pins"],t.get("voice","hf_beta"))
        def anchor_gate(story,scene,pose,frame,reference):
            with model_server(config,folder/scene["id"]/"anchor-qa.log",deadline) as client:
                return inspect_anchor(client,scene_prompt(story,scene,pose),frame.relative_to(folder).as_posix(),folder,reference.relative_to(folder).as_posix() if reference else None)
        plan=synthesize_plan(story,job_id,folder,image,tts,deadline,anchor_gate=anchor_gate,profile_config=i.get("profile"))
        r=config["rife"]; result=render_job(plan,folder,folder/"renders",remaining(deadline),r["binary"],r["model_dir"])
        # Inspect actual rendered intermediate scenes, not just storyboard keyframes.
        qa=[];renderfolder=folder/"renders"/job_id
        audio_evidence=[]
        if config.get("asr"):
            a=config["asr"]; asr=WhisperAdapter(a["binary"],a["binary_sha256"],ModelFile(Path(a["model"]["path"]),a["model"]["sha256"]))
            for s in story["scenes"]:
                try: audio_evidence.append({"scene":s["id"],"expected":s["narration"],**asr.transcribe(folder/s["id"]/"narration.wav",folder/s["id"]/"asr",remaining(deadline),language)})
                except StudioError as e: audio_evidence.append({"scene":s["id"],"status":"held","reason":str(e)})
        with model_server(config,folder/"visual-qa.log",deadline) as client:
            for s in plan["scenes"]:
                clip=renderfolder/f'{s["id"]}.mp4';qdir=folder/s["id"];files=[s["poses"][0]]
                for n,frac in enumerate((.1,.5,.9)):
                    p=qdir/f"qa-{n}.jpg"
                    run_local(["ffmpeg","-v","error","-y","-nostdin","-ss",f'{s["duration"]*frac:.4f}',"-i",clip,"-vf","scale=512:-1","-frames:v","1",p],remaining(deadline))
                    files.append(p.relative_to(folder).as_posix())
                qa.append({"scene":s["id"],**inspect_scene(client,s["action"],files,folder)})
            for e in audio_evidence:
                if e.get("transcript"):
                    obj=client.ask("audio_qa",json.dumps({"expected":e["expected"],"local_asr":e["transcript"]},ensure_ascii=False)+" Return JSON verdict and reasons. Semantic check only; not exact diction.")
                    e["review"]=obj;e["status"]="candidate_review" if acceptable_verdict(obj) else "held"
        result["visual_qa"]=qa;result["audio_qa"]=audio_evidence
        caption=folder/"captions.srt"
        result["captions"]={"file":str(caption),"sha256":sha(caption),"timing":"scene-level, frame-aligned"}
        result["status"]="held" if any(q["status"]!="candidate_review" for q in qa) or len(audio_evidence)!=len(story["scenes"]) or any(e.get("status")!="candidate_review" for e in audio_evidence) else "technical_ready_review_required"
        result["end_to_end_elapsed_seconds"]=round(time.monotonic()-t0,3)
        result["publish_authorized"]=False
        atomic_json(folder/"result.json",result);return result
