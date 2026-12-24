"""Export an existing trusted Matplotlib figure and inspect the saved bytes."""
import tempfile
import sys, json, math, runpy, warnings, hashlib, re
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.text import Text
from matplotlib.lines import Line2D
from matplotlib.collections import Collection
from matplotlib.patches import Patch
import numpy as np
from PIL import Image, ImageChops

from drawing import drawing,flatten_artist
from layout import compose,visible_text
from inspect_vector import pdf,eps

def normalize(raw):
    c={k:v for k,v in raw.items() if v is not None}
    c['format']=str(c['format']).upper()
    if c['format']=='TIF':c['format']='TIFF'
    if c['format'] not in ('TIFF','PDF','EPS'):raise ValueError('unknown format')
    c['min_linewidth_pt']=float(c.get('min_line_width_pt') or 0)
    if not isinstance(c['transparency_allowed'],bool):raise ValueError('transparency_allowed must be boolean')
    if c['format']!='TIFF':
        c['fonts']=str(c.get('fonts','')).lower()
        if c['fonts'] not in ('embed','outline'):raise ValueError('unknown font policy')
        c.pop('color_mode',None);c.pop('compression',None)
    else:
        c.pop('fonts',None)
        cm=str(c.get('color_mode','')).upper()
        c['color_mode']={'GRAYSCALE':'Grayscale','GREYSCALE':'Grayscale','GRAY':'Grayscale','GREY':'Grayscale','L':'Grayscale'}.get(cm,c.get('color_mode'))
        if c['color_mode'] not in ('RGB','CMYK','Grayscale'):raise ValueError('unknown color mode')
        if 'compression' in c:
            cr=str(c['compression']).upper()
            if cr in ('NONE','UNCOMPRESSED','NULL',''):c.pop('compression',None)
            else:c['compression']=cr
    for key in ('dpi','width_mm','max_height_mm','max_file_size_mb'):
        c[key]=float(c[key])
        if not math.isfinite(c[key]) or c[key]<=0:raise ValueError('invalid '+key)
    c['_raw']=dict(raw)
    return c

def mode(x):
    return {'GRAYSCALE':'L','GREYSCALE':'L','GRAY':'L','GREY':'L','L':'L','SRGB':'RGB'}.get(str(x).upper(),str(x).upper())
def comp(x):
    return {'lzw':'tiff_lzw','none':'raw','uncompressed':'raw','zip':'tiff_adobe_deflate',
            'deflate':'tiff_adobe_deflate','packbits':'packbits'}.get(str(x).lower(),str(x).lower())

def prepare(fig,c):
    FigureCanvasAgg(fig)
    w,h=fig.get_size_inches()
    W=float(c.get('width_mm',w*25.4))/25.4
    H=min(W*h/w,float(c['max_height_mm'])/25.4)
    if c['format']!='TIFF':
        if c['format']=='EPS':H=min(H,math.floor(float(c['max_height_mm'])*72/25.4)/72)
        H=max(.0001,H-.00001)
    if c['format']=='TIFF':
        dpi=float(c['dpi'])
        H=min(round(H*dpi),math.floor(c['max_height_mm']*dpi/25.4))/dpi
    # Keep figure-level headings inside the page when an outer label grazes the edge.
    fig.set_size_inches(W,H)
    fig.set_dpi(144)
    fig.canvas.draw()
    # Reduce oversized labels in narrow columns; never enlarge a small source font.
    shrink=min(1.,W*25.4/85.,H*25.4/56.)
    for text in fig.findobj(Text):
        initial=text.get_fontsize()
        if shrink<1:text.set_fontsize(min(initial,max(6,initial*shrink)))
        if text in [ax.title for ax in fig.axes] and text.get_text():
            ax=text.axes
            bbox=text.get_window_extent(fig.canvas.get_renderer())
            if ax and bbox.width>ax.bbox.width:
                text.set_fontsize(min(text.get_fontsize(),max(5.5,text.get_fontsize()*ax.bbox.width/bbox.width)))
    for ax in fig.axes:
        leg=ax.get_legend()
        if leg and shrink<.85 and leg.get_window_extent(fig.canvas.get_renderer()).fully_overlaps(ax.bbox):
            # Legend handle offsets are set at creation, so leave the handles unchanged.
            if hasattr(leg,'set_loc') and getattr(leg,'_bbox_to_anchor',None) is None:
                leg.set_loc('best')
    floor=c['_paint_floor']
    for a in fig.findobj():
        if c['format']=='TIFF' and not c['transparency_allowed']:
            flatten_artist(a)
        if c['format']!='TIFF':
            if isinstance(a,mpl.image._ImageBase) and a.get_interpolation()=='none':
                a.set_interpolation('nearest')
            if hasattr(a,'set_rasterization_zorder'): a.set_rasterization_zorder(None)
            if a.get_rasterized():a.set_rasterized(False)
        if isinstance(a,Text):
            if 'font_family' in c: a.set_fontfamily(c['font_family'])
            if 'min_font_size_pt' in c: a.set_fontsize(max(a.get_fontsize(),float(c['min_font_size_pt'])))
        if floor and isinstance(a,(Line2D,Patch,Collection)):
            widths=np.atleast_1d(a.get_linewidth())
            if len(widths) and np.any((widths>0)&(widths<floor)):
                fixed=np.where(widths>0,np.maximum(widths,floor),0)
                a.set_linewidth(fixed if isinstance(a,Collection) else float(fixed[0]))
        if floor and isinstance(a,Line2D) and 0<a.get_markeredgewidth()<floor:
            a.set_markeredgewidth(floor)
    compose(fig)
    return W,H

