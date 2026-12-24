"""Guarded correction of native text, cells, and simple category-chart values."""
from decimal import Decimal
from io import BytesIO
import re,posixpath
from zipfile import ZipFile
from lxml import etree as ET
from pptx.oxml.ns import qn

def unique(items,why):
    items=list(items)
    if len(items)!=1:raise ValueError('expected one '+why+', got '+str(len(items)))
    return items[0]

def number(x):
    d=Decimal(str(x))
    if not d.is_finite():raise ValueError('nonfinite correction')
    return d

def reference(formula,index):
    # Support one vertical contiguous series. Reject external references.
    m=re.fullmatch(r"(?:'((?:[^']|'')+)'|([^'!\[\]]+))!\$?([A-Z]+)\$?(\d+)(?::\$?\3\$?(\d+))?",formula or '')
    if not m:raise ValueError('expected a single vertical worksheet range')
    sheet=(m[1] or m[2]).replace("''","'")
    row=int(m[4])+index
    if row>int(m[5] or m[4]):raise ValueError('point outside range')
    return sheet,m[3]+str(row)

def xml(z,name):
    return ET.fromstring(z.read(name),parser=ET.XMLParser(resolve_entities=False,no_network=True))

def update_book(blob,coords,before,after):
    result=BytesIO()
    with ZipFile(BytesIO(blob)) as src:
        if any('externalLinks/' in n or '_xmlsignatures/' in n for n in src.namelist()):
            raise ValueError('external or signed workbook')
        book=xml(src,'xl/workbook.xml')
        sheet,addr=coords[-1]
        if any(s!=sheet for s,_ in coords):raise ValueError('different worksheets')
        node=unique((n for n in book.findall('.//{*}sheet') if n.get('name')==sheet),'worksheet')
        rels=xml(src,'xl/_rels/workbook.xml.rels')
        rel=unique((n for n in rels if n.get('Id')==node.get(qn('r:id'))),'sheet relation')
        path=posixpath.normpath(posixpath.join('xl',rel.get('Target'))).lstrip('/')
        if not path.startswith('xl/worksheets/'):raise ValueError('invalid worksheet')
        root=xml(src,path)
        if root.find('.//{*}f') is not None:raise ValueError('formula worksheet requires recalculation')
        def cell(a):return unique(root.findall(".//{*}c[@r='%s']"%a),'cell '+a)
        def label(c):
            if c.get('t')=='inlineStr':node=c
            elif c.get('t')=='s':
                node=xml(src,'xl/sharedStrings.xml')[int(c.findtext('{*}v'))]
            else:return c.findtext('{*}v')
            return ''.join(t.text or '' for t in node.iterfind('.//{*}t'))
        for (_,a),expected in zip(coords[:2],before[:2]):
            if label(cell(a))!=expected:raise ValueError('workbook label mismatch '+a)
        dst=cell(addr)
        if dst.get('t','n')!='n' or number(dst.findtext('{*}v'))!=number(before[2]):
            raise ValueError('workbook value differs from cache')
        dst.find('{*}v').text=str(number(after))
        with ZipFile(result,'w') as out:
            for info in src.infolist():
                data=ET.tostring(root,encoding='utf-8',xml_declaration=True,standalone=True) if info.filename==path else src.read(info)
                out.writestr(info,data)
    return result.getvalue()

def correct_chart(shape,p):
    part=shape.chart.part
    if any(rel.is_external for rel in part.rels.values()):raise ValueError('linked chart')
    book=part.chart_workbook.xlsx_part
    if not book:raise ValueError('local workbook required')
    for target in (part,book):
        uses=sum(1 for rel in target.package.iter_rels() if not rel.is_external and rel.target_part is target)
        if uses!=1:raise ValueError('shared chart or workbook')
    ser=unique((n for n in part._element.xpath('.//c:ser')
                if n.xpath('./c:tx/c:strRef/c:strCache/c:pt/c:v/text()')==[p['series']]),'series')
    label=unique((n for n in ser.xpath('./c:cat/c:strRef/c:strCache/c:pt')
                  if n.findtext(qn('c:v'))==p['category']),'category')
    i=int(label.get('idx'))
    val=unique(ser.xpath('./c:val/c:numRef/c:numCache/c:pt[@idx="%d"]/c:v'%i),'point')
    if number(val.text)!=number(p['before']):raise ValueError('chart old value mismatch')
    coords=[reference(unique(ser.xpath('./c:'+role+'/*/c:f/text()'),role),index)
            for role,index in [('tx',0),('cat',i),('val',i)]]
    book.blob=update_book(book.blob,coords,[p['series'],p['category'],p['before']],p['after'])
    val.text=str(number(p['after']))
    return [str(x.partname).lstrip('/') for x in (part,book)],'!'.join(coords[-1])

def correct_text(shape,p):
    if shape.has_table:
        i,j=p['cell']
        if min(i,j)<0:raise ValueError('negative cell')
        cell=shape.table.cell(i,j)
        if cell.is_spanned or cell.is_merge_origin:raise ValueError('merged cell')
        tf=cell.text_frame
    else:tf=shape.text_frame
    old=p['before']
    if not isinstance(old,str) or not old or not isinstance(p['after'],str):raise ValueError('specify text')
    if tf.text.count(old)!=1:raise ValueError('old text is ambiguous or absent')
    run=unique((r for para in tf.paragraphs for r in para.runs if old in r.text),'single formatted run')
    if run._r.xpath('.//a:hlinkClick|.//a:hlinkMouseOver'):raise ValueError('linked run')
    run.text=run.text.replace(old,p['after'],1)
