"""Behavioral browser checks. Skipped if a Chromium runtime is unavailable."""
import copy, importlib.util, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('pipeline_motion',ROOT/'scripts/pipeline.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

class Motion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
            cls.pw=sync_playwright().start()
            cls.browser=p.launch(cls.pw)
        except Exception as exc:
            if hasattr(cls,'pw'):cls.pw.stop()
            raise unittest.SkipTest('Browser unavailable: '+str(exc))
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.pw.stop()
    def prepare(self,name,out):
        d=p.read(ROOT/f'examples/{name}.json');tl={'total':54,'scenes':[]}
        for i,s in enumerate(d['scenes']):tl['scenes'].append(dict(copy.deepcopy(s),start=i*9,duration=9,captions=[]))
        p.prepare_page(d,ROOT/f'examples/{name}.json',out,tl)
        page=self.browser.new_page();page.goto((out/'index.html').as_uri());page.evaluate('ready()')
        self.addCleanup(page.close)
        return d,tl,page
    def test_all_builtin_examples_have_subject_motion(self):
        for name in ['oil','thermal','mesh','mri']:
            with self.subTest(name=name),tempfile.TemporaryDirectory() as tmp:
                out=Path(tmp);d,tl,page=self.prepare(name,out)
                p.motion_review(page,d,tl,out)
                self.assertTrue(p.read(out/'motion-check.json')['passed'])
    def test_frozen_subject_rejected_despite_public_background_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);d,tl,page=self.prepare('mri',out)
            page.evaluate('window.drawMRI=(v,t)=>{panel(100,450,500,400);text("Frozen subject",350,650,30)}')
            with self.assertRaisesRegex(ValueError,'Static mechanism'):p.motion_review(page,d,tl,out)
    def test_custom_subject_region_detects_moving_and_static_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);d=p.read(ROOT/'examples/mesh.json')
            d['animation_script']='@skill/examples/custom-animation.js'
            for s in d['scenes'][:3]:s['visual']={'type':'custom','key':'sieve','motion_region':[100,430,520,460],'demonstration':'较小颗粒穿过筛孔，大颗粒被筛网截留，展示尺寸筛分。'}
            d['cover']['visual']='custom';p.validate(d)
            tl={'total':54,'scenes':[dict(copy.deepcopy(s),start=i*9,duration=9,captions=[]) for i,s in enumerate(d['scenes'])]}
            p.prepare_page(d,ROOT/'examples/mesh.json',out,tl)
            page=self.browser.new_page();self.addCleanup(page.close);page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            p.motion_review(page,d,tl,out)
            page.evaluate('window.drawPatentCustom=(v,t)=>{panel(120,460,470,400)}')
            with self.assertRaisesRegex(ValueError,'Static mechanism'):p.motion_review(page,d,tl,out)
    def test_header_title_no_footer_and_cta_phone_only(self):
        import base64, io, numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);d,tl,page=self.prepare('mesh',out)
            self.assertEqual(page.evaluate('audit()'),[])
            self.assertEqual(page.evaluate('headerTitleLines()'),[d['title']])
            # Verify bottom area (where patent number & progress bar used to be) matches pure background.
            draw_b64=page.evaluate('()=>{draw(3);return c.toDataURL("image/png").split(",")[1]}')
            bg_b64=page.evaluate('()=>{g.setTransform(1.5,0,0,1.5,0,0);bg(3*(P.playback_speed??1.5));return c.toDataURL("image/png").split(",")[1]}')
            a_draw=np.asarray(Image.open(io.BytesIO(base64.b64decode(draw_b64))).convert('RGB').crop((0,1725,1080,1860)),dtype=int)
            a_bg=np.asarray(Image.open(io.BytesIO(base64.b64decode(bg_b64))).convert('RGB').crop((0,1725,1080,1860)),dtype=int)
            self.assertLessEqual(int(np.max(np.abs(a_draw-a_bg))),6)
            # Verify CTA ignores email even if present in legacy configs and handles long titles & college names.
            d['title']='一种面向极端复杂工业工况的高精度多物理场耦合智能在线监测与自适应调控方法研究'
            d['closing_lines']=['一种面向极端复杂工业工况的高精度','多物理场耦合智能在线监测与','自适应调控方法研究']
            d['contact']={'label':'厦门大学智能制造学院（萨本栋微米纳米科学技术研究院）','person':'胡老师','phone':'0592-2186896','email':'ignored@xmu.edu.cn','source_id':'handbook'}
            p.validate(d);p.prepare_page(d,ROOT/'examples/mesh.json',out,tl)
            page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            self.assertEqual(page.evaluate('audit()'),[])
            self.assertEqual(len(page.evaluate('headerTitleLines()')),2)
            def snap_arr(t):
                raw=page.evaluate('(t)=>{draw(t);return c.toDataURL("image/png").split(",")[1]}',t)
                return np.asarray(Image.open(io.BytesIO(base64.b64decode(raw))).convert('RGB'),dtype=int)
            with_email=snap_arr(50)
            d['contact'].pop('email');p.prepare_page(d,ROOT/'examples/mesh.json',out,tl)
            page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            without_email=snap_arr(50)
            self.assertLessEqual(int(np.max(np.abs(with_email-without_email))),6)
            # Inline "胡老师 0592-2186896" renders identically to separate person+phone fields.
            d['contact']={'label':'厦门大学智能制造学院（萨本栋微米纳米科学技术研究院）','phone':'胡老师 0592-2186896','source_id':'handbook'}
            p.validate(d);p.prepare_page(d,ROOT/'examples/mesh.json',out,tl)
            page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            inline_person=snap_arr(50)
            self.assertLessEqual(int(np.max(np.abs(without_email-inline_person))),6)
    def test_playback_speed_scales_animation(self):
        import base64, io, numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);d,tl,page=self.prepare('mesh',out)
            # At 1.5x, mechanism state at t=2s equals 1.0x mechanism state at t=3s.
            raw_15=page.evaluate('()=>{drawMechanismFrame(0,2);return c.toDataURL("image/png").split(",")[1]}')
            d['playback_speed']=1.0;p.prepare_page(d,ROOT/'examples/mesh.json',out,tl)
            page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            raw_10=page.evaluate('()=>{drawMechanismFrame(0,3);return c.toDataURL("image/png").split(",")[1]}')
            a15=np.asarray(Image.open(io.BytesIO(base64.b64decode(raw_15))).convert('RGB'),dtype=int)
            a10=np.asarray(Image.open(io.BytesIO(base64.b64decode(raw_10))).convert('RGB'),dtype=int)
            self.assertLessEqual(int(np.max(np.abs(a15-a10))),6)
    def test_light_theme_default_and_dark_theme_override(self):
        import base64, io, numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);d,tl,page=self.prepare('mesh',out)
            raw_light=page.evaluate('()=>{draw(3);return c.toDataURL("image/png").split(",")[1]}')
            arr_light=np.asarray(Image.open(io.BytesIO(base64.b64decode(raw_light))).convert('RGB'),dtype=float)
            self.assertGreater(float(arr_light[:100,:100].mean()),220)
            d['theme']='dark';p.validate(d);p.prepare_page(d,ROOT/'examples/mesh.json',out,tl)
            page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            raw_dark=page.evaluate('()=>{draw(3);return c.toDataURL("image/png").split(",")[1]}')
            arr_dark=np.asarray(Image.open(io.BytesIO(base64.b64decode(raw_dark))).convert('RGB'),dtype=float)
            self.assertLess(float(arr_dark[:100,:100].mean()),50)

if __name__=='__main__':unittest.main()
