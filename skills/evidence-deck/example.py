"""Synthetic interface example. Run in a new empty directory."""
from pathlib import Path
from pptx import Presentation
import deck
def main():
    if any(Path(n).exists() for n in ['sample.pptx','source.txt','plan.json','case.json','example']):
        raise FileExistsError('choose a fresh directory')
    Presentation().save('sample.pptx')
    Path('source.txt').write_text('Synthetic. Table 1. One run per build. A 12 min. B 9 min.','utf8')
    deck.save('case.json',dict(case_id='example',output_contract={'presentation':'pptx'}))
    slide=dict(layout=[0,5],set={'#2':'B took 3 min less'},
      add=[dict(name='comparison',pt=[45,130,620,136],rows=[['Build','Observed time (min)'],['A','12'],['B','9']]),
           dict(name='limit',pt=[45,300,620,95],text='Repeat both builds before changing the process.',size=23),
           dict(name='reference',pt=[45,460,620,40],text='Synthetic example   /   Table 1   /   n = 1 per build',size=14)],
      notes='Look at the two times in the table. Nine minutes is the shorter run, but one observation per build cannot establish a typical saving. Repeat both under matched conditions.',
      role='decision',time=18,claim='B took less time in this pair.',evidence=['source.txt Table 1'],
      basis='B minus A = 9 minus 12 = -3 min. One run per build.',why='Use a native table so the next run can be added.')
    deck.save('plan.json',dict(case='case.json',source='sample.pptx',version='demo-1',materials=['source.txt'],
        slides=[slide],fields={'presentation':'slides.pptx'},limits=['No replication.'],external_render=True))
    deck.build(Path('plan.json'),Path('example'))
if __name__=='__main__':main()
