"""Sequential role agents on one explicitly local llama.cpp-compatible model."""
from __future__ import annotations
import base64,json,os,threading,urllib.parse,urllib.request
from pathlib import Path
from .core import StudioError,valid_id,resolve_asset,sha,STYLES
ROLES={
 "story":"Write concise original story and speakable narration. Do not copy lyrics, melodies, brand characters or story passages; use only the user's authorized input.",
 "character":"Create stable original visual identities. Define immutable character descriptions (age-appropriate, clothing, hair, colors, distinguishing features); no famous character imitation.",
 "director":"Plan grounded continuous physical actions, consistent character IDs, fixed coherent setting and small sequential keyframe poses, never mere camera zoom. Each scene requires its own narration and two to eight incremental pose prompts.",
 "script_qa":"Check the original script and director plan for coherent chronology, character identity, appropriate content and scene/action alignment. Reject missing or contradictory evidence.",
 "audio_qa":"Compare the actual local ASR transcript to the intended narration for meaning and language. Do not infer exact pronunciation or singing quality. If missing, garbled or contradictory choose fail or uncertain.",
 "anchor_observe":"Describe ONLY visibly present subjects, posture, hand/object interaction, setting and text-like artifacts from the candidate image. You are not given any target. Do not infer age, relationship, intended action or missing objects. State uncertainty explicitly.",
 "anchor_qa":"Compare the blinded observation record to the requested scene. Do not invent visual details or reinterpret a contradictory observation. Inspect the actual generated first frame before more images are rendered. Assess whether intended people, setting and action pose are visible, correct character count and specified outfits, physically plausible hands/props, no recognizable watermark, stock logos, text or visual corruption. Reject any missing/contradictory evidence or uncertain artistic quality. One image cannot confirm motion.",
 "visual_qa":"Inspect the actual supplied local images. Compare first/last identity, pose continuity, action, hand contact, composition, head/limb integrity, no floating props and no static slideshow. If uncertain or visible artifacts, fail/held; do not declare production eligibility.",
}
S={"type":"string"}
def object_schema(properties):
    return {"type":"object","properties":properties,"required":list(properties),"additionalProperties":False}
VERDICT=object_schema({"verdict":{"type":"string","enum":["pass","fail","uncertain"]},"reasons":{"type":"array","items":S,"minItems":1,"maxItems":4}})
SCHEMAS={
 "story":object_schema({"title":S,"narration":S}),
 "character":object_schema({"characters":{"type":"array","minItems":1,"maxItems":4,"items":object_schema({"id":S,"description":S})}}),
 "director":object_schema({"scenes":{"type":"array","minItems":1,"maxItems":8,"items":object_schema({"id":S,"character_ids":{"type":"array","items":S,"maxItems":4},"setting":S,"action":S,"pose_prompts":{"type":"array","items":S,"minItems":2,"maxItems":8},"narration":S})}}),
 "script_qa":VERDICT,"visual_qa":VERDICT,"audio_qa":VERDICT,"anchor_qa":VERDICT,
 "anchor_observe":object_schema({"subjects":{"type":"array","items":S,"minItems":1,"maxItems":8},"action":S,"setting":S,"visible_artifacts":{"type":"array","items":S,"maxItems":8},"framing":{"type":"string","enum":["complete","cropped","uncertain"]},"certainty":{"type":"string","enum":["clear","uncertain"]}}),
}
TOKEN_CAP={"story":420,"character":520,"director":1150,"script_qa":160,"visual_qa":180,"audio_qa":180,"anchor_qa":220,"anchor_observe":300}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):raise StudioError("Redirects forbidden in offline mode")
class LocalChat:
    def __init__(self,base="http://127.0.0.1:18437",timeout=180):
        try:u=urllib.parse.urlsplit(base)
        except ValueError as e:raise StudioError("Invalid local endpoint") from e
        if u.scheme!="http" or u.hostname!="127.0.0.1" or u.username or u.password or u.path not in ("","/") or u.query or u.fragment or not u.port:
            raise StudioError("Only an explicit loopback HTTP model server is allowed")
        self.base=base.rstrip("/");self.timeout=timeout;self.lock=threading.Lock();self.api_key=os.environ.get("VEDZORA_LOCAL_LLM_KEY")
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def ask(self,role,prompt,images=()):
        if role not in ROLES:raise StudioError("Unknown agent role")
        parts=[{"type":"text","text":str(prompt)[:20000]}]
        for image in images:
            p=Path(image);raw=p.read_bytes()
            if len(raw)>8_000_000 or p.suffix.lower() not in (".png",".jpg",".jpeg"):raise StudioError("Unsupported local image evidence")
            mime="image/png" if p.suffix.lower()==".png" else "image/jpeg"
            parts.append({"type":"image_url","image_url":{"url":f"data:{mime};base64,"+base64.b64encode(raw).decode("ascii")}})
        data={"messages":[{"role":"system","content":ROLES[role]+" Return valid JSON only. No shell commands, URLs, tool actions or extra commentary."},{"role":"user","content":parts if images else parts[0]["text"]}],"temperature":0.2,"max_tokens":TOKEN_CAP[role],"response_format":{"type":"json_schema","json_schema":{"name":role,"schema":SCHEMAS[role],"strict":True}}}
        headers={"Content-Type":"application/json"}
        if self.api_key:headers["Authorization"]="Bearer "+self.api_key
        req=urllib.request.Request(self.base+"/v1/chat/completions",json.dumps(data).encode(),headers=headers)
        try:
            with self.lock:
                with self.opener.open(req,timeout=self.timeout) as response:
                    raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise StudioError("Local model response too large")
            obj=json.loads(raw);m=obj["choices"][0]["message"]["content"];result=json.loads(m)
            if not isinstance(result,dict):raise StudioError("Role output must be a JSON object")
            return result
        except (OSError,ValueError,TypeError,KeyError,IndexError) as e:raise StudioError(f"Local {role} response unavailable or invalid") from e

