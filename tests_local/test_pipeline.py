import tempfile,unittest,json
from pathlib import Path
from vedzora_studio.pipeline import validate_config, synthesize_plan, StudioError
class PipelineTests(unittest.TestCase):
 def test_image_profile_controls_are_bounded(self):
  from vedzora_studio.pipeline import image_profile
  self.assertEqual(image_profile({"width":512,"height":512,"steps":16,"sampler":"euler_a","cfg_scale":7})["steps"],16)
  for value in ({"width":513},{"sampler":"external"},{"steps":80},{"strength":1},{"cfg_scale":float("nan")}):
   with self.assertRaises(StudioError):image_profile(value)
 def test_no_cloud_config(self):
  with self.assertRaises(StudioError):validate_config({"llm":{"endpoint":"https://example.com"},"cloud_fallback":True})
 def test_missing_local_models_fail(self):
  with self.assertRaises(StudioError):validate_config({"llm":{"binary":"missing"}})
 def test_scene_prompt_includes_locked_character_description(self):
  from vedzora_studio.pipeline import scene_prompt
  story={"style":"cartoon","characters":[{"id":"kid","description":"yellow shirt and black hair"}]}
  scene={"character_ids":["kid"],"setting":"garden","action":"plants seed"}
  self.assertIn("yellow shirt and black hair",scene_prompt(story,scene,"hand over soil"))
 def test_anchor_rejection_stops_before_expensive_pose_generation(self):
  import time
  class MockImage:
   calls=[]
   def generate(self,prompt,path,*a,**kw):
    self.calls.append(path);path.write_bytes(b"generated candidate")
  class MockTTS:
   def speak(self,text,path,timeout):return path,1.0
  story={"title":"बगीचा","narration":"बीज बोया।","style":"cartoon","language":"hi","characters":[{"id":"c01","description":"boy in yellow"}],"scenes":[{"id":"s01","character_ids":["c01"],"setting":"garden","action":"plant seed","pose_prompts":["seed in hand","seed in soil"],"narration":"बीज बोया।"}]}
  with tempfile.TemporaryDirectory() as td:
   image=MockImage()
   def reject(*args):return {"status":"held","model_verdict":{"verdict":"fail","reasons":["wrong pose"]}}
   with self.assertRaises(StudioError):synthesize_plan(story,"test",td,image,MockTTS(),time.monotonic()+20,anchor_gate=reject)
   self.assertEqual(len(image.calls),1)
   self.assertTrue((Path(td)/"s01"/"anchor-review.json").is_file())
 def test_frame_aligned_caption_track(self):
  from vedzora_studio.pipeline import make_captions
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"captions.srt"
   make_captions([("बच्चे ने बीज बोया।",25),("फिर पानी दिया।",23)],p)
   s=p.read_text()
   self.assertIn("00:00:00,000 --> 00:00:01,041",s)
   self.assertIn("00:00:01,041 --> 00:00:02,000",s)
   self.assertIn("फिर पानी दिया।",s)
   with self.assertRaises(StudioError):make_captions([("bad",0)],p)
if __name__=='__main__':unittest.main()
