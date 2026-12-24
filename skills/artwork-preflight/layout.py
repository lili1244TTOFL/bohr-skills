"""Measure in the destination frame, keeping data and axes limits intact."""
from matplotlib.transforms import Bbox
from matplotlib.text import Text

def painted_text(fig):
    """Inspect text that actually participated in a draw, not unused tick objects."""
    renderer=fig.canvas.get_renderer()
    original=renderer.draw_text
    seen=set()
    def record(gc,x,y,s,prop,angle,ismath=False,mtext=None,**kwargs):
        if mtext is not None and str(s).strip():
            seen.add(mtext)
        return original(gc,x,y,s,prop,angle,ismath=ismath,mtext=mtext,**kwargs)
    renderer.draw_text=record
    try:
        fig.canvas.draw()
    finally:
        renderer.draw_text=original
    return seen

def visible_text(fig):
    drawn=painted_text(fig)
    for t in fig.findobj(Text):
        if t in drawn:continue
        if '\n' in t.get_text() and t.get_visible() and (t.axes is None or t.axes.get_visible()):
            drawn.add(t)
    return [t for t in drawn if t.get_visible() and t.get_text().strip()]

def fit_label(t,renderer,width,height):
    if not (t.get_visible() and t.get_text().strip()):return
    b=t.get_window_extent(renderer)
    factor=min(1.,width/max(1,b.width),height/max(1,b.height))
    if factor<1:
        old=t.get_fontsize()
        t.set_fontsize(min(old,max(5.5,old*factor*.98)))

def compose(fig):
    """Reserve space for outer headings; align subplot decorations before margin checks."""
    fig.canvas.draw()
    r=fig.canvas.get_renderer()
    w,h=fig.bbox.size
    gap=max(3,fig.dpi*.032)
    low,high=legend_strip(fig,r,w,h,gap),h
    auto=fig.get_layout_engine() is not None
    for t in fig.texts:
        if not t.get_visible() or not t.get_text().strip():continue
        trans=t.get_transform()
        if trans is not fig.transFigure and trans is not fig.transSubfigure:continue
        x,y=t.get_position()
        if not (-.12<=x<=1.12 and -.12<=y<=1.12):continue
        fit_label(t,r,w-2*gap,h-2*gap)
        b=t.get_window_extent(r)
        dx=max(0,gap-b.x0)-max(0,b.x1+gap-w)
        dy=max(0,gap-b.y0)-max(0,b.y1+gap-h)
        if dx or dy:t.set_position((x+dx/w,y+dy/h))
        b=t.get_window_extent(r)
        if b.y0>.76*h:high=min(high,b.y0-gap)
        elif b.y1<.24*h:low=max(low,b.y1+gap)
    for legend in fig.legends:
        if not legend.get_visible():continue
        b=legend.get_window_extent(r)
        dx=max(0,gap-b.x0)-max(0,b.x1+gap-w)
        dy=max(0,gap-b.y0)-max(0,b.y1+gap-h)
        if dx or dy:
            box=legend.get_bbox_to_anchor().translated(dx,dy)
            legend.set_bbox_to_anchor(box.transformed(fig.transFigure.inverted()),transform=fig.transFigure)
            b=legend.get_window_extent(r)
        if b.y0>.72*h:high=min(high,b.y0-gap)
        elif b.y1<.28*h:low=max(low,b.y1+gap)
    axes=[a for a in fig.axes if a.get_visible()]
    for a in axes:
        if a.axison:arrange_ticks(a,r)
        for axis in (a.xaxis,a.yaxis):
            if axis.get_visible() and a.axison:
                fit_axis_label(axis.label,r,w*.90,(high-low)*.90)
    if not axes:return
    if auto:
        fig.canvas.draw()
        fig.set_layout_engine('none')
    # For regular grids, solve internal gaps as well as the four outer margins.
    normal=all(getattr(a,'get_subplotspec',lambda:None)() is not None
               and a.get_axes_locator() is None and not a.images for a in axes)
    if not auto and normal and len(axes)>1 and high-low>h*.55:
        specs=[a.get_subplotspec() for a in axes]
        if len({s.get_gridspec() for s in specs})==1 and len(set(specs))==len(specs):
            top=high/h if getattr(fig,'_suptitle',None) is None else 1.
            bottom=low/h if getattr(fig,'_supxlabel',None) is None else 0.
            fig.tight_layout(pad=.62,h_pad=.75,w_pad=.85,rect=(0,bottom,1,top))
            fig.canvas.draw()
    for _ in range(8):
        fig.canvas.draw()
        boxes=[a.get_tightbbox(r) for a in axes]
        boxes=[b for b in boxes if b is not None and b.width>0 and b.height>0]
        if not boxes:break
        b=Bbox.union(boxes)
        left=max(0,gap-b.x0);right=max(0,b.x1-w+gap)
        bottom=max(0,low+gap-b.y0);top=max(0,b.y1-high+gap)
        if max(left,right,top,bottom)<.35:break
        # Translate if possible before shrinking. Ancillary labels have fixed physical sizes.
        dx=left-right
        dy=bottom-top
        dx=min(max(dx,gap-b.x0),w-gap-b.x1) if b.width<=w-2*gap else 0.
        dy=min(max(dy,low+gap-b.y0),high-gap-b.y1) if b.height<=high-low-2*gap else 0.
        if dx:left=right=0
        if dy:bottom=top=0
        originals=[a.get_position(original=True).frozen() for a in axes]
        grid=Bbox.union(originals)
        sx=1-(left+right)/max(1,grid.width*w)
        sy=1-(bottom+top)/max(1,grid.height*h)
        if min(sx,sy)<.2:break
        for a,p in zip(axes,originals):
            a.set_position([grid.x0+(p.x0-grid.x0)*sx+(left+dx)/w,
                            grid.y0+(p.y0-grid.y0)*sy+(bottom+dy)/h,p.width*sx,p.height*sy])
        if _ in (0,2):
            for a in axes:
                for title in (a.title,a._left_title,a._right_title):
                    fit_label(title,r,max(a.bbox.width,w*.63) if len(axes)==1 else a.bbox.width,h)
    fig.canvas.draw()

