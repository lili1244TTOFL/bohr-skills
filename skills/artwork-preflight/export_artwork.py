"""Export an existing trusted Matplotlib figure and inspect the saved bytes."""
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
from inspect_vector import pdf,eps

def normalize(raw):
    c={k:v for k,v in raw.items() if v is not None}
    c['format']=c['format'].upper()
    c['min_linewidth_pt']=float(c.get('min_line_width_pt',0))
    if not isinstance(c['transparency_allowed'],bool):raise ValueError('transparency_allowed must be boolean')
    if c['format']!='TIFF' and c['fonts'] not in ('embed','outline'):raise ValueError('unknown font policy')
    for key in ('dpi','width_mm','max_height_mm','max_file_size_mb'):
        if not math.isfinite(float(c[key])) or float(c[key])<=0:raise ValueError('invalid '+key)
    return c

def mode(x):
    return {'GRAYSCALE':'L','GREYSCALE':'L','GRAY':'L','GREY':'L','SRGB':'RGB'}.get(str(x).upper(),str(x).upper())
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
    floor=float(c.get('min_linewidth_pt',0))
    for a in fig.findobj():
        if c['format']=='TIFF' and not c['transparency_allowed']:
            flatten_artist(a)
        if c['format']!='TIFF':
            if isinstance(a,mpl.image.AxesImage) and a.get_interpolation()=='none':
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
    for label in fig.texts:
        if label.get_visible() and label.get_transform() is fig.transFigure:
            b=label.get_window_extent(fig.canvas.get_renderer())
            x,y=label.get_position()
            if 0<=x<=1 and 0<=y<=1:
                gap=4
                dx=max(0,gap-b.x0)-max(0,b.x1+gap-fig.bbox.width)
                dy=max(0,gap-b.y0)-max(0,b.y1+gap-fig.bbox.height)
                if dx or dy:label.set_position((x+dx/fig.bbox.width,y+dy/fig.bbox.height))
    # Reserve margins without changing page dimensions, scales or data limits.
    for _ in range(7):
        fig.canvas.draw()
        b=fig.get_tightbbox(fig.canvas.get_renderer())
        if b is None: break
        d=[max(0,t+.045) for t in (-b.x0,-b.y0,b.x1-W,b.y1-H)]
        if max(d)<.002: break
        if fig.get_layout_engine() is not None: fig.set_layout_engine('none')
        boxes=[(ax,ax.get_position(original=True).frozen()) for ax in fig.axes]
        sx,sy=1-(d[0]+d[2])/W,1-(d[1]+d[3])/H
        if min(sx,sy)<.5: break
        for ax,p in boxes:
            ax.set_position([d[0]/W+p.x0*sx,d[1]/H+p.y0*sy,p.width*sx,p.height*sy])
    return W,H

def compact_eps(path):
    import base64,zlib
    data=path.read_bytes()
    def encode(match):
        raw=bytes.fromhex(match[1].decode('ascii'))
        stream=base64.a85encode(zlib.compress(raw,9),wrapcol=76)
        return (b'currentfile /ASCII85Decode filter /FlateDecode filter false 3 colorimage\n'
                +stream+b'~>\n')
    if b'%%LanguageLevel: 3' in data:
        updated=re.sub(rb'\{\s*currentfile DataString readhexstring pop\s*\} bind false 3 colorimage\s*([0-9a-fA-F\s]+)(?=grestore)',encode,data)
        if len(updated)<len(data): path.write_bytes(updated)

def export(fig,c,path,fmt):
    W,H=prepare(fig,c)
    dpi=float(c['dpi'])
    flat=fmt=='EPS' or not c['transparency_allowed']
    floor=c['min_linewidth_pt']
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
                     nonblank=bool(m['paths']>1 or m['image_dpis']),inspection='PDF streams only. Rendering not available.')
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
    box=ImageChops.difference(view,Image.new('RGB',view.size,'white')).getbbox()
    m.update(render_pixels=list(view.size),ink_bbox_px=box,nonblank=bool(box),
             edge_clear=bool(box and min(box[0],box[1],view.width-box[2],view.height-box[3])>0))
    return m

