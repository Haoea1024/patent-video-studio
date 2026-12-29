#!/usr/bin/env python3
"""Data-driven patent video pipeline. No provider keys or host-specific paths."""
from pathlib import Path
import argparse, asyncio, base64, hashlib, importlib.util, json, math, os, re, shutil, subprocess, sys, time, wave

if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr,'reconfigure'):sys.stderr.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parents[1]
TYPES = {'flow','compare','sensor','thermal','separation','material','cards','image','cta','mri','custom'}

def is_demonstration(s):
    v=s['visual']
    return v['type'] in {'sensor','thermal','separation','material','custom'} or (v['type']=='mri' and v.get('mode') in {'training','iteration','reconstruction'})
def playback_speed(d): return float(d.get('playback_speed',1.5))
def cover_intro(d): return float(d.get('cover',{}).get('intro_seconds',1.0))
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p, data):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def digest(x): return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def clean(s): return re.sub(r'[^\w\u4e00-\u9fff]','',s)
def asset(value, project):
    return (ROOT/value[7:]).resolve() if value.startswith('@skill/') else (Path(project).resolve().parent/value).resolve()
def ff():
    import imageio_ffmpeg
    return os.environ.get('PATENT_VIDEO_FFMPEG') or imageio_ffmpeg.get_ffmpeg_exe()
def run(args):
    p=subprocess.run([ff(),'-hide_banner','-y',*map(str,args)],capture_output=True)
    if p.returncode: raise RuntimeError(p.stderr.decode('utf-8',errors='replace')[-5000:])
    return p
def project(path):
    d=read(path);validate(d);return d
def validate(d):
    from jsonschema import Draft202012Validator
    errors=sorted(Draft202012Validator(read(ROOT/'references/project.schema.json')).iter_errors(d),key=lambda e:str(e.path))
    if errors: raise ValueError('\n'.join(f'{list(e.path)}: {e.message}' for e in errors[:15]))
    sources={s['id'] for s in d['sources']};facts={f['id']:f for f in d['facts']}
    if len(sources)!=len(d['sources']) or len(facts)!=len(d['facts']): raise ValueError('Duplicate source/fact ID')
    for f in facts.values():
        if f['source_id'] not in sources: raise ValueError('Unknown source: '+f['source_id'])
    for field in ['identity','maturity']:
        if d[field]['source_id'] not in sources: raise ValueError(field+' source_id missing')
    if d.get('contact') and d['contact']['source_id'] not in sources: raise ValueError('contact source_id missing')
    patent=d['identity'].get('patent_number','');digits=re.sub(r'\D','',patent)
    if d.get('closing_lines') and clean(''.join(d['closing_lines']))!=clean(d['title']):raise ValueError('closing_lines must reproduce the full title, only adding line breaks')
    ids=set()
    for s in d['scenes']:
        if s['id'] in ids: raise ValueError('Duplicate scene ID: '+s['id'])
        ids.add(s['id'])
        if not set(s['evidence_ids'])<=set(facts): raise ValueError(s['id']+': unknown evidence_ids')
        if re.search(r'CN\s*\d{6}|专利号|申请号|授权公告号',s['narration'],re.I) or (len(digits)>5 and digits in re.sub(r'\D','',s['narration'])):
            raise ValueError(s['id']+': remove patent number from narration')
        for chunk in split_phrases(s['narration']):
            if len(chunk)>36: raise ValueError(s['id']+': narration phrase >36 characters; add natural punctuation')
        v=s['visual'];kind=v['type']
        if kind in {'flow','cards','compare'} and not v.get('items'): raise ValueError(s['id']+': items required')
        if kind=='compare' and len(v['items'])!=2: raise ValueError(s['id']+': compare requires exactly 2 items')
        if kind=='image' and not v.get('path'): raise ValueError(s['id']+': image path required')
        if kind=='separation' and v.get('mode','oil_pass') not in {'oil_pass','water_pass'}: raise ValueError('Unknown separation mode')
        if kind=='thermal' and v.get('mode') not in {'hotspot','coil'}: raise ValueError('thermal requires mode hotspot or coil')
        if kind=='mri' and v.get('mode') not in {'acquisition','training','iteration','reconstruction','application'}:raise ValueError('mri requires a supported mode; see ANIMATION.md')
        if kind=='custom' and (not d.get('animation_script') or not v.get('key') or not v.get('motion_region')):raise ValueError(s['id']+': custom requires animation_script, visual.key and motion_region')
        if 'mode' in v and kind not in {'thermal','separation','mri'}: raise ValueError(s['id']+': mode does not apply to this visual type')
        if is_demonstration(s) and not v.get('demonstration'):raise ValueError(s['id']+': describe the subject, changing state and technical cause in visual.demonstration')
        if 'motion_region' in v:
            x,y,w,h=v['motion_region']
            if w<60 or h<60 or x<40 or y<370 or x+w>680 or y+h>985:raise ValueError(s['id']+': motion_region must enclose the subject inside x40..680, y370..985, minimum 60x60')
    if sum(is_demonstration(s) for s in d['scenes'])<2:raise ValueError('At least two mechanism demonstrations are required; flow/cards/image and decorative motion do not count. See references/ANIMATION.md')
    if d['scenes'][-1]['visual']['type']!='cta': raise ValueError('Last scene must be cta')
    if not d['cover'].get('image') and d['cover']['visual'] not in {s['visual']['type'] for s in d['scenes']}:raise ValueError('cover.visual must match a scene type')
    if d['cover'].get('scene_id'):
        hero=next((s for s in d['scenes'] if s['id']==d['cover']['scene_id']),None)
        if not hero or hero['visual']['type']!=d['cover']['visual']:raise ValueError('cover.scene_id must identify a scene matching cover.visual')
    if d.get('music',{}).get('path') and not d['music'].get('credit'): raise ValueError('Music credit/license missing')
    return d
