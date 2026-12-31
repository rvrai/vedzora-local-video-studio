import tempfile,unittest
from pathlib import Path
from vedzora_studio.core import sha,StudioError
from vedzora_studio.curated import compile_curated_plan
class CuratedTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  (self.root/'clip.mp4').write_bytes(b'known original motion file')
  (self.root/'voice.wav').write_bytes(b'known narration')
  h=sha(self.root/'clip.mp4')
  self.library={'version':1,'clips':[{'id':'clip1','style':'cartoon','action_id':'plant-seed','character_ids':['father','boy'],'file':'clip.mp4','sha256':h,'frames':96,'rights':'owned-original','review':{'state':'approved','reviewed_sha256':h,'reviewer':'local human curator'}}]}
  self.request={'id':'garden-story','title':'Garden','style':'cartoon','scenes':[{'id':'first','clip_id':'clip1','action_id':'plant-seed','character_ids':['father','boy'],'frames':96}],'audio':{'file':'voice.wav','kind':'narration','rights':'owned-original'}}
 def tearDown(self):self.tmp.cleanup()
 def test_exact_style_action_character_and_hash_accepts(self):
  v=compile_curated_plan(self.library,self.request,self.root)
  self.assertEqual(v['scenes'][0]['clip'],'clip.mp4');self.assertEqual(v['scenes'][0]['duration'],4);self.assertFalse(v['publish_authorized'])
 def test_review_candidate_or_unreviewed_hash_never_accepted(self):
  for state,digest in [('candidate',self.library['clips'][0]['sha256']),('approved','0'*64)]:
   self.library['clips'][0]['review'].update(state=state,reviewed_sha256=digest)
   with self.assertRaises(StudioError):compile_curated_plan(self.library,self.request,self.root)
 def test_mismatch_never_substitutes_similar_clip(self):
  for key,value in [('action_id','eat-tomato'),('character_ids',['other-boy']),('frames',97),('clip_id','unknown')]:
   old=self.request['scenes'][0][key];self.request['scenes'][0][key]=value
   with self.assertRaises(StudioError):compile_curated_plan(self.library,self.request,self.root)
   self.request['scenes'][0][key]=old
  self.request['style']='anime'
  with self.assertRaises(StudioError):compile_curated_plan(self.library,self.request,self.root)
 def test_modified_clip_is_held(self):
  (self.root/'clip.mp4').write_bytes(b'modified')
  with self.assertRaises(StudioError):compile_curated_plan(self.library,self.request,self.root)
 def test_duplicate_asset_identity_held(self):
  self.library['clips']*=2
  with self.assertRaises(StudioError):compile_curated_plan(self.library,self.request,self.root)
 def test_cli_compiles_only_from_local_verified_manifest(self):
  import json,subprocess,sys
  a=self.root/'library.json';b=self.root/'selection.json';o=self.root/'plan.json'
  a.write_text(json.dumps(self.library));b.write_text(json.dumps(self.request))
  r=subprocess.run([sys.executable,'-m','vedzora_studio','asset-plan','--library',str(a),'--selection',str(b),'--out',str(o)],capture_output=True,text=True)
  self.assertEqual(r.returncode,0,r.stderr)
  self.assertEqual(json.loads(o.read_text())['scenes'][0]['clip'],'clip.mp4')
