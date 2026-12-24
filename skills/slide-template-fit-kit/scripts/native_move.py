"""Copy local chart data and editable vector groups into a destination master."""
from copy import deepcopy
from hashlib import sha256
from pathlib import PurePosixPath
from pptx.parts.chart import ChartPart
from pptx.opc.package import Part
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches
from pptx.enum.shapes import MSO_SHAPE_TYPE

R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'

def relations(node):
    for child in node.iter():
        for key,val in child.attrib.items():
            if key.startswith(R):yield child,key,val

def chart_copy(part,package):
    # No shared workbook between slides, even when the plan repeats a source page.
    items=[]
    for rel in part.rels.values():
        if rel.is_external:raise ValueError('externally linked chart')
        src=rel.target_part
        if len(src.rels):raise ValueError('nested chart dependency')
        role=rel.reltype.split('/')[-1]
        if role=='package' and str(src.partname).lower().endswith('.xlsx'):
            pattern='/ppt/embeddings/Microsoft_Excel_Sheet%d.xlsx'
        elif role in ('chartStyle','chartColorStyle'):
            pattern='/ppt/charts/'+role+'%d.xml'
        else:raise ValueError('unsupported dependency '+role)
        if any(p==pattern for _,_,p in items):raise ValueError('duplicated chart dependency')
        items.append((rel,src,pattern))
    if not any(p.endswith('xlsx') for _,_,p in items):raise ValueError('no local xlsx')
    dst=ChartPart.load(package.next_partname(ChartPart.partname_template),
                       part.content_type,package,part.blob)
    mapping={}
    for rel,src,pattern in items:
        sub=Part.load(package.next_partname(pattern),src.content_type,package,src.blob)
        mapping[rel.rId]=dst.relate_to(sub,rel.reltype)
    for elem,key,old in list(relations(dst._element)):
        if old not in mapping:raise ValueError('unresolved chart reference')
        elem.set(key,mapping[old])
    return dst

def coordinates(sh,slide,spec,transform):
    target=spec.get('object_targets',{}).get(sh.name,{})
    if 'box_in' in target:
        box=tuple(int(Inches(v)) for v in target['box_in'])
    elif 'placeholder' in target:
        ph=slide.placeholders[int(target['placeholder'])]
        if ph.has_text_frame and ph.text.strip():raise ValueError('occupied placeholder')
        box=(ph.left,ph.top,ph.width,ph.height)
    else:
        sx,sy,dx,dy=transform
        box=(round(sh.left*sx+dx),round(sh.top*sy+dy),round(sh.width*sx),round(sh.height*sy))
    x,y,w,h=box
    if min(w,h)<=0 or min(x,y)<0:raise ValueError('invalid destination box')
    if sh.shape_type==MSO_SHAPE_TYPE.GROUP:
        scale=min(w/sh.width,h/sh.height)
        a,b=round(sh.width*scale),round(sh.height*scale)
        return x+(w-a)//2,y+(h-b)//2,a,b
    return box

def transfer(sh,slide,spec,transform):
    el=deepcopy(sh._element)
    refs=list(relations(el))
    chart=sh.has_chart
    if refs and not (chart and len(refs)==1 and refs[0][0].tag==qn('c:chart')):
        raise ValueError('unsupported link, image or media inside group')
    if chart and not refs:raise ValueError('missing chart relationship')
    # Transform only the outer group. Child coordinates remain in the local system.
    box=coordinates(sh,slide,spec,transform)
    xf=el.find(qn('p:xfrm')) if chart else el.find(qn('p:grpSpPr')).find(qn('a:xfrm'))
    if xf is None:raise ValueError('missing explicit outer geometry')
    for tag,keys,vals in [('a:off',('x','y'),box[:2]),('a:ext',('cx','cy'),box[2:])]:
        for k,v in zip(keys,vals):xf.find(qn(tag)).set(k,str(v))
    for ph in el.xpath('./p:nvGraphicFramePr/p:nvPr/p:ph'):
        ph.getparent().remove(ph)
    tree=slide.shapes._spTree
    start=max(int(n.get('id')) for n in tree.xpath('.//p:cNvPr'))
    ids={}
    for i,prop in enumerate(el.xpath('.//p:cNvPr'),1):
        ids[prop.get('id')]=str(start+i)
        prop.set('id',str(start+i))
    for link in el.xpath('.//a:stCxn|.//a:endCxn'):
        if link.get('id') not in ids:raise ValueError('connector leaves this group')
        link.set('id',ids[link.get('id')])
    record={'name':sh.name,'source_id':sh.shape_id,'box_emu':list(box),'shape_count':len(ids)}
    if chart:
        elem,key,_=refs[0]
        part=chart_copy(sh.chart.part,slide.part.package)
        elem.set(key,slide.part.relate_to(part,RT.CHART))
        record.update(kind='chart',part=str(part.partname),
                      workbook_sha256=sha256(part.chart_workbook.xlsx_part.blob).hexdigest())
    else:record.update(kind='group')
    tree.insert_element_before(el,'p:extLst')
    return record
