"""Small labeled transcript evaluation. Does not simulate or score speech recognition."""
import os,sys
os.environ['DEXTOX_DEMO']='1'
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
import json,time,statistics
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
import app as backend
from communication import generate

SAMPLES=[
 ('Water... want','original','I would like some water.'),
 ('Son... call','original','I would like to call my son.'),
 ('Tomorrow doctor?','original',"Do I have a doctor's appointment tomorrow?"),
 ('தண்ணீர் வேண்டும்','en','I would like some water.'),
 ('water want','ta','எனக்குத் தண்ணீர் வேண்டும்.'),
 ('உதவி வேண்டும்','en','I would like some help.'),
 ('repeat please','ta','தயவுசெய்து மீண்டும் சொல்லுங்கள்.'),
 ('தண்ணீர் want','en','I would like some water.'),
 ('Please bring the fictional blue book.','original','Please bring the fictional blue book.'),
 ('call them','original','call them'),
 ('Unknown fictional purple chair','ta','Unknown fictional purple chair'),
 ('ஓய்வு வேண்டும்','en','I would like to rest.'),
]

def evaluate():
    rows=[];native=[];e2e=[]
    with TestClient(backend.app) as client:
        contact=backend.store.save('demo','contact',dict(name='Fictional caregiver',source='Synthetic evaluation',approved=True,visible=True,active=True,channel='caregiver_inbox'))
        headers={'Authorization':'Bearer demo-patient'}
        for text,target,expected in SAMPLES:
            start=time.perf_counter();generated=generate(text,target);native.append((time.perf_counter()-start)*1000)
            start=time.perf_counter();r=client.post('/api/communication/sessions',headers=headers,json=dict(text=text,target_language=target,contact_id=contact['id']));e2e.append((time.perf_counter()-start)*1000)
            r.raise_for_status();item=r.json();rows.append(dict(transcript=text,target=target,expected=expected,actual=item['text'],exact=item['text']==expected,clarification_required=item['generation']['clarification_required']))
        draft=client.post('/api/communication/sessions',headers=headers,json=dict(text='Water want',contact_id=contact['id'])).json()
        def confirm(_):return client.post('/api/communication/sessions/'+draft['id']+'/actions',headers=headers,json=dict(action='confirm',version=draft['version'])).status_code
        with ThreadPoolExecutor(max_workers=8) as pool:statuses=list(pool.map(confirm,range(8)))
        deliveries=len([e for e in backend.store.events_structured('demo') if e['action']=='message_confirm'])
    translated=[r for r in rows if r['target']!='original' and not r['clarification_required']]
    return dict(dataset='12 manually labeled fictional transcripts, including curated phrases and explicit unknowns; same-template evaluation, not independent human quality assessment',
                exact_expected_message=dict(correct=sum(r['exact'] for r in rows),total=len(rows)),
                supported_translation_exact=dict(correct=sum(r['exact'] for r in translated),total=len(translated)),
                latency_ms=dict(generation_median=statistics.median(native),api_end_to_end_median=statistics.median(e2e)),
                duplicate_delivery=dict(concurrent_confirmations=8,statuses=statuses,inbox_delivery_events=deliveries),
                speech_word_error_rate=None,speech_limitation='No recorded speech dataset or live microphone samples; browser/device STT WER is not measured.',
                samples=rows)
if __name__=='__main__':
    result=evaluate()
    if len(sys.argv)>1:
        from pathlib import Path
        Path(sys.argv[1]).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    else:print(json.dumps(result,indent=2))
