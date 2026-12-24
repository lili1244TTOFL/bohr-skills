"""Native template editing, source mapping and reproducible export. Python 3.10+."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from copy import deepcopy
from io import BytesIO
import hashlib,json,re,shutil,sys,tempfile,subprocess,platform
from pptx import Presentation
from pptx.util import Pt
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
import pptx

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))
def save(path,v):
    Path(path).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
def box(shape):
    return [round((v or 0)/12700,2) for v in (shape.left,shape.top,shape.width,shape.height)]
def shapes(branch):
    for s in branch:
        if s.shape_type==MSO_SHAPE_TYPE.GROUP:
            yield from shapes(s.shapes)
        else: yield s
def content(s):
    if s.has_table:return [[c.text for c in row.cells] for row in s.table.rows]
    if s.has_text_frame:return s.text
    if s.has_chart:
        return {'series':[x.name for x in s.chart.series],
                'points':[dict(categories=n.xpath('./c:cat//c:pt/c:v/text()'),
                               values=n.xpath('./c:val//c:pt/c:v/text()'))
                          for n in s.chart.part._element.xpath('.//c:ser')]}
    return None
def item(s):
    a=dict(name=s.name,id='#'+str(s.shape_id),type=str(s.shape_type),pt=box(s),text=content(s))
    if s.is_placeholder:a.update(placeholder=s.placeholder_format.idx,kind=str(s.placeholder_format.type))
    if s.has_text_frame:
        a['fonts']=[(r.font.name,r.font.size.pt if r.font.size else None) for p in s.text_frame.paragraphs for r in p.runs][:4]
    return a
def notes(s):
    if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
        return s.notes_slide.notes_text_frame.text
    return ''
def load_doc(path):
    p=Presentation(str(path))
    # python-pptx renumbers parts on the first .slides access. Reuse original
    # part names to avoid targeting the wrong XML when a speaker reordered pages.
    orig=[(rel.target_part,rel.target_part.partname) for rel in p.part.rels.values()
          if not rel.is_external and rel.reltype.endswith('/slide')]
    _=p.slides
    for part,uri in orig:part.partname=uri
    return p

def inventory(file):
    p=load_doc(file)
    return dict(file=Path(file).name,sha256=sha(file),size_pt=[p.slide_width.pt,p.slide_height.pt],
      masters=[dict(index=i,layouts=[dict(index=j,name=l.name,objects=[item(t) for t in shapes(l.shapes)]) for j,l in enumerate(m.slide_layouts)]) for i,m in enumerate(p.slide_masters)],
      slides=[dict(page=i,part=str(s.part.partname),layout=s.slide_layout.name,notes=notes(s),objects=[item(t) for t in shapes(s.shapes)]) for i,s in enumerate(p.slides,1)])
def rewrite(tf,value):
    if not isinstance(value,str):raise TypeError('text must be a string')
    tree=tf._txBody
    if tree.xpath('.//a:fld|.//a:hlinkClick|.//a:hlinkMouseOver'):raise ValueError('protected fields or links')
    old=[deepcopy(p._p) for p in tf.paragraphs]
    tf.clear()
    for i,line in enumerate(value.split('\n')):
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
        style=old[min(i,len(old)-1)]
        p._p.clear()
        for prop in style.findall(qn('a:pPr')):p._p.append(deepcopy(prop))
        r=p.add_run()
        fmt=style.find('a:r/a:rPr',namespaces={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'})
        if fmt is not None:r._r.insert(0,deepcopy(fmt))
        r.text=line
        for prop in style.findall(qn('a:endParaRPr')):p._p.append(deepcopy(prop))
def fill(s,v):
    if s.has_table:
        tab=s.table
        if len(v)!=len(tab.rows) or any(not isinstance(r,list) or len(r)!=len(tab.columns) for r in v):
            raise ValueError(s.name+': table dimensions differ')
        for i,row in enumerate(v):
            for j,value in enumerate(row):
                c=tab.cell(i,j)
                if c.is_merge_origin or c.is_spanned:raise ValueError('merged cells require manual mapping')
                rewrite(c.text_frame,value)
    elif s.has_text_frame:rewrite(s.text_frame,v)
    else:raise ValueError('not a text or table object: '+s.name)
def add(s,x,files):
    x0,y0,w,h=map(Pt,x['pt'])
    if min(w,h)<=0:raise ValueError('bad size')
    if 'rows' in x:
        rows=x['rows']
        obj=s.shapes.add_table(len(rows),len(rows[0]),x0,y0,w,h)
        fill(obj,rows)
    elif 'image' in x:
        from PIL import Image
        f=Path(x['image'])
        with Image.open(f) as im:scale=min(w/im.width,h/im.height);iw,ih=round(im.width*scale),round(im.height*scale)
        obj=s.shapes.add_picture(str(f),x0+(w-iw)//2,y0+(h-ih)//2,iw,ih)
        files[str(f)]=sha(f)
    elif 'categories' in x:
        data=CategoryChartData()
        data.categories=x['categories']
        for label,nums in x['series'].items():
            if len(nums)!=len(x['categories']):raise ValueError('length mismatch')
            data.add_series(label,nums)
        kind={'line':XL_CHART_TYPE.LINE_MARKERS,'bar':XL_CHART_TYPE.BAR_CLUSTERED,'column':XL_CHART_TYPE.COLUMN_CLUSTERED}[x['chart']]
        obj=s.shapes.add_chart(kind,x0,y0,w,h,data)
        obj.chart.has_legend=len(x['series'])>1
        obj.chart.value_axis.has_title=True
        obj.chart.value_axis.axis_title.text_frame.text=x['axis']
    else:
        obj=s.shapes.add_textbox(x0,y0,w,h)
        obj.text_frame.word_wrap=True
        obj.text_frame.text=x['text']
        for p in obj.text_frame.paragraphs:
            p.font.size=Pt(x['size'])
            if x.get('font'):p.font.name=x['font']
    obj.name=x['name']
    return obj

def preserve(src,p,changed,out):
    # Use original part bytes for every pre-existing object outside the mutation set.
    buf=BytesIO()
    p.save(buf)
    with ZipFile(src) as orig,ZipFile(buf) as new,ZipFile(out,'x',compression=ZIP_DEFLATED) as z:
        names=set(orig.namelist())
        if any(n.startswith('_xmlsignatures/') for n in names):raise ValueError('signed presentation')
        for n in sorted(names|set(new.namelist())):
            if n in names and n not in changed:z.writestr(n,orig.read(n))
            else:z.writestr(n,new.read(n))
    with ZipFile(out) as z:
        if z.testzip():raise ValueError('zip damaged')
def rel(part):
    q=Path(str(part.partname).lstrip('/'))
    return (q.parent/'_rels'/(q.name+'.rels')).as_posix()
def apply(src,plan,out,files):
    doc=load_doc(src)
    pages=plan['slides']
    if plan.get('base_sha256') and sha(src)!=plan['base_sha256']:raise ValueError('wrong base revision')
    changed=set()
    if len(doc.slides)>len(pages):raise ValueError('deleting or reordering pages requires explicit migration')
    diffs=[]
    for i,op in enumerate(pages):
        created=i>=len(doc.slides)
        if created:
            reserved='/ppt/slides/slide'+str(i+1)+'.xml'
            if any(str(t.part.partname)==reserved for t in doc.slides):
                raise ValueError('nonconsecutive slide parts; add pages in an Office copy first')
            m,l=op['layout']
            s=doc.slides.add_slide(doc.slide_masters[m].slide_layouts[l])
            changed.update(['ppt/presentation.xml','ppt/_rels/presentation.xml.rels','[Content_Types].xml'])
        else:s=doc.slides[i]
        diff=dict(page=i+1,layout=s.slide_layout.name,created=created,why=op.get('why',''),changes=[])
        diffs.append(diff)
        if op.get('keep'):
            if created or any(k in op for k in ('notes','set','add','patch')): raise ValueError('locked page '+str(i+1))
            continue
        targets=set()
        for name,v in op.get('set',{}).items():
            found=[a for a in shapes(s.shapes) if (('#'+str(a.shape_id)) if name.startswith('#') else a.name)==name]
            if len(found)!=1 or found[0].shape_id in targets:raise ValueError('ambiguous or absent slot '+name)
            obj=found[0]
            targets.add(obj.shape_id)
            old=content(obj)
            fill(obj,v)
            diff['changes'].append(dict(slot=name,before=old,after=content(obj)))
            changed.add(str(s.part.partname).lstrip('/'))
        if op.get('patch'):
            from point_edit import correct_chart,correct_text,unique
            if created or not plan.get('base_sha256') or not op.get('evidence'):
                raise ValueError('patch needs an existing page, base hash and source locator')
            for change in op['patch']:
                name=change['slot']
                obj=unique((a for a in shapes(s.shapes) if
                    (('#'+str(a.shape_id)) if name.startswith('#') else a.name)==name),'slot '+name)
                if obj.shape_id in targets:raise ValueError('patch overlaps full replacement')
                row=dict(change,source=op['evidence'],shape_id=obj.shape_id)
                if obj.has_chart:
                    parts,row['worksheet_cell']=correct_chart(obj,change)
                    changed.update(parts)
                else:
                    correct_text(obj,change)
                    changed.add(str(s.part.partname).lstrip('/'))
                diff['changes'].append(row)
        for x in op.get('add',[]):
            if any(a.name==x['name'] for a in shapes(s.shapes)):raise ValueError('duplicate name')
            obj=add(s,x,files)
            diff['changes'].append(dict(added=item(obj),spec=x))
            changed.update([str(s.part.partname).lstrip('/'),rel(s.part),'[Content_Types].xml'])
        if 'notes' in op:
            old=notes(s)
            existed=s.has_notes_slide
            n=s.notes_slide
            if n.notes_text_frame is None:raise ValueError('no notes body')
            rewrite(n.notes_text_frame,op['notes'])
            changed.add(str(n.part.partname).lstrip('/'))
            if not existed:changed.update([rel(s.part),'ppt/presentation.xml','ppt/_rels/presentation.xml.rels','[Content_Types].xml'])
            diff['changes'].append(dict(slot='notes',before=old,after=notes(s)))
    preserve(src,doc,changed,out)
    actual=inventory(out)
    if len(actual['slides'])!=len(pages):raise ValueError('page count mismatch')
    return diffs,actual


def render(out):
    pdf=out/'slides.pdf'
    exe=shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:raise RuntimeError('use another installed renderer and run seal')
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([exe,'-env:UserInstallation='+Path(d).as_uri(),'--headless','--convert-to','pdf','--outdir',str(out),str(out/'slides.pptx')],check=True,timeout=110)
    if not pdf.is_file():raise ValueError('PDF absent')
    raster=shutil.which('pdftoppm')
    if raster:subprocess.run([raster,'-png','-scale-to','1440',str(pdf),str(out/'page')],check=True,timeout=85)
    return Path(exe).name

def seal(out,engine):
    from pypdf import PdfReader
    result=read(out/'result.json')
    plan=read(out/'plan.json')
    view=read(out/'inventory.json')
    pdf=out/'slides.pdf'
    if sha(out/'slides.pptx')!=view['sha256']:raise ValueError('changed deck; rebuild map')
    reader=PdfReader(str(pdf))
    pages=[]
    compact=lambda s:re.sub(r'\s+','',s).casefold()
    for i,pg in enumerate(reader.pages):
        text=pg.extract_text() or ''
        bits=[]
        if i<len(view['slides']):
            for s in view['slides'][i]['objects']:
                v=s['text']
                if isinstance(v,str):bits.extend(v.splitlines())
                if isinstance(v,list):bits.extend(c for r in v for c in r)
        fonts=[]
        resources=pg.get('/Resources')
        if resources:
            f=resources.get_object().get('/Font')
            if f:fonts=[str(obj.get_object().get('/BaseFont')) for obj in f.get_object().values()]
        pages.append(dict(page=i+1,fonts=fonts,unconfirmed=[v for v in bits if compact(v) and compact(v) not in compact(text)],text=text))
    report=dict(renderer=engine,sha256=sha(pdf),pages=pages,count_ok=len(pages)==len(plan['slides']))
    if (out/'bounds.json').is_file():report['bounds']=read(out/'bounds.json')
    save(out/'render_check.json',report)
    result['preview']='slides.pdf'
    result['render_check']='render_check.json'
    result['review_required']=['inspect rendered pages, references, notes, timing, special contract fields']
    if not report['count_ok']:result['review_required'].append('page count mismatch')
    result['artifacts']=sorted(p.name for p in out.iterdir() if p.is_file())
    save(out/'result.json',result)
    print('rendered',len(pages),'text fragments to inspect',sum(len(p['unconfirmed']) for p in pages))

def build(planfile,out):
    plan=read(planfile)
    if out.exists() and any(out.iterdir()):raise ValueError('use a new version folder')
    out.mkdir(parents=True,exist_ok=True)
    case=read(plan['case'])
    src=Path(plan['source'])
    contract=case.get('output_contract',{})
    result=dict(case_id=case['case_id'],status='partial',output_contract=contract,
                sources={},uncertainties=plan.get('limits',[]),main_result='slides.pptx',
                evidence='source_map.json',changes='diff.json',version=plan['version'])
    if isinstance(contract,dict):
        for k in contract:result.setdefault(k,None)
    for key,value in plan.get('fields',{}).items():
        if key in ('case_id','status','output_contract','sources','changes','evidence','version','uncertainties'):raise ValueError('reserved key '+key)
        result[key]=value
    save(out/'result.json',result)
    save(out/'plan.json',plan)
    files=result['sources']
    for f in [plan['source'],plan['case']]+plan.get('materials',[]):files[f]=sha(f)
    diffs,actual=apply(src,plan,out/'slides.pptx',files)
    save(out/'inventory.json',actual)
    save(out/'diff.json',diffs)
    sources=[]
    timings=[]
    for i,(op,page) in enumerate(zip(plan['slides'],actual['slides']),1):
        row={k:op.get(k) for k in ('role','claim','time','evidence','basis','keep')}
        row['page']=i
        row['notes']=page['notes']
        if not all(row.get(k) for k in ('claim','evidence','basis','role','notes')):row['review']='incomplete evidence or notes'
        timings.append(op.get('time',0))
        sources.append(row)
    save(out/'source_map.json',sources)
    result.update(seconds=sum(timings),unfilled=[k for k in result if result[k] is None],
                  runtime=dict(python=platform.python_version(),pptx=pptx.__version__,script=sha(__file__)),
                  rollback={'input':src.name,'sha256':sha(src)},review_required=['render and inspect'])
    result['artifacts']=sorted(p.name for p in out.iterdir() if p.is_file())
    save(out/'result.json',result)
    if plan.get('external_render'):return
    try:seal(out,render(out))
    except Exception as exc:
        result['render_error']=str(exc)
        save(out/'result.json',result)
        print(str(exc),file=sys.stderr)
        raise

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='inspect':print(json.dumps(inventory(sys.argv[2]),ensure_ascii=False,indent=2))
    elif mode=='build':build(Path(sys.argv[2]),Path(sys.argv[3]).resolve())
    elif mode=='seal':seal(Path(sys.argv[2]),sys.argv[3])
    else:raise SystemExit('inspect FILE | build PLAN NEW_DIR | seal DIR RENDERER')