def audit(c,m):
    checks={}
    def check(k,r,v,ok):
        checks[k]={'required':r,'measured':v,'pass':bool(ok)}
    fmt=c['format']
    for k in ('readable','nonblank','glyph_warnings_absent','source_text_inside'):
        check(k,True,m.get(k),m.get(k) is True)
    if 'edge_clear' in m:check('edge_clear',True,m.get('edge_clear'),m.get('edge_clear') is True)
    check('format',fmt,m.get('format'),m.get('format')==fmt and m.get('frames')==1)
    x=m.get('width_mm');y=m.get('height_mm')
    check('width_mm',c['width_mm'],x,x is not None and abs(x-c['width_mm'])<=.5)
    check('height_mm','<= '+str(c['max_height_mm']),y,y is not None and y<=c['max_height_mm']+.00001)
    size=m['bytes']/1048576
    check('file_size_mb','<= '+str(c['max_file_size_mb']),size,0<size<=c['max_file_size_mb'])
    if fmt=='TIFF':
        check('color_mode',c['color_mode'],m.get('color_mode'),m.get('color_mode')==c['color_mode'])
        if c.get('compression'):
            check('compression',c['compression'],m.get('compression'),comp(m.get('compression'))==comp(c['compression']))
        check('dpi',c['dpi'],m.get('dpi'),all(abs(m.get(k,0)-c['dpi'])<.01 for k in ('dpi','dpi_y')))
    else:
        check('vector',True,m.get('vector'),m.get('vector'))
        fonts=m.get('fonts')
        embedded=m.get('embed_fonts') and m.get('text_chars',0)>0
        outline=fonts is not None and not fonts and m.get('text_chars')==0 and not m.get('font_resources')
        measured='outline' if outline else 'TrueType' if embedded else 'unverified'
        check('fonts',c['fonts'],measured,embedded if c['fonts']=='embed' else outline)
        width=m.get('min_linewidth_pt')
        check('min_line_width_pt','>= '+str(c['min_linewidth_pt']),width,
              width is not None and width>=c['min_linewidth_pt']-1e-6)
        if m.get('image_dpis'):
            low=min(m['image_dpis'])
            check('dpi','>= '+str(c['dpi']),low,low>=c['dpi']-.001)
    transparent=m.get('transparency')
    check('transparency','allowed' if c['transparency_allowed'] else 'none',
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
    if path.exists() or (out/'preflight.json').exists() or (out/'result.json').exists(): raise FileExistsError('Use a fresh output directory')
    m={'readable':False}
    errors=[]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            sys.path.append(str(script.resolve().parent))
            fig=runpy.run_path(str(script),run_name='artwork_source')['make_figure']()
            export(fig,c,path,fmt)
            if fmt=='TIFF':fig.set_dpi(144)
            fig.canvas.draw()
            renderer=fig.canvas.get_renderer()
            m['outside_text']=[]
            unused=set()
            for ax in fig.axes:
                for axis in (ax.xaxis,ax.yaxis):
                    placed=set(axis._update_ticks())
                    for tick in axis.get_major_ticks()+axis.get_minor_ticks():
                        if tick not in placed or not axis.get_visible() or not ax.axison:
                            unused.update((tick.label1,tick.label2))
            for t in fig.findobj(Text):
                if t in unused: continue
                if t.get_visible() and t.get_text().strip():
                    b=t.get_window_extent(renderer)
                    if b.width>1 and b.height>1 and (b.x0<-.5 or b.y0<-.5 or b.x1>fig.bbox.width+.5 or b.y1>fig.bbox.height+.5):
                        m['outside_text'].append(t.get_text())
            m['source_text_inside']=not m['outside_text']
            m.update(inspect(path,fmt))
            m['readable']=True
        except Exception as exc:
            errors.append(type(exc).__name__+': '+str(exc))
    m['warnings']=sorted(set(str(w.message) for w in caught))
    m['glyph_warnings_absent']=not any('glyph' in s.lower() and 'missing' in s.lower() for s in m['warnings'])
    if path.is_file():
        m.update(bytes=path.stat().st_size,file_name=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    else: m['bytes']=0
    checks=audit(c,m)
    failed=[k for k,d in checks.items() if not d['pass']]
    passed=not failed and not errors
    report=dict(file=name,file_name=name,checks=checks,measurements=m,errors=errors,all_pass=passed)
    result=dict(case_id=raw.get('case_id'),status='success' if passed else ('partial' if path.exists() else 'blocked'),
        artwork=name if path.exists() else None,preflight='preflight.json',
        deliverables=[dict(path=f,exists=True) for f in ([name] if path.exists() else [])+['preflight.json']],
        checks=dict(all_pass=passed,failed=failed),gaps=errors+failed,source_refs=[req.name,script.name],
        limits=['Rendered ink bounds do not establish semantic completeness; compare proof against source.'])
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
        if not (dst/'preflight.json').exists():
            (dst/'preflight.json').write_text(json.dumps(dict(file=None,checks=dict(inputs=dict(required='valid',measured=msg,**{'pass':False})),all_pass=False)),encoding='utf8')
            (dst/'result.json').write_text(json.dumps(dict(status='blocked',gaps=[msg])),encoding='utf8')
        print(msg,file=sys.stderr)
        rc=2
    sys.exit(rc)
