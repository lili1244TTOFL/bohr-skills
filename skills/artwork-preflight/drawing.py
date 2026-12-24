"""Adapt the Matplotlib renderer without replacing the figure with a bitmap."""
from contextlib import contextmanager
import numpy as np
import inspect
import math


from matplotlib.backend_bases import RendererBase
from matplotlib.backends.backend_pdf import RendererPdf
from matplotlib.backends.backend_ps import RendererPS

def composite(c):
    if c is None or len(c)<4 or c[3]==1:
        return c
    a=float(c[3])
    if a<=0:
        return None
    return tuple(a*float(x)+(1-a) for x in c[:3])+(1.,)

@contextmanager
def drawing(fmt, outline, flat, floor):
    cls={'PDF':RendererPdf,'EPS':RendererPS}.get(fmt)
    text_path=RendererBase._draw_text_as_path
    has_mtext='mtext' in inspect.signature(text_path).parameters
    own={}
    def wrap(name,fn):
        own[name]=cls.__dict__.get(name)
        setattr(cls,name,fn)
    def gc_copy(self,gc,face):
        g=self.new_gc()
        g.copy_properties(gc)
        color=gc.get_rgb()
        a=gc.get_alpha() if gc.get_forced_alpha() else None
        def apply(c):
            if c is None:return None
            if a is not None and len(c)>=4 and c[3]!=0:c=(*c[:3],a)
            return composite(c) if flat else c
        if flat:
            g.set_alpha(None)
            new=apply(color)
            if new is None:
                g.set_linewidth(0)
                new=(0.,0.,0.,1.)
            g.set_foreground(new,isRGBA=True)
        if floor and 0<g.get_linewidth()<floor:g.set_linewidth(floor)
        return g,apply(face)
    def patch(name):
        orig=getattr(cls,name)
        if name=='draw_path':
            def draw(self,gc,path,transform,rgbFace=None):
                g,f=gc_copy(self,gc,rgbFace)
                return orig(self,g,path,transform,f)
        elif name=='draw_markers':
            def draw(self,gc,marker_path,marker_trans,path,trans,rgbFace=None):
                g,f=gc_copy(self,gc,rgbFace)
                # Some PS backends format marker widths with a single decimal place.
                if fmt=='EPS' and g.get_linewidth()>0 and round(g.get_linewidth(),1)<floor:
                    g.set_linewidth(math.ceil(10*floor)/10)
                return orig(self,g,marker_path,marker_trans,path,trans,f)
        elif name=='draw_text':
            def draw(self,gc,x,y,s,prop,angle,ismath=False,mtext=None):
                if flat and gc.get_rgb()[3]==0:return
                g,_=gc_copy(self,gc,None)
                if outline:
                    options={'mtext':mtext} if has_mtext else {}
                    return text_path(self,g,x,y,s,prop,angle,ismath,**options)
                return orig(self,g,x,y,s,prop,angle,ismath,mtext)
        elif name=='draw_image':
            def draw(self,gc,x,y,im,transform=None):
                if flat and im.shape[-1]==4 and np.min(im[:,:,3])<255:
                    im=im.copy()
                    for ch in range(3):
                        v=im[:,:,ch].astype('uint16')
                        im[:,:,ch]=255-((255-v)*im[:,:,3]+127)//255
                    im[:,:,3]=255
                if transform is None:return orig(self,gc,x,y,im)
                return orig(self,gc,x,y,im,transform)
        wrap(name,draw)
    try:
        for n in ['draw_path','draw_markers','draw_text','draw_image']:patch(n)
        if flat:
            triangles=cls.draw_gouraud_triangles
            def shade(self,gc,points,colors,trans):
                # Preserve vector interpolation. Flatten each vertex before the
                # PDF renderer has an opportunity to create a transparency mask.
                if colors.shape[-1]==4:
                    colors=colors.copy()
                    colors[...,:3]=1-(1-colors[...,:3])*colors[...,3:]
                    colors[...,3]=1.
                g,_=gc_copy(self,gc,None)
                return triangles(self,g,points,colors,trans)
            wrap('draw_gouraud_triangles',shade)
        if fmt!='TIFF':
            original=cls.draw_path_collection
            def collection(self,gc,master,paths,transforms,offsets,ot,fc,ec,widths,*args,**kwargs):
                def colors(v):
                    if not flat or not len(v):return v
                    a=np.array(v,dtype=float,copy=True)
                    mask=a[:,3]>0
                    a[mask,:3]=1-(1-a[mask,:3])*a[mask,3:4]
                    a[mask,3]=1
                    return a
                g,_=gc_copy(self,gc,None)
                widths=np.asarray(widths)
                return original(self,g,master,paths,transforms,offsets,ot,colors(fc),colors(ec),
                                np.where(widths>0,np.maximum(widths,floor),widths),*args,**kwargs)
            wrap('draw_path_collection',collection)
        yield
    finally:
        for name,value in own.items():
            if value is None:delattr(cls,name)
            else:setattr(cls,name,value)