def split_phrases(text):
    return [re.sub(r'[，,。；;：:]','',s).strip() for s in re.split(r'(?<=[，,。！？!?；;：:])',text) if clean(s)]
def align(text,words,delay=.3):
    """Map punctuation-delimited captions to exact provider words. Reject guesses."""
    if clean(text)!=clean(''.join(w['text'] for w in words)):
        raise ValueError('Word timestamps do not match narration. Use correct text/audio; do not invent timings.')
    prev=0
    for w in words:
        if not (isinstance(w['start'],(int,float)) and isinstance(w['end'],(int,float))) or w['start']<prev-.02 or w['end']<=w['start']:
            raise ValueError('Invalid/nonmonotonic word timestamps')
        prev=w['end']
    caps=[];wi=0
    for chunk in split_phrases(text):
        target=clean(chunk);selected=[];acc=''
        while wi<len(words) and len(acc)<len(target):
            w=dict(words[wi]);w['start']+=delay;w['end']+=delay
            selected.append(w);acc+=clean(w['text']);wi+=1
        if acc!=target: raise ValueError('A word crosses caption punctuation. Fix provider word segmentation, not guessed timings.')
        caps.append({'text':chunk,'start':selected[0]['start'],'end':selected[-1]['end'],'words':selected})
    return caps
def duration(path):
    with wave.open(str(path)) as w:return w.getnframes()/w.getframerate()
def data_hash(d):return digest(d)
def checkpoint(d,out):
    tl=read(out/'timeline.json')
    if tl.get('project_hash')!=data_hash(d):raise ValueError('Project changed. Run audio again; stale voice/timeline cannot be rendered.')
    return tl
def launch(p):
    exe=os.environ.get('PATENT_VIDEO_CHROME')
    if exe:return p.chromium.launch(headless=True,executable_path=exe)
    try:return p.chromium.launch(headless=True)
    except Exception as first:
        for channel in ['msedge','chrome']:
            try:return p.chromium.launch(headless=True,channel=channel)
            except Exception:pass
        raise RuntimeError('No Chromium browser. Run: python -m playwright install chromium; or set PATENT_VIDEO_CHROME.') from first
def doctor():
    modules=['PIL','numpy','playwright','edge_tts','pypdf','pypdfium2','imageio_ffmpeg','jsonschema']
    result={'python':sys.version,'dependencies':{m:importlib.util.find_spec(m) is not None for m in modules},'browser':False,'ffmpeg':False,'font_check_is_advisory':'Inspect actual Chinese glyphs in rendered preview; browser font API may report fallback as available.'}
    try:result['ffmpeg']=run(['-version']).returncode==0
    except Exception as e:result['ffmpeg_error']=str(e)
    if result['dependencies']['playwright']:
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as p:
                b=launch(p);page=b.new_page();result['browser']=True
                result['font_candidates']={f:page.evaluate('(f)=>document.fonts.check(`32px "${f}"`)',f) for f in ['SimSun','Microsoft YaHei','Songti SC','Noto Serif CJK SC']}
                b.close()
        except Exception as e:result['browser_error']=str(e)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if not all(result['dependencies'].values()) or not result['browser'] or not result['ffmpeg']:raise RuntimeError('Doctor failed; see references/SETUP.md')
