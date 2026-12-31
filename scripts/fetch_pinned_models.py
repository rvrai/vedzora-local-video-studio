"""Explicit, hash-pinned model-only installer. Never downloads/mutates executables."""
import argparse, hashlib, json, urllib.request, os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PINS=json.loads((ROOT/'docs/vedzora-local-model-pins.json').read_text())
def items():
    for m in PINS['gguf']:
        yield ('models/'+m['file'], f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['file']}",m['sha256'],m['size'])
    model_rev='468588286ebb2dd77c25b9771e5d165896538cce'
    tok_rev='73d73390d733dc015140aae0ccd665e54088a30d'
    repo='https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/'
    for name,sha in PINS['additional_exact_files']['kokoro'].items():
        path='onnx/'+name if name.endswith('.onnx') else ('voices/'+name if name.endswith('.bin') else name)
        yield ('models/kokoro/'+name,repo+(tok_rev if name=='tokenizer.json' else model_rev)+'/'+path,sha,None)
    w=PINS['additional_exact_files']['whisper']
    yield (w['path'],'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin',w['sha256'],None)
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def fetch(rel,url,sha,size):
    p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        if (size is None or p.stat().st_size==size) and digest(p)==sha:
            print('VERIFIED existing',rel);return
        raise RuntimeError('Existing file hash/size mismatch; keep it, inspect manually: '+rel)
    tmp=p.with_suffix(p.suffix+'.part')
    if tmp.exists():raise RuntimeError('Prior partial download exists; inspect or remove that partial file manually: '+str(tmp))
    with urllib.request.urlopen(url,timeout=120) as response,tmp.open('xb') as f:
        for chunk in iter(lambda:response.read(1024*1024),b''):f.write(chunk)
    if (size is not None and tmp.stat().st_size!=size) or digest(tmp)!=sha:
        raise RuntimeError('Downloaded model hash/size mismatch. Partial held: '+str(tmp))
    os.replace(tmp,p);print('VERIFIED downloaded',rel)
def main():
    p=argparse.ArgumentParser();p.add_argument('--download',action='store_true');p.add_argument('--accept-model-licenses',action='store_true');a=p.parse_args()
    for rel,url,sha,size in items():
        if a.download:
            if not a.accept_model_licenses:raise SystemExit('Read upstream model licenses, then explicitly pass --accept-model-licenses.')
            fetch(rel,url,sha,size)
        else:print(rel,sha,size or 'size not pinned',url)
if __name__=='__main__':main()