def flatten_artist(art):
    """White-matte semi-transparent artist colors before drawing opaque TIFF."""
    from matplotlib.colors import to_rgba
    from matplotlib.text import Text
    from matplotlib.lines import Line2D
    from matplotlib.collections import Collection
    from matplotlib.patches import Patch
    from matplotlib.image import _ImageBase
    def matte(color):
        return composite(color) or 'none'
    if isinstance(art,_ImageBase):
        # Work after resampling so scalar data, normalization and color bars survive.
        render=art.make_image
        def opaque_image(*args,**kwargs):
            buf,x,y,transform=render(*args,**kwargs)
            if buf is not None and buf.shape[-1]==4 and buf.dtype==np.uint8:
                buf=buf.copy()
                alpha=buf[...,3]
                for ch in range(3):
                    channel=buf[...,ch]
                    channel[:]=255-((255-channel.astype('uint16'))*alpha+127)//255
                alpha[alpha>0]=255
            return buf,x,y,transform
        art.make_image=opaque_image
    elif isinstance(art,Collection):
        if art.get_array() is not None:
            update=art.update_scalarmappable
            def opaque_colors():
                update()
                for key in ('_facecolors','_edgecolors'):
                    rgba=getattr(art,key,None)
                    if not isinstance(rgba,np.ndarray) or not rgba.size:continue
                    a=rgba[...,3:4]
                    if not np.any((a>0)&(a<1)):continue
                    out=rgba.copy()
                    out[...,:3]=1-(1-rgba[...,:3])*a
                    out[...,3]=(a[...,0]>0)
                    setattr(art,key,out)
            art.update_scalarmappable=opaque_colors
            return
        face,edge=art.get_facecolors().copy(),art.get_edgecolors().copy()
        if not any(np.any((cs[:,3]>0)&(cs[:,3]<1)) for cs in (face,edge)):return
        art.set_alpha(None)
        for setter,cs in [(art.set_facecolors,face),(art.set_edgecolors,edge)]:
            if len(cs):setter([matte(x) for x in cs])
    elif isinstance(art,Patch):
        f,e=art.get_facecolor(),art.get_edgecolor()
        if any(0<x[3]<1 for x in (f,e)):
            art.set_alpha(None)
            art.set_facecolor(matte(f))
            art.set_edgecolor(matte(e))
    elif isinstance(art,(Line2D,Text)):
        pairs=[(art.set_color,art.get_color())]
        if isinstance(art,Line2D):
            pairs.extend([(art.set_markerfacecolor,art.get_markerfacecolor()),
                          (art.set_markeredgecolor,art.get_markeredgecolor())])
        colors=[(fn,to_rgba(v,art.get_alpha())) for fn,v in pairs]
        if any(0<rgba[3]<1 for _,rgba in colors):
            art.set_alpha(None)
            for fn,rgba in colors:fn(matte(rgba))