def compact_eps(path):
    import base64,zlib
    data=path.read_bytes()
    # Older Matplotlib embeds a conditional Type 3 emulator in Type 42 programs.
    # Deliver native Type 42 only, preserving the actual sfnts and glyph map.
    if b'/FontType 42 def' in data and b'/sfnts' in data:
        prolog,sep,body=data.partition(b'%%EndProlog')
        fallback=rb'(?ms)^systemdict/resourcestatus known\s+\{42 /FontType resourcestatus[^\n]*\n[^{}]*\{pop pop false\}\{true\}ifelse\}\s+\{true\}ifelse\s+\{/TrueDict where[^\n]*\n/FontType 3 def\s+/TrueState\b.*?^\}if\s*(?=FontName currentdict end definefont pop)'
        if sep:
            prolog=re.sub(fallback,b'',prolog)
            data=prolog+sep+body
            path.write_bytes(data)
    def encode(match):
        raw=bytes.fromhex(match[1].decode('ascii'))
        stream=base64.a85encode(zlib.compress(raw,9),wrapcol=76)
        return (b'currentfile /ASCII85Decode filter /FlateDecode filter false 3 colorimage\n'
                +stream+b'~>\n')
    if b'%%LanguageLevel: 3' in data:
        updated=re.sub(rb'\{\s*currentfile DataString readhexstring pop\s*\} bind false 3 colorimage\s*([0-9a-fA-F\s]+)(?=grestore)',encode,data)
        if len(updated)<len(data): path.write_bytes(updated)

def source_image_dpis(fig):
    out=[]
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    for im in fig.findobj(mpl.image._ImageBase):
        if not im.get_visible():continue
        try:A=im.get_array()
        except Exception:A=None
        if A is None or getattr(A,'size',0)==0:continue
        h,w=A.shape[:2]
        if w<=0 or h<=0:continue
        try:bbox=im.get_window_extent(renderer)
        except Exception:continue
        if bbox.width<=0 or bbox.height<=0:continue
        out.extend([w/(bbox.width/fig.dpi),h/(bbox.height/fig.dpi)])
    return out

