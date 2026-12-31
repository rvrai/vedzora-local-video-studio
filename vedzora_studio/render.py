"""Offline render and resumable queue. Technical completion != creative approval."""
from __future__ import annotations
import contextlib,json,os,shutil,subprocess,time
from pathlib import Path
from .core import StudioError,validate_plan,resolve_asset,stable_hash,write_receipt,load_receipt,atomic_json,sha

def run_local(args,timeout):
    if timeout<=0:raise StudioError("Job time budget exhausted")
    try:
        return subprocess.run([str(x) for x in args],check=True,timeout=timeout,capture_output=True,text=True,stdin=subprocess.DEVNULL)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired,OSError) as e:
        raise StudioError(f"Local tool failed: {Path(str(args[0])).name}: {str(getattr(e,'stderr','') or '')[-600:]}") from e

def remaining(deadline):return max(0.0,deadline-time.monotonic())
def probe(path:Path,timeout=30):
    p=Path(path).resolve()
    v=run_local(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-show_streams","-show_format","-of","json",p],timeout)
    try:
        data=json.loads(v.stdout); streams=data["streams"]
        video=next((s for s in streams if s["codec_type"]=="video"),None)
        audio=next((s for s in streams if s["codec_type"]=="audio"),None)
        duration=float(data.get("format",{}).get("duration",0))
        return {"video":video,"audio":audio,"duration":duration}
    except (ValueError,KeyError,TypeError) as e:raise StudioError("Invalid media metadata") from e

def decode(path,timeout):
    run_local(["ffmpeg","-v","error","-xerror","-nostdin","-protocol_whitelist","file,pipe","-i",path,"-f","null","-"],timeout)

def motion_stats(path,timeout):
    r=run_local(["ffmpeg","-v","error","-xerror","-nostdin","-protocol_whitelist","file,pipe","-i",path,"-map","0:v:0","-f","framemd5","-"],timeout)
    lines=[line.rsplit(",",1)[-1].strip() for line in r.stdout.splitlines() if line and not line.startswith("#") and "," in line]
    if len(lines)<2 or len(set(lines))<2:raise StudioError("Static/empty scene cannot be accepted as animation")
    return {"frames":len(lines),"unique_decoded_hashes":len(set(lines))}

def fit(w,h):
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"

def tmp_path(output):return output.with_name(output.stem+".part"+output.suffix)

@contextlib.contextmanager
def job_lock(folder):
    folder.mkdir(parents=True,exist_ok=True);p=folder/"job.lock";f=p.open("a+b")
    try:
        if os.name=="nt":
            import msvcrt
            if p.stat().st_size==0:f.write(b"0");f.flush()
            f.seek(0)
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as e:raise StudioError("Job already running") from e
        else:
            import fcntl
            try:fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e:raise StudioError("Job already running") from e
        yield
    finally:
        f.close()

def render_scene(scene,root,folder,size,deadline,rife=None,rife_model=None):
    if "poses" in scene:
        if not rife or not rife_model:raise StudioError("Local RIFE executable and model needed; no cloud fallback")
        rb,rm=Path(rife).resolve(),Path(rife_model).resolve()
        if not rb.is_file() or not rm.is_dir():raise StudioError("Missing RIFE binary/model")
        tool_digest=stable_hash({"exe":sha(rb),"model":{str(p.relative_to(rm)):sha(p) for p in sorted(rm.rglob("*")) if p.is_file()}})
    else:tool_digest="ffmpeg-local"
    input_digest=stable_hash({"scene":scene,"size":size,"fps":24,"adapter":tool_digest,"version":1})
    out=folder/f'{scene["id"]}.mp4';receipt=folder/f'{scene["id"]}.receipt.json'
    hit=load_receipt(receipt,out,input_digest)
    if hit:return out,hit["details"],True
    tmp=tmp_path(out)
    w,h=size;duration=scene["frame_count"]/24
    src=resolve_asset(root,scene["clip"]) if "clip" in scene else None
    try:
        if src:
            meta=probe(src,remaining(deadline))
            if not meta["video"] or meta["duration"]+.06<duration:raise StudioError("Scene source too short or not video; no silent looping")
            args=["-i",src]
        else:
            import tempfile
            # Only local verified inputs. Aligned dimensions avoid the CPU RIFE stride defect.
            with tempfile.TemporaryDirectory(prefix="rife-",dir=folder) as d:
                d=Path(d);pin=d/"input";pout=d/"output";pin.mkdir();pout.mkdir()
                aw,ah=(576,320) if w>=h else (320,576)
                for i,rel in enumerate(scene["poses"]):
                    run_local(["ffmpeg","-v","error","-y","-nostdin","-protocol_whitelist","file,pipe","-i",resolve_asset(root,rel),"-vf",fit(aw,ah),"-frames:v","1",pin/f"{i:04d}.png"],remaining(deadline))
                run_local([rb,"-i",pin,"-o",pout,"-n",scene["frame_count"],"-m",rm,"-g","-1","-j","1:2:1","-f","%08d.png"],remaining(deadline))
                frames=sorted(pout.glob("*.png"))
                if len(frames)!=scene["frame_count"]:raise StudioError("RIFE frame count mismatch")
                # Explicit concat manifest avoids shell glob interpretation on Windows.
                seq=d/"frames.ffconcat";seq.write_text("ffconcat version 1.0\n"+"".join(f"file 'output/{p.name}'\nduration 0.0416666667\n" for p in frames),encoding="utf-8")
                run_local(["ffmpeg","-v","error","-y","-nostdin","-f","concat","-safe","1","-protocol_whitelist","file,pipe","-i",seq,"-vf",fit(w,h)+",fps=24","-frames:v",str(scene["frame_count"]),"-an","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",tmp],remaining(deadline))
        if src:
            run_local(["ffmpeg","-v","error","-y","-nostdin","-protocol_whitelist","file,pipe",*args,"-vf",fit(w,h)+",fps=24","-frames:v",str(scene["frame_count"]),"-an","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",tmp],remaining(deadline))
        decode(tmp,remaining(deadline));details=motion_stats(tmp,remaining(deadline))
        if details["frames"]!=scene["frame_count"]:raise StudioError("Decoded scene frame count mismatch")
        os.replace(tmp,out);write_receipt(receipt,out,input_digest,details);return out,details,False
    finally:
        if tmp.exists():tmp.unlink()

def render_job(plan,root:Path,out_root:Path,timeout=1200,rife=None,rife_model=None):
    plan=validate_plan(plan,root)
    folder=Path(out_root).resolve()/plan["id"];folder.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+timeout;start=time.monotonic()
    with job_lock(folder):
        artifacts=[];stages=[]
        for scene in plan["scenes"]:
            path,details,reused=render_scene(scene,root,folder,plan["size"],deadline,rife,rife_model)
            artifacts.append(path);stages.append({"scene":scene["id"],"reused":reused,**details})
        final=folder/("preview.mp4" if plan["preview"] else "review-required.mp4")
        receipt=folder/("preview.receipt.json" if plan["preview"] else "review.receipt.json")
        d=stable_hash({"plan":plan,"artifacts":[sha(x) for x in artifacts]})
        hit=load_receipt(receipt,final,d)
        if hit:return {"status":"preview_ready" if plan["preview"] else "technical_ready_review_required","file":str(final),"reused":True,**hit["details"]}
        concat=folder/"scenes.ffconcat";concat.write_text("ffconcat version 1.0\n"+"".join(f"file '{p.name}'\n" for p in artifacts),encoding="utf-8")
        args=["-f","concat","-safe","1","-protocol_whitelist","file,pipe","-i",concat]
        frames=sum(s["frame_count"] for s in plan["scenes"])
        seconds=frames/24
        if plan.get("audio"):
            audio=resolve_asset(root,plan["audio"]["file"]);meta=probe(audio,remaining(deadline))
            if not meta["audio"] or abs(meta["duration"]-seconds)>.35:raise StudioError("Audio must match total planned scene duration; no automatic stretching")
            args+=["-protocol_whitelist","file,pipe","-i",audio,"-map","0:v:0","-map","1:a:0","-af","apad","-t",f"{seconds:.6f}","-c:a","aac","-b:a","160k"]
        else:args+=["-an"]
        tmp=tmp_path(final)
        try:
            run_local(["ffmpeg","-v","error","-y","-nostdin",*args,"-c:v","copy","-movflags","+faststart",tmp],remaining(deadline))
            decode(tmp,remaining(deadline));checks=probe(tmp,remaining(deadline));ms=motion_stats(tmp,remaining(deadline))
            if ms["frames"]!=frames or bool(checks["audio"])!=bool(plan.get("audio")):raise StudioError("Final frame/audio stream validation failed")
            if checks["video"]["r_frame_rate"]!="24/1":raise StudioError("Final frame rate mismatch")
            if (checks["video"]["width"],checks["video"]["height"])!=tuple(plan["size"]):raise StudioError("Final size mismatch")
            os.replace(tmp,final)
            details={"scenes":stages,"seconds":seconds,"frames":frames,"elapsed_seconds":round(time.monotonic()-start,3),"creative_review_required":True,"publish_authorized":False,**ms}
            write_receipt(receipt,final,d,details)
            return {"status":"preview_ready" if plan["preview"] else "technical_ready_review_required","file":str(final),"reused":False,**details}
        finally:
            if tmp.exists():tmp.unlink()

def run_queue(plan_paths,out_root,budget_seconds,rife=None,rife_model=None):
    if budget_seconds<0:raise StudioError("Negative time budget")
    deadline=time.monotonic()+budget_seconds;results=[]
    for i,p in enumerate(plan_paths):
        if remaining(deadline)<=0:
            results.extend({"plan":str(x),"status":"deferred"} for x in plan_paths[i:]);break
        start=time.monotonic();p=Path(p)
        try:
            r=render_job(json.loads(p.read_text(encoding="utf-8")),p.parent,Path(out_root),remaining(deadline),rife,rife_model)
            results.append({"plan":str(p),**r})
        except (StudioError,OSError,ValueError) as e:
            results.append({"plan":str(p),"status":"held","reason":str(e),"elapsed_seconds":round(time.monotonic()-start,3)})
    summary={"completed":sum(x["status"] in {"preview_ready","technical_ready_review_required"} for x in results),"publish_ready":0,"deferred":sum(x["status"]=="deferred" for x in results),"held":sum(x["status"]=="held" for x in results),"results":results}
    return summary
