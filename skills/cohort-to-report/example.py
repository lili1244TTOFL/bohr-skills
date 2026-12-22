"""Synthetic smoke example only. Run in a fresh directory with the package in skill/."""
from pathlib import Path
import sys,json
sys.path.insert(0,'skill')
from lab import Study,fmt
if __name__=='__main__':
    folder=Path('input')
    if not folder.exists():
        folder.mkdir()
        (folder/'case.json').write_text(json.dumps(dict(case_id='example',output_contract={
            'figure_png':'figure.png','report_md':'report.md','clean.csv':'clean observations'})),'utf8')
        (folder/'task.md').write_text('Compare observed lengths (mm) descriptively. Remove exact reimports, keep first.','utf8')
        (folder/'toy.csv').write_text('sample,group,length\n01,A,4\n02,A,5\n02,A,5\n03,A,6\n04,B,6\n05,B,7\n06,B,8\n','utf8')
    s=Study(folder,'output','toy.csv',numeric=['length'],dedup='all',units={'length':'mm'})
    a=s.measure('sizes','groups','group','length','describe','Describe observed lengths only.')
    v=a['groups']
    delta=v['B']['mean']-v['A']['mean']
    s.figure('sizes','Group','Length (mm)','Observed lengths')
    s.finish('Length comparison',f"Mean B minus A is {fmt(delta)} mm after removing repeated imports.",
             ['Small descriptive sample. No population inference.'],'ok',driver=__file__)