def export(fig,c,path,fmt):
    # Use a small safety margin for decimal thresholds after device quantization.
    minimum=c['min_linewidth_pt']
    c['_paint_floor']=minimum+(.001 if minimum and fmt=='PDF' else 0)
    W,H=prepare(fig,c)
    try:c['_source_image_dpis']=source_image_dpis(fig)
    except Exception:c['_source_image_dpis']=[]
    dpi=float(c['dpi'])
    flat=fmt=='EPS' or not c['transparency_allowed']
    floor=c['_paint_floor']
    with mpl.rc_context({'pdf.fonttype':42,'ps.fonttype':42,'pdf.use14corefonts':False,
                         'ps.useafm':False,'savefig.bbox':None,'savefig.transparent':False,
                         'ps.usedistiller':None,'pdf.compression':9,'image.composite_image':False,
                         'hatch.linewidth':max(floor,mpl.rcParams['hatch.linewidth'])}):
        if fmt=='TIFF':
            fig.set_size_inches(*[(round(t*dpi)+.0001)/dpi for t in (W,H)])
            fig.set_dpi(dpi)
            fig.canvas.draw()
            im=Image.fromarray(np.asarray(fig.canvas.buffer_rgba()))
            base=Image.new('RGB',im.size,'white')
            base.paste(im,mask=im.getchannel('A'))
            target=mode(c['color_mode'])
            if target not in ('L','RGB','CMYK'):raise ValueError('unknown color mode')
            base.convert(target).save(path,format='TIFF',dpi=(dpi,dpi),compression=comp(c.get('compression','lzw')))
            return
        with drawing(fmt,c['fonts']=='outline',flat,floor):
            fig.savefig(path,format=fmt.lower(),dpi=dpi+1,transparent=False)
        if fmt=='EPS':compact_eps(path)

def inspect(path,fmt):
    if fmt=='TIFF':
        with Image.open(path) as im:
            im.load()
            if im.format!='TIFF':raise ValueError('unexpected image format')
            tags=im.tag_v2
            dx,dy=[float(tags[k])*(2.54 if tags[296]==3 else 1) for k in (282,283)]
            if tags[296] not in (2,3): raise ValueError('missing resolution unit')
            m=dict(format=im.format,width_mm=25.4*im.width/dx,height_mm=25.4*im.height/dy,
                   pixels=list(im.size),dpi=dx,dpi_y=dy,color_mode='Grayscale' if im.mode=='L' else im.mode,
                   compression='LZW' if tags[259]==5 else im.info.get('compression'),compression_tag=tags[259],
                   transparency='A' in im.getbands(),frames=im.n_frames,vector=False)
            view=im.convert('RGB')
    elif fmt=='PDF':
        m=pdf(path)
        try:
            import fitz
        except ImportError:
            from pypdf import PdfReader
            doc=PdfReader(str(path))
            m.update(frames=len(doc.pages),text_chars=len(doc.pages[0].extract_text().strip()),
                     nonblank=bool(m['paths']>0 or m['image_dpis']),inspection='PDF streams only. Rendering not available.')
            return m
        with fitz.open(path) as doc:
            m['frames']=len(doc)
            m['text_chars']=len(doc[0].get_text().strip())
            pix=doc[0].get_pixmap(dpi=144,alpha=False,colorspace=fitz.csRGB)
            view=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    else:
        m=eps(path)
        m['inspection']='EPS syntax, font, image stream and path inspection only. No interpreter.'
        return m
    # Distinguish an intentional colored background from an empty solid page.
    if fmt=='PDF':
        # Fractional page pixels on the last row/column can have antialiasing.
        region=view.crop((1,1,view.width-1,view.height-1)) if min(view.size)>3 else view
    else:region=view
    variation=any(hi>lo for lo,hi in region.getextrema())
    box=ImageChops.difference(view,Image.new('RGB',view.size,'white')).getbbox()
    corners=[view.getpixel((0,0)),view.getpixel((view.width-1,0)),view.getpixel((0,view.height-1)),view.getpixel((view.width-1,view.height-1))]
    full_bleed=any(c!=(255,255,255) and corners.count(c)>=2 for c in corners)
    if fmt=='PDF' and not full_bleed and variation and min(view.size)>5:
        inner=[view.getpixel((x,y)) for x in (1,view.width-2) for y in (1,view.height-2)]
        full_bleed=inner[0]!=(255,255,255) and len(set(inner))==1
    m.update(render_pixels=list(view.size),ink_bbox_px=box,nonblank=bool(box and variation),
             full_bleed_background=full_bleed,
             edge_clear=True if full_bleed else bool(box and min(box[0],box[1],view.width-box[2],view.height-box[3])>0))
    return m