def extract(pdf,out,pages):
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    out.mkdir(parents=True,exist_ok=True);reader=PdfReader(pdf)
    write(out/'index.json',{'pages':len(reader.pages),'input':str(Path(pdf).resolve())})
    (out/'document.txt').write_text('\n\n'.join(f'PDF PAGE {i+1}\n'+(p.extract_text() or '') for i,p in enumerate(reader.pages)),encoding='utf-8')
    if pages:
        doc=pdfium.PdfDocument(str(pdf))
        for n in [int(v) for v in pages.split(',')]:
            if not 1<=n<=len(reader.pages):raise ValueError('PDF page out of range')
            pg=doc[n-1];im=pg.render(scale=2).to_pil();im.save(out/f'page-{n:03}.png');pg.close()
        doc.close()
    print('Extracted text and requested pages:',out)
async def tts_scene(s,d,out,external):
    voice=d.get('voice',{});name=s['id'];target=out/'audio'/name;target.mkdir(parents=True,exist_ok=True)
    speed=playback_speed(d);delay=round(.3/speed,3)
    wav=target/'voice.wav';meta=target/'cache.json'
    if external:
        ext=read(external);item=ext['scenes'].get(name)
        if not item:raise ValueError('External audio missing scene '+name)
        f=(Path(external).resolve().parent/item['audio']).resolve()
        key=digest({'text':s['narration'],'file':hashlib.sha256(f.read_bytes()).hexdigest(),'words':item.get('words'),'captions':item.get('captions')})
        if not meta.exists() or read(meta).get('key')!=key or not wav.exists():run(['-i',f,'-ar','48000','-ac','1',wav])
        if item.get('words'):
            caps=align(s['narration'],item['words'],delay=delay);quality='word'
        else:
            caps=item.get('captions',[])
            if clean(s['narration'])!=clean(''.join(c['text'] for c in caps)):raise ValueError('External captions do not match narration')
            caps=[{**c,'start':c['start']+delay,'end':c['end']+delay,'words':[]} for c in caps];quality='phrase'
    else:
        import edge_tts
        rate=voice.get('rate','+45%')
        key=digest({'text':s['narration'],'voice':{'name':voice.get('name','zh-CN-YunxiNeural'),'rate':rate},'provider':'edge'})
        if not meta.exists() or read(meta).get('key')!=key or not wav.exists():
            mp3=target/'voice.mp3';boundary=target/'words.jsonl'
            for attempt in range(3):
                try:
                    c=edge_tts.Communicate(s['narration'],voice.get('name','zh-CN-YunxiNeural'),rate=rate,boundary='WordBoundary')
                    await asyncio.wait_for(c.save(str(mp3),str(boundary)),timeout=90);break
                except Exception:
                    if attempt==2:raise RuntimeError('Edge TTS unavailable after 3 attempts. Use external audio manifest; see references/AUDIO.md')
                    await asyncio.sleep(2)
            run(['-i',mp3,'-ar','48000','-ac','1',wav])
        events=[json.loads(l) for l in (target/'words.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        words=[{'text':e['text'],'start':e['offset']/1e7,'end':(e['offset']+e['duration'])/1e7} for e in events if e.get('type')=='WordBoundary']
        caps=align(s['narration'],words,delay=delay);quality='word'
    dur=duration(wav);prev=0
    for cap in caps:
        if cap['start']<prev-.02 or cap['end']<=cap['start'] or cap['end']>dur+delay+.15:raise ValueError('Caption timing outside audio or overlaps')
        prev=cap['end']
    write(meta,{'key':key,'narration':s['narration'],'alignment':quality})
    return wav,dur,caps,quality
def audio(d,path,out,external):
    out.mkdir(parents=True,exist_ok=True);scenes=[];start=0;files=[]
    speed=playback_speed(d);intro=cover_intro(d);delay_ms=round(300/speed);min_sec=max(3,round(6/speed))
    for i,s in enumerate(d['scenes']):
        wav,dur,caps,quality=asyncio.run(tts_scene(s,d,out,external))
        pad=(.9 if i<len(d['scenes'])-1 else 2.0)/speed
        sec=max(min_sec,math.ceil(dur+pad))
        tail=round(.3/speed,2)
        for j,c in enumerate(caps):c['until']=caps[j+1]['start'] if j+1<len(caps) else max(c['end'],sec-tail)
        timed=out/'audio'/s['id']/'timed.wav'
        run(['-i',wav,'-af',f'adelay={delay_ms}:all=1,apad,atrim=end_sample={sec*48000},asetpts=N/SR/TB',timed])
        files.append(timed);scenes.append({**s,'start':start,'duration':sec,'captions':caps,'alignment':quality});start+=sec
        print(f'Audio {i+1}/{len(d["scenes"])} ready ({sec}s)',flush=True)
    body_total=start;total=round(body_total+intro,3);intro_samples=round(intro*48000)
    # Concatenate PCM without shell quoting or ffmpeg concat path escaping.
    with wave.open(str(out/'raw-narration.wav'),'wb') as dst:
        dst.setnchannels(1);dst.setsampwidth(2);dst.setframerate(48000)
        if intro_samples>0:dst.writeframes(b'\x00'*(intro_samples*2))
        for f in files:
            with wave.open(str(f)) as src:dst.writeframes(src.readframes(src.getnframes()))
    run(['-i',out/'raw-narration.wav','-af','loudnorm=I=-16:TP=-1.5:LRA=7','-ar','48000','-ac','1',out/'narration.wav'])
    music=d.get('music',{});mp=asset(music['path'],path) if music.get('path') else None
    if mp:
        if not mp.exists():raise ValueError('Music asset not found: '+str(mp))
        run(['-stream_loop','-1','-i',mp,'-t',total,'-af',f'highpass=f=75,lowpass=f=8500,equalizer=f=2400:t=o:w=1.3:g=-3,loudnorm=I=-27:TP=-5:LRA=7,afade=t=in:st=0:d=0.8,afade=t=out:st={max(0,total-3.2)}:d=3.2','-ar','48000','-ac','2',out/'music-bed.wav'])
        run(['-i',out/'narration.wav','-i',out/'music-bed.wav','-filter_complex','[1:a][0:a]sidechaincompress=threshold=0.07:ratio=4:attack=15:release=650:makeup=1:knee=2.5:detection=rms[a]','-map','[a]','-ar','48000','-ac','2',out/'music-ducked.wav'])
        run(['-i',out/'narration.wav','-i',out/'music-ducked.wav','-filter_complex','[0:a]pan=stereo|c0=c0|c1=c0[v];[v][1:a]amix=inputs=2:duration=first:normalize=0,volume=-2.3dB,alimiter=limit=0.8414:attack=5:release=80:level=0:latency=1[a]','-map','[a]','-ar','48000',out/'mix.wav'])
    else:run(['-i',out/'narration.wav','-af','volume=-2.3dB','-ac','2','-ar','48000',out/'mix.wav'])
    write(out/'timeline.json',{'project_hash':data_hash(d),'total':total,'body_total':body_total,'cover_intro_seconds':intro,'playback_speed':speed,'scenes':scenes})
    lines=[]
    def stamp(t):
        ms=round(t*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    for s in scenes:
        for c in s['captions']:lines.append(f'{len(lines)+1}\n{stamp(intro+s["start"]+c["start"])} --> {stamp(intro+s["start"]+c["until"])}\n{c["text"]}\n')
    (out/'captions.srt').write_text('\n'.join(lines),encoding='utf-8')
    (out/'narration.txt').write_text('\n\n'.join(s['narration'] for s in scenes),encoding='utf-8')
    cover_note=f'Cover is shown for {intro:g}s at video start and also attached as MP4 metadata; cover.png is included for manual upload if needed.' if intro>0 else 'Cover is attached metadata only; select cover.png manually if platform ignores it.'
    (out/'publish-notes.txt').write_text(music.get('credit','No background music.')+'\n\n'+cover_note+'\n',encoding='utf-8')
    print(f'Total: {total}s (cover intro {intro:g}s + body {body_total}s, speed {speed:g}x)')
def prepare_page(d,path,out,tl):
    import mimetypes
    images={}
    for s in d['scenes']:
        if s['visual']['type']=='image':
            f=asset(s['visual']['path'],path)
            images[s['id']]='data:'+str(mimetypes.guess_type(f)[0] or 'image/png')+';base64,'+base64.b64encode(f.read_bytes()).decode()
    data={'project':d,'timeline':tl,'images':images}
    (out/'data.js').write_text('const DATA='+json.dumps(data,ensure_ascii=False)+';',encoding='utf-8')
    shutil.copy2(ROOT/'assets/renderer.html',out/'index.html')
    shutil.copy2(ROOT/'assets/mri.js',out/'mri.js')
    custom=asset(d['animation_script'],path).read_text(encoding='utf-8') if d.get('animation_script') else ''
    (out/'custom.js').write_text(custom,encoding='utf-8')

def motion_review(page,d,tl,out):
    """Sample the mechanism alone: no background particles, captions or fades."""
    from PIL import Image, ImageDraw
    import io, numpy as np
    shots=[(i,s) for i,s in enumerate(tl['scenes']) if is_demonstration(s)]
    body_duration=sum(s['duration'] for s in tl['scenes'] if s['visual']['type']!='cta')
    share=sum(s['duration'] for _,s in shots)/body_duration
    if share<.35:raise ValueError('Mechanism demonstrations must occupy at least 35% of non-CTA runtime; current %.1f%%'%(share*100))
    is_dark=d.get('theme')=='dark'
    sheet=Image.new('RGB',(900,340*len(shots)),'#07131b' if is_dark else '#eef4fb');reports=[]
    for row,(i,s) in enumerate(shots):
        frames=[];region=s['visual'].get('motion_region',[55,380,610,605]);x,y,w,h=region
        for col,fraction in enumerate([.18,.51,.84]):
            t=s['duration']*fraction
            raw=page.evaluate('([i,t])=>{drawMechanismFrame(i,t);return c.toDataURL("image/png").split(",")[1]}',[i,t])
            im=Image.open(io.BytesIO(base64.b64decode(raw))).convert('RGB')
            roi=im.crop(tuple(round(v*1.5) for v in [x,y,x+w,y+h])).resize((200,200))
            frames.append(np.asarray(roi,dtype=float))
            tile=im.crop((60,555,1020,1480));tile.thumbnail((290,292));sheet.paste(tile,(col*300+(300-tile.width)//2,row*340+36))
            ImageDraw.Draw(sheet).text((col*300+12,row*340+10),f'{s["id"]} +{t:.1f}s',fill='white' if is_dark else '#0c2440')
        changes=[float(np.mean(np.max(np.abs(a-b),axis=2)>12)) for a,b in zip(frames,frames[1:])]
        reports.append({'scene':s['id'],'region':region,'changed_pixel_fractions':changes,'passed':max(changes)>=.003,'demonstration':s['visual']['demonstration']})
    sheet.save(out/'motion-storyboard.jpg',quality=95)
    report={'project_hash':data_hash(d),'duration_share':round(share,4),'scenes':reports,'passed':all(r['passed'] for r in reports),'limits':'Detects static subjects, not scientific validity. Review before/during/after and visual.demonstration manually.'}
    write(out/'motion-check.json',report)
    if not report['passed']:raise ValueError('Static mechanism detected. See motion-check.json; do not replace subject motion with particles or flashing text.')
def cover_assets(page,d,path,out):
    """Always deliver a separate, current-project cover and phone-sized preview."""
    from PIL import Image, ImageStat
    cv=d['cover'];hero=next((s for s in d['scenes'] if s['id']==cv.get('scene_id')),None)
    hero=hero or next((s for s in d['scenes'] if s['visual']['type']==cv['visual']),None)
    brief={'title':d['title'],'audience':d['audience'],'identity':d['identity'],'headline':cv['headline'],
           'maturity':d['maturity'],'hero_scene':hero['id'] if hero else None,
           'hero_description':hero['visual'].get('demonstration',hero['headline']) if hero else 'Provided cover image',
           'evidence_ids':hero['evidence_ids'] if hero else [],'mode':'provided_image' if cv.get('image') else 'local_illustrated_layout'}
    write(out/'cover-brief.json',brief)
    bg_desc='深蓝背景、暖白宋体大标题、琥珀重点、青色辅助' if d.get('theme')=='dark' else '清亮白底/淡云蓝科技背景、深墨蓝宋体大标题、厦大蓝（#003D79/#004A8F）重点与底栏、深青辅助（物理对象保留自然固有色）'
    pad_color='0x050e14' if d.get('theme')=='dark' else '0xf4f8fc'
    prompt='制作1080×1920竖版专利视频独立封面，面向'+d['audience']+'。\n顶部准确写：'+d['identity']['institution']+' · '+d['identity']['patent_type']+'，下一行放大显示完整专利名称：'+d['title']+'，并在其下方写明专利号：'+d['identity']['patent_number']+'。\n主标题逐行写：'+' / '.join(cv['headline'])+'。\n主视觉依据：'+str(brief['hero_description'])+'。\n'+bg_desc+'，主体有空间层次，边缘留安全距离，手机缩略图可读。\n成熟度：'+d['maturity']['label']+'；底栏（厦大蓝底白字）：寻找合作企业 · 欢迎洽谈。标注原理示意，不加未经证实的性能数字、认证、临床效果或校徽。该封面将作为视频片头展示并同时保留独立PNG与元数据。\n'
    (out/'cover-prompt.txt').write_text(prompt,encoding='utf-8')
    target=out/'cover.png'
    if cv.get('image'):
        source=asset(cv['image'],path)
        temp=out/'cover.rendering.png'
        run(['-i',source,'-vf',f'scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color={pad_color}','-frames:v','1',temp]);temp.replace(target)
    else:
        raw=page.evaluate('()=>{drawCover();return c.toDataURL("image/png").split(",")[1]}')
        target.write_bytes(base64.b64decode(raw))
    with Image.open(target) as im:
        rgb=im.convert('RGB');size=im.size;contrast=max(ImageStat.Stat(rgb).stddev)
        rgb.resize((270,480),Image.Resampling.LANCZOS).save(out/'cover-thumbnail.jpg',quality=95)
    report={'project_hash':data_hash(d),'image_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
            'size':list(size),'mode':brief['mode'],'pixel_stddev':round(contrast,2),
            'passed':size==(1080,1920) and contrast>4,
            'manual_review':'Check thumbnail readability, current patent identity, factual headline and appropriate hero. Pixel checks do not verify meaning.'}
    write(out/'cover-check.json',report)
    if not report['passed']:raise ValueError('Cover is blank or wrong size; inspect cover-check.json')

def cover_only(d,path,out):
    from playwright.sync_api import sync_playwright
    # A cover needs no TTS, audio credentials or audio timeline. Do not save this stub as timeline.json.
    tl={'total':len(d['scenes'])*9,'scenes':[dict(s,start=i*9,duration=9,captions=[]) for i,s in enumerate(d['scenes'])]}
    prepare_page(d,path,out,tl)
    with sync_playwright() as p:
        b=launch(p);page=b.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        try:
            page.goto((out/'index.html').as_uri());page.evaluate('ready()')
            if page.evaluate('audit()') or errors:raise ValueError('Cover layout or JavaScript failed')
            cover_assets(page,d,path,out)
            if errors:raise ValueError(str(errors))
        finally:b.close()
    print('Cover ready:',out/'cover.png','; inspect:',out/'cover-thumbnail.jpg')

def render(d,path,out,preview_only=False):
    import io
    from PIL import Image
    from playwright.sync_api import sync_playwright
    tl=checkpoint(d,out);prepare_page(d,path,out,tl)
    intro=float(tl.get('cover_intro_seconds',cover_intro(d)));body_total=float(tl.get('body_total',tl['total']))
    with sync_playwright() as p:
        b=launch(p);page=b.new_page(viewport={'width':1080,'height':1920});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto((out/'index.html').as_uri());page.evaluate('ready()')
        layout=page.evaluate('audit()');write(out/'layout-check.json',layout)
        if layout or errors:raise ValueError('Layout/JS checks failed: '+str(layout or errors))
        motion_review(page,d,tl,out)
        times=[0]+[s['start']+s['duration']*.55 for s in tl['scenes']]+[max(0,body_total-1)]
        cols=4;rows=math.ceil(len(times)/cols);sheet=Image.new('RGB',(cols*270,rows*480),'#050e14')
        for i,t in enumerate(times):
            raw=page.evaluate('(t)=>{draw(t);return c.toDataURL("image/png").split(",")[1]}',t)
            f=out/f'preview-{i:02}.png';f.write_bytes(base64.b64decode(raw))
            with Image.open(f) as im:sheet.paste(im.resize((270,480)),((i%cols)*270,(i//cols)*480))
        sheet.save(out/'storyboard.jpg',quality=95)
        cover_assets(page,d,path,out)
        if preview_only:b.close();print('Preview ready:',out/'storyboard.jpg');return
        if not d['review']['facts_checked'] or not d['review']['visual_meaning_checked']:raise ValueError('Review source facts and visual direction, then set review flags. Preview remains available.')
        credit=d.get('music',{}).get('credit','')
        intro_frames=round(intro*24);body_frames=round(body_total*24);total_frames=intro_frames+body_frames
        cover_jpeg=b''
        if intro_frames>0:
            buf=io.BytesIO()
            with Image.open(out/'cover.png') as cim:cim.convert('RGB').save(buf,format='JPEG',quality=97)
            cover_jpeg=buf.getvalue()
        log=(out/'encode.log').open('wb');temp=out/'video.partial.mp4'
        cmd=[ff(),'-hide_banner','-y','-f','image2pipe','-framerate','24','-vcodec','mjpeg','-i','pipe:0','-i',str(out/'mix.wav'),'-i',str(out/'cover.png'),'-map','0:v:0','-map','1:a:0','-map','2:v:0','-t',str(total_frames/24),'-c:v:0','libx264','-preset:v:0','medium','-crf:v:0','18','-filter:v:0','scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p','-r:v:0','24','-color_range:v:0','tv','-colorspace:v:0','bt709','-c:a','aac','-b:a','192k','-c:v:1','png','-disposition:v:1','attached_pic','-metadata:s:v:1','title=Cover','-metadata','title='+d['title'],'-metadata','comment='+credit,'-movflags','+faststart',str(temp)]
        enc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log);started=time.monotonic()
        try:
            for _ in range(intro_frames):enc.stdin.write(cover_jpeg)
            for frame in range(body_frames):
                raw=page.evaluate('(t)=>{draw(t);return c.toDataURL("image/jpeg",.97).split(",")[1]}',frame/24)
                enc.stdin.write(base64.b64decode(raw))
                done=intro_frames+frame
                if done%120==0:print(f'Render {done}/{total_frames}, {time.monotonic()-started:.0f}s',flush=True)
            enc.stdin.close();code=enc.wait();log.close()
            if code or errors:raise RuntimeError(str(errors)+(out/'encode.log').read_text(errors='replace')[-2000:])
        except BaseException:
            enc.kill();log.close();raise
        b.close();temp.replace(out/'video.mp4')
    check(d,path,out)
def check(d,path,out):
    import numpy as np
    tl=checkpoint(d,out);video=out/'video.mp4'
    motion=read(out/'motion-check.json')
    if motion.get('project_hash')!=data_hash(d) or not motion.get('passed'):raise ValueError('Missing, stale or failed motion review; run preview/render with the current project')
    cover_report=read(out/'cover-check.json')
    if not cover_report.get('passed') or cover_report.get('project_hash')!=data_hash(d) or cover_report.get('image_sha256')!=hashlib.sha256((out/'cover.png').read_bytes()).hexdigest():raise ValueError('Missing, stale or changed cover; regenerate and review the current project cover')
    intro=float(tl.get('cover_intro_seconds',0));body_total=float(tl.get('body_total',tl['total']))
    expected_frames=round(intro*24)+round(body_total*24)
    decoded=run(['-i',video,'-map','0:v:0','-map','0:a:0','-f','null','-']).stderr.decode(errors='replace')
    (out/'decode-check.txt').write_text(decoded,encoding='utf-8')
    measurements=run(['-i',video,'-map','0:a:0','-af','loudnorm=I=-16:TP=-1.5:LRA=7:print_format=json','-f','null','-']).stderr.decode(errors='replace')
    loud=json.loads(measurements[measurements.rfind('{'):measurements.rfind('}')+1])
    def pcm(name):
        with wave.open(str(out/name)) as w:return np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16).astype(float).reshape(-1,w.getnchannels()).mean(axis=1)/32768
    gap=None
    if d.get('music',{}).get('path'):
        v=pcm('narration.wav');m=pcm('music-ducked.wav');n=min(len(v),len(m))//4800*4800
        vr=np.sqrt(np.mean(v[:n].reshape(-1,4800)**2,axis=1));mr=np.sqrt(np.mean(m[:n].reshape(-1,4800)**2,axis=1));a=vr>.04
        gap=round(float(np.median(20*np.log10((vr[a]+1e-9)/(mr[a]+1e-9)))),2)
    frame_counts=re.findall(r'frame=\s*(\d+)',decoded);actual=int(frame_counts[-1]) if frame_counts else None
    report={'project_hash':data_hash(d),'duration_seconds':tl['total'],'cover_intro_seconds':intro,'playback_speed':tl.get('playback_speed',playback_speed(d)),'frame_count':actual,'expected_frames':expected_frames,'size':'1080x1920','attached_cover':'attached pic' in decoded,'integrated_lufs':float(loud['input_i']),'true_peak_dbfs':float(loud['input_tp']),'music_below_voice_median_db':gap,'caption_alignment':sorted(set(s['alignment'] for s in tl['scenes'])),'decode_passed':True,'manual_review':'Inspect storyboard/cover and listen to video; automatic checks do not certify technical facts or pronunciation.'}
    passed=actual==expected_frames and report['attached_cover'] and -21<=report['integrated_lufs']<=-13 and report['true_peak_dbfs']<=-1 and (gap is None or gap>=14)
    report['motion_passed']=motion['passed'];report['demonstration_share_of_body']=motion['duration_share']
    report['cover_passed']=cover_report['passed'];report['cover_mode']=cover_report['mode']
    report['passed']=passed;write(out/'validation.json',report)
    snaps=[('first',0),('last',max(0,tl['total']-1))]
    if intro>0:snaps.append(('body-first',min(tl['total']-1,intro+.5)))
    for name,t in snaps:run(['-ss',t,'-i',video,'-map','0:v:0','-frames:v','1',out/f'final-{name}.png'])
    if not passed:raise RuntimeError('AV checks failed. See validation.json')
    print(json.dumps(report,ensure_ascii=False,indent=2))
def registry(path,patent,title,add=False):
    p=Path(path);r=read(p) if p.exists() else {'completed':[]}
    matches=[x for x in r['completed'] if clean(x.get('patent','')).lower()==clean(patent).lower() or (title and clean(x.get('title',''))==clean(title))]
    if matches:print(json.dumps({'already_completed':True,'matches':matches},ensure_ascii=False));return
    if add:r['completed'].append({'patent':patent,'title':title});write(p,r)
    print(json.dumps({'already_completed':False,'added':add}))
def main():
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='cmd',required=True)
    sub.add_parser('doctor')
    ex=sub.add_parser('extract');ex.add_argument('pdf');ex.add_argument('--out',required=True);ex.add_argument('--pages',default='')
    init=sub.add_parser('init');init.add_argument('--out',required=True);init.add_argument('--example',choices=['oil','thermal','mesh','mri'],default='mesh')
    for cmd in ['validate','audio','cover','preview','render','check','build']:
        sp=sub.add_parser(cmd);sp.add_argument('project');sp.add_argument('--out',default='build');sp.add_argument('--external-audio')
    reg=sub.add_parser('registry');reg.add_argument('--file',required=True);reg.add_argument('--patent',required=True);reg.add_argument('--title',default='');reg.add_argument('--add',action='store_true')
    a=ap.parse_args()
    if a.cmd=='doctor':doctor();return
    if a.cmd=='extract':extract(a.pdf,Path(a.out).resolve(),a.pages);return
    if a.cmd=='registry':registry(a.file,a.patent,a.title,a.add);return
    if a.cmd=='init':
        dest=Path(a.out).resolve();dest.mkdir(parents=True,exist_ok=True)
        if (dest/'project.json').exists():raise ValueError('project.json already exists; use a new directory')
        d=read(ROOT/f'examples/{a.example}.json');d['review']={'facts_checked':False,'visual_meaning_checked':False};write(dest/'project.json',d)
        if not (dest/'completed-projects.json').exists():shutil.copy2(ROOT/'examples/completed-projects.json',dest/'completed-projects.json')
        print('Template copied. Replace facts/content/identity; do not only rename the title:',dest/'project.json');return
    path=Path(a.project).resolve();d=project(path);out=Path(a.out).resolve()
    # Never generate into the installed skill, or overwrite a different project's output.
    if out==ROOT or ROOT in out.parents:raise ValueError('Output must be outside installed skill folder')
    out.mkdir(parents=True,exist_ok=True);owner=out/'owner.json'
    if owner.exists() and read(owner).get('project')!=str(path):raise ValueError('Output belongs to another project; use a new --out directory')
    write(owner,{'project':str(path)})
    if a.cmd=='cover':cover_only(d,path,out);return
    if a.cmd=='validate':print('Configuration and evidence references valid. Truth still requires source review.');return
    if a.cmd in {'audio','build'}:audio(d,path,out,a.external_audio)
    if a.cmd in {'preview','render','build'}:render(d,path,out,a.cmd=='preview')
    if a.cmd=='check':check(d,path,out)
if __name__=='__main__':
    try:main()
    except Exception as e:print(f'ERROR: {e}',file=sys.stderr);sys.exit(1)
