"""Read page geometry and painted objects, without relying on export settings."""
import re, math
from pypdf import PdfReader
from pypdf.generic import ContentStream

def pdf(path):
    doc=PdfReader(str(path))
    if len(doc.pages)!=1: raise ValueError('Expected a single page')
    page=doc.pages[0]
    fonts={}; widths=[]; sizes=[]; images=[]; colors=set()
    paths=0; alpha=False
    def visit(stream,res,initial,level=0,paint=(1,'L','L',None,1,1)):
        nonlocal paths,alpha
        if level>16: raise ValueError('Nested forms too deep')
        def lookup(kind,key):
            return res[kind].get_object()[key].get_object()
        stack=[]
        sx,sy=initial
        lw,fill,stroke,fs,ca,CA=paint
        for a,b in ContentStream(stream,doc).operations:
            op=b.decode('latin1')
            if op=='q': stack.append((sx,sy,lw,fill,stroke,fs,ca,CA))
            elif op=='Q': sx,sy,lw,fill,stroke,fs,ca,CA=stack.pop()
            elif op=='cm':
                x,y,z,t=map(float,a[:4])
                sx,sy=math.hypot(x*sx,y*sy),math.hypot(z*sx,t*sy)
            elif op=='w': lw=float(a[0])
            elif op in ('rg','k','g'): fill={'rg':'RGB','k':'CMYK','g':'L'}[op]
            elif op in ('RG','K','G'): stroke={'RG':'RGB','K':'CMYK','G':'L'}[op]
            elif op=='gs':
                state=lookup('/ExtGState',a[0])
                ca,CA=float(state.get('/ca',ca)),float(state.get('/CA',CA))
                if str(state.get('/SMask','/None'))!='/None':
                    alpha=True
            elif op=='Tf':
                f=lookup('/Font',a[0])
                fs=float(a[1])*min(sx,sy)
                base=f['/DescendantFonts'][0].get_object() if '/DescendantFonts' in f else f
                desc=base['/FontDescriptor'] if '/FontDescriptor' in base else {}
                fonts[str(f.get('/BaseFont',a[0]))]=dict(type=str(base.get('/Subtype')),
                    embedded=any(k in desc and bool(desc[k].get_data()) for k in ('/FontFile','/FontFile2','/FontFile3')))
            elif op in ('Tj','TJ',"'",'"'):
                alpha |= ca<1
                colors.add(fill)
                if fs: sizes.append(fs)
            elif op in ('S','s','B','B*','b','b*','f','F','f*'):
                paths+=1
                if op not in ('f','F','f*'):
                    alpha |= CA<1
                    widths.append(lw*min(sx,sy))
                    colors.add(stroke)
                if op not in ('S','s'):
                    alpha |= ca<1
                    colors.add(fill)
            elif op=='Do':
                obj=lookup('/XObject',a[0])
                if obj['/Subtype']=='/Image':
                    if '/SMask' in obj: alpha=True
                    cs=str(obj.get('/ColorSpace'))
                    colors.add('CMYK' if 'CMYK' in cs else 'RGB' if 'RGB' in cs else 'L' if 'Gray' in cs else 'unknown')
                    images.extend([72*int(obj['/Width'])/sx,72*int(obj['/Height'])/sy])
                elif obj['/Subtype']=='/Form':
                    r=obj['/Resources'] if '/Resources' in obj else res
                    # A repeated marker can inherit its stroke from the calling page.
                    visit(obj,r,(sx,sy),level+1,(lw,fill,stroke,fs,ca,CA))
    visit(page.get_contents(),page['/Resources'],(1,1))
    box=page.mediabox
    resources=page['/Resources']
    declared=resources['/Font'] if '/Font' in resources else {}
    for gs in (resources['/ExtGState'].values() if '/ExtGState' in resources else []):
        gs=gs.get_object()
        alpha |= any(0<float(gs.get(k,1))<1 for k in ('/ca','/CA'))
        alpha |= str(gs.get('/SMask','/None'))!='/None'
    return dict(format='PDF',font_resources=len(declared),width_mm=float(box.width)*25.4/72,height_mm=float(box.height)*25.4/72,
        paths=paths,vector=paths>0,has_strokes=bool(widths),fonts=fonts,
        embed_fonts=bool(fonts) and all(f['embedded'] and f['type']!='/Type3' for f in fonts.values()),
        transparency=alpha,min_linewidth_pt=min(widths,default=None),min_font_size_pt=min(sizes,default=None),
        image_dpis=images,color_spaces=sorted(colors),color_mode=next(iter(colors-{'L'}),'L') if len(colors-{'L'})<=1 else 'mixed')

def eps(path):
    s=path.read_bytes().decode('latin1')
    if not s.startswith('%!PS-Adobe') or 'EPSF' not in s.splitlines()[0]:
        raise ValueError('Not an EPS file')
    b=re.search(r'^%%HiResBoundingBox:\s*([-\d. ]+)',s,re.M) or re.search(r'^%%BoundingBox:\s*([-\d. ]+)',s,re.M)
    x,y,X,Y=map(float,b[1].split())
    body=s.split('%%EndProlog')[-1]
    if body.count('showpage')!=1 or '%%EndProlog' not in s: raise ValueError('EPS page structure')
    if re.search(r'set(?:opacity|shape)alpha|/SMask',body):raise ValueError('unexpected transparency operator')
    import base64,zlib
    blobs=re.findall(r'false 3 colorimage\s+(.*?)\s*grestore',body,re.S)
    dims=re.findall(r'/DataString \d+ string def\s+(\d+) (\d+) 8',body)
    if len(blobs)!=len(dims):raise ValueError('incomplete raster stream')
    for data,(w,h) in zip(blobs,dims):
        raw=zlib.decompress(base64.a85decode(data[:-2].encode())) if data.endswith('~>') else bytes.fromhex(data)
        if len(raw)!=3*int(w)*int(h):raise ValueError('raster length mismatch')
    widths=[float(x) for x in re.findall(r'(?m)^([\d.]+) setlinewidth',body)]
    fonts=sorted(set(re.findall(r'/(\S+) [\d.]+ selectfont',body)))
    included=re.findall(r'/FontName\s+/([^\s]+)',s)
    paths=len(re.findall(r'(?m)^(?:stroke|fill)\s*$',body))
    glyphs=len(re.findall(r'\bglyphshow\b',body))
    result=dict(format='EPS',frames=1,nonblank=bool(paths>0 or blobs or glyphs),text_chars=glyphs,font_resources=len(included),width_mm=(X-x)*25.4/72,height_mm=(Y-y)*25.4/72,
                bounding_box=[x,y,X,Y],transparency=False,paths=paths,vector=paths>0,has_strokes=bool(widths),
                fonts=fonts,embed_fonts=bool(fonts) and set(fonts)<=set(included) and '/sfnts' in s and '/FontType 42' in s and not re.search(r'/FontType\s+3\b',s),
                min_linewidth_pt=min(widths,default=None))
    if 'Matplotlib' in s[:1024]:
        dpis=[]
        for w,h,xp,yp in re.findall(r'([\d.]+) ([\d.]+) scale\s+/DataString \d+ string def\s+(\d+) (\d+) 8',body):
            dpis.extend([72*int(xp)/float(w),72*int(yp)/float(h)])
        result['image_dpis']=dpis
        pts=[float(t) for t in re.findall(r'/\S+ ([\d.]+) selectfont',body)]
        result['min_font_size_pt']=min(pts,default=None)
        result['color_mode']='RGB' if 'setrgbcolor' in body or 'colorimage' in body else 'L'
    return result
