import json, tempfile, subprocess, unittest, shutil
from pathlib import Path
from vedzora_studio.render import render_job, probe, StudioError, run_queue
@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg and ffprobe required")
class RenderTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  # Original synthetic moving pixels. No music/media from upstream.
  subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','1','-c:v','libx264','-pix_fmt','yuv420p',str(self.root/'clip.mp4')],check=True)
  self.plan={"id":"sandbox","title":"Synthetic","style":"cartoon","preview":True,"scenes":[{"id":"walk","duration":1,"clip":"clip.mp4","rights":"owned-original"}]}
 def tearDown(self):self.tmp.cleanup()
 def test_render_and_resume(self):
  out=render_job(self.plan,self.root,self.root/'out',timeout=60)
  self.assertEqual(out["status"],"preview_ready")
  p=Path(out["file"]);self.assertTrue(p.exists())
  self.assertEqual(probe(p)["video"]["r_frame_rate"],"24/1")
  t=p.stat().st_mtime_ns
  again=render_job(self.plan,self.root,self.root/'out',timeout=60)
  self.assertTrue(again["reused"]);self.assertEqual(t,p.stat().st_mtime_ns)
 def test_short_input_fails_closed(self):
  self.plan["scenes"][0]["duration"]=3
  with self.assertRaises(StudioError):render_job(self.plan,self.root,self.root/'out',timeout=60)
 def test_batch_stops_at_expired_budget(self):
  plan=self.root/'plan.json';plan.write_text(json.dumps(self.plan))
  r=run_queue([plan],self.root/'out',0)
  self.assertEqual(r["completed"],0);self.assertEqual(r["deferred"],1)
if __name__=="__main__":unittest.main()