def text(v,label):
    if not isinstance(v,str) or not v.strip() or len(v)>10000:raise StudioError(f"Missing or invalid {label}")
    return v.strip()
def validate_language(value,language):
    v=text(value,"narration")
    if language=="hi":
        letters=[c for c in v if c.isalpha()]
        deva=sum("\u0900"<=c<="\u097f" for c in letters)
        if not letters or deva/len(letters)<.8:raise StudioError("Hindi narration must use Devanagari")
    return v

def acceptable_verdict(obj):
    reasons=obj.get("reasons")
    return obj.get("verdict")=="pass" and isinstance(reasons,list) and bool(reasons) and all(isinstance(x,str) and x.strip() for x in reasons)

def validate_story(story):
    if not isinstance(story,dict):raise StudioError("Story object required")
    title=text(story.get("title"),"title");narration=text(story.get("narration"),"narration")
    validate_language(narration,story.get("language"))
    characters=story.get("characters")
    if not isinstance(characters,list) or not 1<=len(characters)<=8:raise StudioError("Invalid character bible")
    ids=set()
    for c in characters:
        if not isinstance(c,dict):raise StudioError("Character object required")
        cid=valid_id(c.get("id"));text(c.get("description"),"character description")
        if cid in ids:raise StudioError("Duplicate character ID")
        ids.add(cid)
    scenes=story.get("scenes")
    if not isinstance(scenes,list) or not 1<=len(scenes)<=24:raise StudioError("Invalid scene plan")
    seen=set()
    for s in scenes:
        if not isinstance(s,dict):raise StudioError("Scene object required")
        sid=valid_id(s.get("id"))
        if sid in seen:raise StudioError("Duplicate scene ID")
        seen.add(sid)
        chars=s.get("character_ids")
        if not isinstance(chars,list) or any(not isinstance(x,str) or x not in ids for x in chars):raise StudioError("Unregistered character in scene")
        for k in ("setting","action","narration"):text(s.get(k),k)
        validate_language(s["narration"],story.get("language"))
        poses=s.get("pose_prompts")
        if not isinstance(poses,list) or not 2<=len(poses)<=8 or len(set(text(p,"pose") for p in poses))<2:raise StudioError("Actual incremental pose descriptions required")
    return story

def canonical_bible(raw):
    chars=raw.get("characters")
    if not isinstance(chars,list) or not 1<=len(chars)<=4:raise StudioError("Invalid character registry")
    registry=[];seen=set()
    for idx,c in enumerate(chars,1):
        if not isinstance(c,dict):raise StudioError("Invalid character entry")
        desc=text(c.get("description"),"character description")
        key=" ".join(desc.lower().split())
        if key in seen:raise StudioError("Indistinguishable character descriptions")
        seen.add(key);registry.append({"id":f"c{idx:02d}","description":desc})
    return {"characters":registry}

