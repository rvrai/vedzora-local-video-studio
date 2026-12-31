"""Pinned local executables/weights only. No model downloading in the production pipeline."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json,re,math,os,wave
from .core import StudioError,sha,stable_hash,write_receipt,load_receipt,atomic_json
from .render import run_local,probe,remaining
@dataclass(frozen=True)
class ModelFile:
    path: Path
    expected_sha256: str
    def check(self):
        p=Path(self.path).resolve()
        if not re.fullmatch(r"[0-9a-f]{64}",self.expected_sha256) or not p.is_file() or sha(p)!=self.expected_sha256:
            raise StudioError("Pinned local model is missing or hash mismatch")
        return p

class ImageAdapter:
    def __init__(self,binary,model:ModelFile,threads=4):
        self.binary=Path(binary).resolve();self.model=model;self.threads=min(8,max(1,int(threads)))
    def generate(self,prompt,output,seed,reference=None,timeout=240,width=512,height=320,strength=.56,steps=12,sampler="euler",cfg_scale=7.0):
        if type(seed) is not int or seed<0 or not isinstance(prompt,str) or not prompt.strip() or len(prompt)>2000:raise StudioError("Bounded deterministic image request required")
        if not self.binary.is_file():raise StudioError("Local diffusion binary unavailable")
        p=self.model.check();out=Path(output).resolve();out.parent.mkdir(parents=True,exist_ok=True)
        if width%64 or height%64 or not 256<=width<=768 or not 256<=height<=768 or not 0.1<=strength<=.85 or not 4<=steps<=32 or sampler not in {"euler","euler_a","dpm++2m"} or not 1<=cfg_scale<=12:raise StudioError("Bounded image size/steps/strength required")
        ref=Path(reference).resolve() if reference else None
        if ref is not None and not ref.is_file():raise StudioError("Reference image missing")
        inp=stable_hash({"model":self.model.expected_sha256,"exe":sha(self.binary),"prompt":prompt,"seed":seed,"ref":sha(ref) if ref else None,"size":[width,height],"strength":strength,"steps":steps,"sampler":sampler,"cfg_scale":cfg_scale})
        rec=out.with_suffix(".receipt.json");hit=load_receipt(rec,out,inp)
        if hit:return out
        tmp=out.with_name(out.stem+".part.png")
        cmd=[self.binary,"-M","img_gen","-m",p,"-p",prompt,"-n","distorted face, extra fingers, duplicate person, cropped head, disembodied limbs, text, watermark","-W",str(width),"-H",str(height),"-s",str(seed),"--steps",str(steps),"--sampling-method",sampler,"--cfg-scale",str(cfg_scale),"-t",str(self.threads),"-o",tmp]
        if ref:cmd.extend(["-i",ref,"--strength",str(strength)])
        try:
            run_local(cmd,timeout)
            q=probe(tmp,30)
            if not q["video"] or (q["video"]["width"],q["video"]["height"])!=(width,height):raise StudioError("Local image shape invalid")
            os.replace(tmp,out);write_receipt(rec,out,inp,{"kind":"local-image","creative_review_required":True});return out
        finally:
            if tmp.exists():tmp.unlink()

class KokoroAdapter:
    def __init__(self,python,model_dir,model_pins:dict[str,str],voice="hf_beta"):
        self.python=Path(python).absolute();self.model_dir=Path(model_dir).resolve();self.pins=dict(model_pins);self.voice=voice
    def speak(self,text,output,timeout=180):
        if not self.python.is_file():raise StudioError("Local Python TTS environment unavailable")
        required={"model_quantized.onnx","tokenizer.json",self.voice+".bin"}
        if not required<=self.pins.keys():raise StudioError("Incomplete local Kokoro weight/tokenizer pins")
        for name in required:ModelFile(self.model_dir/name,self.pins[name]).check()
        if not isinstance(text,str) or not text.strip() or len(text)>1100:raise StudioError("Bounded local narration required")
        o=Path(output).resolve();o.parent.mkdir(parents=True,exist_ok=True)
        d=stable_hash({"text":text,"voice":self.voice,"pins":{k:self.pins[k] for k in sorted(required)},"version":1})
        rec=o.with_suffix(".receipt.json")
        hit=load_receipt(rec,o,d)
        if hit:return o,hit["details"]["seconds"]
        t=o.with_suffix(".txt");t.write_text(text,encoding="utf-8")
        tmp=o.with_name(o.stem+".part.wav");src=Path(__file__).with_name("tts_kokoro.py")
        try:
            r=run_local([self.python,src,"--model-dir",self.model_dir,"--text-file",t,"--out",tmp,"--voice",self.voice],timeout)
            v=json.loads(r.stdout.splitlines()[-1])
            with wave.open(str(tmp),"rb") as w:
                sec=w.getnframes()/w.getframerate()
                if w.getnchannels()!=1 or w.getsampwidth()!=2 or sec<=0 or abs(sec-float(v["seconds"]))>.001:raise StudioError("Invalid TTS audio")
            os.replace(tmp,o);write_receipt(rec,o,d,{"seconds":sec,"kind":"local-narration","creative_review_required":True});return o,sec
        finally:
            if tmp.exists():tmp.unlink()

class AceOriginalSongAdapter:
    """Only original song requests or exact user-authorized material; no external sources."""
    def __init__(self,binary,model_dir,pins:dict[str,str]):
        self.binary=Path(binary).resolve();self.model_dir=Path(model_dir).resolve();self.pins=dict(pins)
    def synthesize(self,request,request_path,timeout=2400):
        if not self.binary.is_file() or not self.pins:raise StudioError("Local ACE-Step runtime unavailable")
        for name,d in self.pins.items():ModelFile(self.model_dir/name,d).check()
        if request.get("original_composition") is not True or request.get("reference_audio") or request.get("target_song"):raise StudioError("Only independently original composition or separately authorized supplied input")
        if not isinstance(request.get("lyrics"),str) or not request["lyrics"].strip():raise StudioError("Original lyrics required")
        # Caller sets original music request, exact parameters limited to model schema.
        allowed={"caption","lyrics","duration","bpm","keyscale","timesignature","vocal_language","seed","inference_steps","guidance_scale","shift","output_format","synth_model","use_cot_caption","synth_batch_size"}
        spec={k:v for k,v in request.items() if k in allowed};spec["synth_batch_size"]=1;spec["output_format"]="wav16"
        p=Path(request_path).resolve();p.parent.mkdir(parents=True,exist_ok=True);atomic_json(p,spec)
        run_local([self.binary,"--models",self.model_dir,"--request",p,"--vae-chunk","512","--vae-overlap","64"],timeout)
        out=p.with_name(p.stem+"0.wav")
        if not out.is_file() or probe(out)["audio"] is None:raise StudioError("Actual local song missing")
        return out

class WhisperAdapter:
    def __init__(self,binary,binary_sha256,model:ModelFile):
        self.binary=Path(binary).resolve();self.binary_sha256=binary_sha256;self.model=model
    def transcribe(self,audio,out_prefix,timeout=180,language="hi"):
        if not self.binary.is_file() or sha(self.binary)!=self.binary_sha256:raise StudioError("Local ASR binary pin mismatch")
        m=self.model.check();a=Path(audio).resolve();o=Path(out_prefix).resolve()
        if not a.is_file() or language not in {"hi","en"}:raise StudioError("Local ASR input unavailable")
        # Whisper accepts WAV; convert locally with exact sample rate, no network.
        wav=o.with_suffix(".16k.wav")
        run_local(["ffmpeg","-nostdin","-v","error","-y","-protocol_whitelist","file,pipe","-i",a,"-ar","16000","-ac","1","-c:a","pcm_s16le",wav],min(60,timeout))
        run_local([self.binary,"-m",m,"-f",wav,"-l",language,"-t","4","-otxt","-of",o],timeout)
        tr=o.with_suffix(".txt")
        if not tr.is_file():raise StudioError("ASR transcript unavailable")
        text=tr.read_text(encoding="utf-8").strip()
        if not text:raise StudioError("ASR returned empty transcript")
        return {"transcript":text,"audio_sha256":sha(a),"model_sha256":self.model.expected_sha256,"confidence":"not a pronunciation certificate"}
