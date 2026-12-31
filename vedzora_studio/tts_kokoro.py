"""Local Hindi Kokoro ONNX process. No remote synthesis or voice cloning."""
import argparse,json,re,wave,hashlib
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument("--model-dir",required=True);p.add_argument("--text-file",required=True);p.add_argument("--out",required=True);p.add_argument("--voice",choices=["hf_alpha","hf_beta","hm_omega","hm_psi"],default="hf_beta");p.add_argument("--speed",type=float,default=.96);a=p.parse_args()
    import numpy as np
    import onnxruntime as ort
    from misaki.espeak import EspeakG2P
    m=Path(a.model_dir);txt=Path(a.text_file).read_text(encoding="utf-8").strip()
    if not txt or len(txt)>1100 or not .8<=a.speed<=1.15:raise ValueError("Bounded narration required")
    vocab=json.loads((m/"tokenizer.json").read_text())["model"]["vocab"]
    if not all(vocab.get(k)==v for k,v in {"$":0,".":4," ":16,"a":43,"ʈ":132,"ʰ":162,"ᵻ":177}.items()):raise ValueError("Unexpected tokenizer")
    opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
    engine=ort.InferenceSession(str(m/"model_quantized.onnx"),sess_options=opts,providers=["CPUExecutionProvider"])
    phon=EspeakG2P(language="hi");voice=np.fromfile(m/(a.voice+".bin"),dtype=np.float32).reshape(-1,1,256)
    chunks=[]
    for part in re.split(r"(?<=[।.!?])\s+",txt):
        if not part.strip():continue
        ps,_=phon(part.strip().replace("।","."))
        unknown=sorted(set(c for c in ps if c not in vocab))
        ids=[vocab[c] for c in ps if c in vocab]
        if not 0<len(ids)<=510 or len(ids)>=len(voice):raise ValueError("Invalid phoneme length")
        if unknown:raise ValueError("Unknown phonemes: "+str(unknown))
        y=engine.run(None,{"input_ids":np.array([[0,*ids,0]],dtype=np.int64),"style":voice[len(ids)],"speed":np.array([a.speed],dtype=np.float32)})[0].reshape(-1)
        if not np.isfinite(y).all() or np.max(np.abs(y))<1e-4:raise ValueError("Silent/invalid synthesis")
        peak=np.max(np.abs(y));y=y*min(1.,.82/float(peak));chunks.extend([y,np.zeros(2880,dtype=np.float32)])
    if not chunks:raise ValueError("No narration")
    y=np.concatenate(chunks);pcm=np.rint(y*32767).clip(-32766,32766).astype('<i2')
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    with wave.open(str(out),"wb") as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(pcm.tobytes())
    print(json.dumps({"seconds":len(y)/24000,"peak":float(np.max(np.abs(y))),"voice":a.voice,"sha256":hashlib.sha256(out.read_bytes()).hexdigest(),"quality":"technical_only"}))
if __name__=="__main__":main()