def fit_axis_label(label,r,width,height):
    """Wrap an overlong physical axis title at a word break before shrinking."""
    import re
    s=label.get_text()
    if not s or not label.get_visible():return
    b=label.get_window_extent(r)
    if (b.width>width or b.height>height) and '\n' not in s and '$' not in s:
        breaks=list(re.finditer(r' +',s))
        if breaks:
            mid=min(breaks,key=lambda m:abs(m.start()-len(s)*.5))
            proposal=s[:mid.start()]+'\n'+s[mid.end():]
            label.set_text(proposal)
            p=label.get_window_extent(r)
            if max(p.width/width,p.height/height)>=max(b.width/width,b.height/height):
                label.set_text(s)
    fit_label(label,r,width,height)

def arrange_ticks(ax,r):
    labels=[t for t in ax.get_xticklabels() if t.get_visible() and t.get_text().strip()]
    if len(labels)<2 or any(t.get_rotation()!=0 for t in labels):return
    boxes=sorted((t.get_window_extent(r) for t in labels),key=lambda b:b.x0)
    if all(a.x1+2<b.x0 for a,b in zip(boxes,boxes[1:])):return
    # Rotate only when necessary, preserving all categories and values.
    spacing=min(b.x0+b.width/2-a.x0-a.width/2 for a,b in zip(boxes,boxes[1:]))
    for t in labels:
        t.set_rotation_mode('anchor')
        t.set_ha('right')
        t.set_va('center')
        t.set_rotation(55 if spacing>1.35*max(b.height for b in boxes) else 90)
        if t.get_fontsize()>8:t.set_fontsize(8)

def legend_strip(fig,r,w,h,gap):
    """Move only overflowing external legends into reserved page space."""
    low=0.
    from matplotlib.transforms import Bbox
    legends=list(fig.legends)+[a.get_legend() for a in fig.axes]
    for leg in legends:
        if leg is None or not leg.get_visible():continue
        b=leg.get_window_extent(r)
        if b.x0>=gap and b.x1<=w-gap:continue
        if not hasattr(leg,'set_loc'):continue
        if b.width>w-4*gap:
            for _ in range(4):
                for t in leg.get_texts():
                    if t.get_fontsize()>6:
                        t.set_fontsize(max(6,t.get_fontsize()*(w-4*gap)/b.width*.96))
                b=leg.get_window_extent(r)
                if b.width<=w-4*gap:break
        if b.height>h*.45 or b.width>w-2*gap:continue
        low+=gap
        leg.borderaxespad=0
        leg.set_loc('lower center')
        leg.set_bbox_to_anchor((.5,low/h),transform=fig.transFigure)
        leg.set_in_layout(False)
        low=leg.get_window_extent(r).y1+gap
    return low