def audit(c,m):
    checks={}
    raw=c.get('_raw',c)
    def check(k,r,v,ok):
        checks[k]={'required':r,'measured':v,'pass':bool(ok)}
    fmt=c['format']
    for k in ('readable','nonblank','glyph_warnings_absent','source_text_inside'):
        check(k,True,m.get(k),m.get(k) is True)
    if 'edge_clear' in m:check('edge_clear',True,m.get('edge_clear'),m.get('edge_clear') is True)
    check('format',raw.get('format',fmt),m.get('format'),m.get('format')==fmt and m.get('frames')==1)
    x=m.get('width_mm');y=m.get('height_mm')
    check('width_mm',raw.get('width_mm',c['width_mm']),x,x is not None and abs(x-c['width_mm'])<=.5)
    check('height_mm','<= '+str(raw.get('max_height_mm',c['max_height_mm'])),y,y is not None and y<=c['max_height_mm']+.00001)
    size=m['bytes']/1048576
    check('file_size_mb','<= '+str(raw.get('max_file_size_mb',c['max_file_size_mb'])),size,0<size<=c['max_file_size_mb'])
    if fmt=='TIFF':
        check('color_mode',raw.get('color_mode',c.get('color_mode')),m.get('color_mode'),m.get('color_mode')==c['color_mode'])
        if c.get('compression'):
            check('compression',raw.get('compression',c['compression']),m.get('compression'),comp(m.get('compression'))==comp(c['compression']))
        check('dpi',raw.get('dpi',c['dpi']),m.get('dpi'),all(abs(m.get(k,0)-c['dpi'])<.01 for k in ('dpi','dpi_y')))
    else:
        if m.get('source_has_vector',True):
            check('vector',True,m.get('vector'),bool(m.get('vector')))
        if m.get('source_has_text',True) is False:
            check('fonts',raw.get('fonts',c.get('fonts')),'none',True)
        else:
            fonts=m.get('fonts')
            embedded=m.get('embed_fonts') and m.get('text_chars',0)>0
            outline=fonts is not None and not fonts and m.get('text_chars')==0 and not m.get('font_resources')
            measured='outline' if outline else 'TrueType' if embedded else 'unverified'
            check('fonts',raw.get('fonts',c.get('fonts')),measured,embedded if c['fonts']=='embed' else outline)
        required_line='>= '+str(raw.get('min_line_width_pt',c['min_linewidth_pt']))
        if not m.get('has_strokes',True):
            check('min_line_width_pt',required_line,None,True)
        else:
            width=m.get('min_linewidth_pt')
            check('min_line_width_pt',required_line,width,width is not None and width>=c['min_linewidth_pt']-1e-6)
        if m.get('image_dpis'):
            low=min(m['image_dpis'])
            check('dpi','>= '+str(raw.get('dpi',c['dpi'])),low,low>=c['dpi']-.001)
    transparent=m.get('transparency')
    check('transparency','allowed' if raw.get('transparency_allowed',c['transparency_allowed']) else 'none',
          None if transparent is None else 'present' if transparent else 'none',
          transparent is not None and (not transparent or c['transparency_allowed']))
    return checks