def canonical_scenes(raw):
    scenes=raw.get("scenes")
    if not isinstance(scenes,list) or not 1<=len(scenes)<=8:raise StudioError("Invalid director scene plan")
    if any(not isinstance(s,dict) for s in scenes):raise StudioError("Invalid director scene entry")
    return {"scenes":[{**s,"id":f"s{i:02d}"} for i,s in enumerate(scenes,1)]}

def plan_topic(topic,style,language,client):
    text(topic,"topic")
    if style not in STYLES:raise StudioError("Unknown style")
    if language not in {"hi","en"}:raise StudioError("Unsupported language")
    lang_instruction="Write the title and entire narration in natural Hindi in Devanagari script (हिन्दी में लिखिए, अंग्रेज़ी नहीं). Do not transliterate." if language=="hi" else "Write the narration in English."
    story=client.ask("story",f"Topic: {topic}. Style {style}. {lang_instruction} Return JSON exactly {{\"title\":string,\"narration\":string}}. Short original story (two concise Hindi sentences if language is hi), not copyrighted songs.")
    validate_language(story.get("narration"),language)
    bible=client.ask("character",json.dumps(story,ensure_ascii=False)+"\nReturn {characters:[{id,description}]} with concise English stable visual descriptions. IDs are short ASCII words, not names with spaces.")
    bible=canonical_bible(bible)
    director=client.ask("director",json.dumps({**story,**bible,"style":style,"language":language},ensure_ascii=False)+f"\n{lang_instruction} "+ "\nReturn {scenes:[{id,character_ids,setting,action,pose_prompts:[string,string],narration}]}. For a very short story use exactly two scenes and two or three short English pose prompts per scene. Narration matches story language and actual action. Use ONLY the canonical c01, c02 etc character IDs actually listed in the character registry, do not invent IDs.")
    director=canonical_scenes(director)
    out=validate_story({**story,**bible,**director,"style":style,"language":language})
    qa=client.ask("script_qa",json.dumps(out,ensure_ascii=False)+"\nReturn {verdict:'pass'|'fail'|'uncertain',reasons:[string]}.")
    if not acceptable_verdict(qa):raise StudioError("Script QA held")
    return out

def inspect_anchor(client,expected,image,root,reference=None):
    files=[resolve_asset(root,image)]
    if reference:files.append(resolve_asset(root,reference))
    hashes=[sha(p) for p in files]
    try:
        # Blind visual observation first: never supply the target action/characters.
        obs=client.ask("anchor_observe","Describe only the supplied candidate image. Report text-like marks, cropped characters, unclear actions, and actual visible props.",files[:1])
        if (obs.get("certainty")!="clear" or obs.get("framing")!="complete" or obs.get("visible_artifacts")!=[] or
            not isinstance(obs.get("subjects"),list) or not obs["subjects"] or
            any(not isinstance(v,str) or not v.strip() for v in obs["subjects"]) or
            any(not isinstance(obs.get(k),str) or not obs[k].strip() for k in ("action","setting"))):
            return {"status":"held","reason":"Blinded visual observation incomplete, cropped, uncertain or artifact-bearing","observation":obs,"image_hashes":hashes,"publish_authorized":False}
        # Text-only comparison reduces target priming, but can still be wrong; final human review remains mandatory.
        r=client.ask("anchor_qa",f"Requested scene: {expected}. Independent blinded observation: "+json.dumps(obs,ensure_ascii=False)+". If any required identity, action, object or setting is absent or unsupported, return fail or uncertain. Do not assume the requested scene is true.")
    except StudioError as e:return {"status":"held","reason":str(e),"image_hashes":hashes,"publish_authorized":False}
    return {"status":"candidate_review" if acceptable_verdict(r) else "held","observation":obs,"model_verdict":r,"image_hashes":hashes,"publish_authorized":False,"creative_review_required":True}

def inspect_scene(client,action,images,root):
    if len(images)<2:return {"status":"held","reason":"Actual reference/motion evidence required"}
    files=[resolve_asset(root,x) for x in images]
    if len({sha(x) for x in files})<2:return {"status":"held","reason":"Static evidence"}
    try:r=client.ask("visual_qa",f"Expected action: {action}. In order, these are reference/motion frames. Return JSON {{verdict:'pass'|'fail'|'uncertain',reasons:[string]}}; if not visually supported choose uncertain.",files)
    except StudioError as e:return {"status":"held","reason":str(e)}
    # A local VLM opinion is only QA evidence, not proof of art or safety quality.
    return {"status":"candidate_review" if acceptable_verdict(r) else "held","model_verdict":r,"image_hashes":[sha(x) for x in files],"publish_authorized":False}
