import unittest,tempfile
from pathlib import Path
from vedzora_studio.agents import LocalChat, plan_topic, validate_story, inspect_scene, inspect_anchor, StudioError
class FakeChat:
 def __init__(self,answers):self.answers=iter(answers);self.roles=[]
 def ask(self,role,prompt,images=()):self.roles.append(role);return next(self.answers)
class AgentTests(unittest.TestCase):
 def test_loopback_only(self):
  for url in ('https://api.openai.com/v1','http://evil.local:8080','http://127.0.0.1:8080@evil.com','http://127.0.0.1:8080/../'):
   with self.assertRaises(StudioError):LocalChat(url)
  LocalChat('http://127.0.0.1:18437')
 def test_roles_share_one_client_and_refer_character_ids(self):
  client=FakeChat([{'title':'Garden','narration':'A child plants a seed.'},
                   {'characters':[{'id':'boy','description':'Yellow shirt blue overalls'}]},
                   {'scenes':[{'id':'seed','character_ids':['c01'],'setting':'garden','action':'plant seed','pose_prompts':['hand above soil','seed touches soil'],'narration':'A child plants a seed.'}]},
                   {'verdict':'pass','reasons':['Action and identity coherent']}])
  r=plan_topic('Planting a seed','cartoon','en',client)
  self.assertEqual(client.roles,['story','character','director','script_qa'])
  self.assertEqual(r['scenes'][0]['character_ids'],['c01'])
 def test_duplicate_model_ids_get_canonical_unique_registry(self):
  client=FakeChat([{'title':'Garden','narration':'A child plants a seed.'},
   {'characters':[{'id':'same','description':'Child in yellow shirt'},{'id':'same','description':'Father in blue shirt'}]},
   {'scenes':[{'id':'bad','character_ids':['c01','c02'],'setting':'garden','action':'plant seed','pose_prompts':['hand over soil','seed touches soil'],'narration':'A child plants a seed.'}]},
   {'verdict':'pass','reasons':['Coherent action']}])
  r=plan_topic('Planting seed','cartoon','en',client)
  self.assertEqual([x['id'] for x in r['characters']],['c01','c02'])
  self.assertEqual(r['scenes'][0]['id'],'s01')
 def test_duplicate_character_descriptions_rejected(self):
  client=FakeChat([{'title':'Garden','narration':'hello'},{'characters':[{'id':'x','description':'same boy'},{'id':'y','description':'same boy'}]}])
  with self.assertRaises(StudioError):plan_topic('Planting seed','cartoon','en',client)
 def test_wrong_language_story_held_before_director(self):
  c=FakeChat([{'title':'Garden','narration':'This is English, not Hindi.'}])
  with self.assertRaises(StudioError):plan_topic('Garden','cartoon','hi',c)
  self.assertEqual(c.roles,['story'])
 def test_wrong_language_scene_and_empty_qa_held(self):
  c=FakeChat([{'title':'बगीचा','narration':'बच्चे ने बीज बोया।'},
   {'characters':[{'id':'x','description':'a boy'}]},
   {'scenes':[{'id':'s','character_ids':['c01'],'setting':'garden','action':'plant','pose_prompts':['hold seed','plant seed'],'narration':'Plant seed'}]}])
  with self.assertRaises(StudioError):plan_topic('Garden','cartoon','hi',c)
  c=FakeChat([{'title':'बगीचा','narration':'बच्चे ने बीज बोया।'},
   {'characters':[{'id':'x','description':'a boy'}]},
   {'scenes':[{'id':'s','character_ids':['c01'],'setting':'garden','action':'plant','pose_prompts':['hold seed','plant seed'],'narration':'बच्चे ने बीज बोया।'}]},
   {'verdict':'pass','reasons':[]}])
  with self.assertRaises(StudioError):plan_topic('Garden','cartoon','hi',c)
 def test_no_characters_invented_by_director(self):
  with self.assertRaises(StudioError):
   validate_story({'title':'x','narration':'hello','characters':[{'id':'boy','description':'a boy'}],
    'scenes':[{'id':'s','character_ids':['unknown'],'setting':'garden','action':'plant','pose_prompts':['a','b'],'narration':'hello'}]})
 def test_anchor_blind_observation_holds_artifact_and_cropping(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"sample.png";p.write_bytes(b"local test fixture")
   for change in ({"visible_artifacts":["text-like watermark"]},{"framing":"cropped"},{"certainty":"uncertain"}):
    obs={"subjects":["child"],"action":"holding fruit","setting":"garden","visible_artifacts":[],"framing":"complete","certainty":"clear",**change}
    c=FakeChat([obs]);r=inspect_anchor(c,"father plants seed","sample.png",Path(d))
    self.assertEqual(r["status"],"held");self.assertEqual(c.roles,["anchor_observe"])
 def test_anchor_expected_action_is_not_disclosed_before_observation(self):
  class RecordChat(FakeChat):
   def __init__(self,a):super().__init__(a);self.prompts=[]
   def ask(self,r,p,images=()):self.prompts.append((p,images));return super().ask(r,p,images)
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"sample.png";p.write_bytes(b"local test fixture")
   c=RecordChat([{"subjects":["two children"],"action":"standing with fruit","setting":"garden","visible_artifacts":[],"framing":"complete","certainty":"clear"},{"verdict":"fail","reasons":["no adult or planting"]}])
   r=inspect_anchor(c,"father plants seed","sample.png",Path(d))
   self.assertNotIn("father plants seed",c.prompts[0][0]);self.assertEqual(c.prompts[1][1],())
   self.assertEqual(r["status"],"held");self.assertFalse(r["publish_authorized"])
 def test_qa_absent_or_unverified_is_hold(self):
  with tempfile.TemporaryDirectory() as d:
   r=inspect_scene(FakeChat([{'verdict':'pass','reasons':['Action and identity coherent']}]),'boy planting',[],Path(d))
   self.assertEqual(r['status'],'held')
if __name__=='__main__':unittest.main()