def main(req,script,out):
    out.mkdir(parents=True,exist_ok=True)
    raw=json.loads(req.read_text(encoding='utf-8-sig'))
    c=normalize(raw)
    name=c['file_name']
    if Path(name).name!=name or Path(name).suffix.lower() not in ('.tif','.tiff','.pdf','.eps'):
        raise ValueError('Expected a plain artwork filename')
    path=out/name
    fmt=str(c.get('format',path.suffix[1:])).upper()
    if fmt=='TIF': fmt='TIFF'
    c.setdefault('format',fmt)
    if path.suffix.lower() not in {'TIFF':('.tif','.tiff'),'PDF':('.pdf',),'EPS':('.eps',)}.get(fmt,()):
        raise ValueError('Filename and format disagree')
    m={'readable':False}
    written=False
    errors=[]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            sys.path.append(str(script.resolve().parent))
            fig=runpy.run_path(str(script),run_name='artwork_source')['make_figure']()
            with tempfile.TemporaryDirectory(dir=out) as scratch:
                target=Path(scratch)/name
                export(fig,c,target,fmt)
                target.replace(path)
                written=True
            if fmt=='TIFF':fig.set_dpi(144)
            fig.canvas.draw()
            renderer=fig.canvas.get_renderer()
            m['outside_text']=[]
            painted=visible_text(fig)
            for t in painted:
                b=t.get_window_extent(renderer)
                if b.width>1 and b.height>1 and (b.x0<-.5 or b.y0<-.5 or b.x1>fig.bbox.width+.5 or b.y1>fig.bbox.height+.5):
                    m['outside_text'].append(t.get_text())
            m['source_text_inside']=not m['outside_text']
            m['source_has_text']=bool(painted)
            m['source_text_count']=len(painted)
            def _vector(a):
                if isinstance(a,mpl.image._ImageBase):return False
                if not a.get_visible():return False
                return isinstance(a,(Text,Line2D,Patch,Collection))
            m['source_has_vector']=any(_vector(a) for a in fig.findobj())
            m.update(inspect(path,fmt))
            if fmt=='EPS':
                # EPS is not interpreted here. Reject blank source even if the EPS has a page fill.
                rgba=np.asarray(fig.canvas.buffer_rgba())
                variation=bool(np.any(np.ptp(rgba,axis=(0,1))>0))
                m['source_has_variation']=variation
                m['nonblank']=bool(m['nonblank'] and variation)
            m['source_image_dpis']=c.get('_source_image_dpis',[])
            m['readable']=True
        except Exception as exc:
            errors.append(type(exc).__name__+': '+str(exc))
    m['warnings']=sorted(set(str(w.message) for w in caught))
    m['glyph_warnings_absent']=not any('glyph' in s.lower() and 'missing' in s.lower() for s in m['warnings'])
    if written and path.is_file():
        m.update(bytes=path.stat().st_size,file_name=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    else: m['bytes']=0
    checks=audit(c,m)
    failed=[k for k,d in checks.items() if not d['pass']]
    passed=not failed and not errors
    limits=['Rendered ink bounds do not establish semantic completeness; compare proof against source.']
    if fmt=='EPS':limits.append('EPS was inspected structurally; no PostScript interpreter was executed by this script.')
    src_dpis=c.get('_source_image_dpis') or []
    if not written and path.exists():limits.append('Existing artwork belongs to an earlier run and is not part of this result.')
    if src_dpis and min(src_dpis)<c['dpi']:
        limits.append('Embedded raster source native effective resolution is about %.1f dpi, below the requested %s dpi; output sampling density is reported, but native detail remains limited by the source.'%(min(src_dpis),c['dpi']))
    report=dict(file=name,file_name=name,checks=checks,measurements=m,errors=errors,all_pass=passed)
    result=dict(case_id=raw.get('case_id') or req.stem or out.name,status='success' if passed else ('partial' if written else 'blocked'),
        artwork=name if written else None,preflight='preflight.json',
        deliverables=[dict(path=f,exists=True) for f in ([name] if written else [])+['preflight.json']],
        checks=dict(all_pass=passed,failed=failed),gaps=errors+failed,source_refs=[req.name,script.name],
        limits=limits)
    for f,obj in [('preflight.json',report),('result.json',result)]:
        (out/f).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print(result['status'],failed,errors)
    return 0 if passed else 1

if __name__=='__main__':
    if len(sys.argv)!=4:sys.exit('usage: export_artwork.py requirements.json source.py output')
    paths=list(map(Path,sys.argv[1:]))
    try:
        rc=main(*paths)
    except Exception as exc:
        dst=paths[-1]
        dst.mkdir(parents=True,exist_ok=True)
        msg=type(exc).__name__+': '+str(exc)
        if not isinstance(exc,FileExistsError):
            (dst/'preflight.json').write_text(json.dumps(dict(file=None,checks=dict(inputs=dict(required='valid',measured=msg,**{'pass':False})),all_pass=False)),encoding='utf8')
            (dst/'result.json').write_text(json.dumps(dict(status='blocked',gaps=[msg])),encoding='utf8')
        print(msg,file=sys.stderr)
        rc=2
    sys.exit(rc)
