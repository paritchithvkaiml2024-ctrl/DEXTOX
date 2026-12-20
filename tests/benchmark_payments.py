"""Run from repository root. Small English synthetic-screen evaluation, not production accuracy."""
import os
os.environ.update(DEXTOX_DEMO='1',DEXTOX_OCR='rapidocr')
import sys
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
import json,time,statistics
from unittest.mock import patch
from fastapi.testclient import TestClient
import app as backend
import payments
from payment_fixtures import screen,SCENARIOS

def evaluate():
    rows=[];tp=fp=fn=0;field_hits=field_total=class_hits=class_total=0
    for scenario in SCENARIOS:
        kwargs={k:scenario[k] for k in ('merchant','amount','kind','status','extra','blur') if k in scenario}
        image=screen(**kwargs);ocr_times=[]
        native=payments.ocr
        def timed(value):
            start=time.perf_counter();result=native(value);ocr_times.append((time.perf_counter()-start)*1000);return result
        with TestClient(backend.app) as client:
            headers={'Authorization':'Bearer demo-patient'}
            client.put('/api/payments/policy',headers={'Authorization':'Bearer demo-caregiver'},json={'thresholds':{'INR':'1000'},'recipients':['Fictional Grocery']})
            start=time.perf_counter()
            with patch('payments.ocr',side_effect=timed):
                r=client.post('/api/payments/reviews',headers=headers,json={'image':image})
            elapsed=(time.perf_counter()-start)*1000
            r.raise_for_status();item=r.json();actual={f['code'] for f in item['risk_flags']};expected=scenario['warnings']
            tp+=len(actual&expected);fp+=len(actual-expected);fn+=len(expected-actual)
            if scenario['type'] is not None:
                class_total+=1;class_hits+=item['understanding']['transaction_type']==scenario['type']
            if scenario['name'] not in {'blurred','sensitive','missing_amount'}:
                for key,value in {'merchant':scenario.get('merchant','Fictional Grocery'),'amount':scenario['amount'],'currency':'INR'}.items():
                    field_total+=1;field_hits+=item['fields'][key]==value
            rows.append(dict(name=scenario['name'],fields=item['fields'],type=item['understanding']['transaction_type'],flags=sorted(actual),expected_flags=sorted(expected),source=item['extraction_source'],ocr_ms=round(ocr_times[0],2),end_to_end_ms=round(elapsed,2)))
    return dict(dataset='12 fabricated English labeled raster screens; one fresh temporary patient store per scenario; no LLM',
                methodology='Exact merchant/amount/currency matches on 9 readable non-sensitive complete screens. Type exact match on 11 screens excluding blur. Warning precision/recall are micro-averaged flag sets, including abstention warnings. First OCR sample includes model initialization.',
                field_exact=dict(correct=field_hits,total=field_total),classification=dict(correct=class_hits,total=class_total),warnings=dict(tp=tp,fp=fp,fn=fn,precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None),
                latency_ms=dict(ocr_median=statistics.median(r['ocr_ms'] for r in rows),end_to_end_median=statistics.median(r['end_to_end_ms'] for r in rows)),scenarios=rows)
if __name__=='__main__':
    result=evaluate()
    if len(sys.argv)>1:
        from pathlib import Path
        Path(sys.argv[1]).write_text(json.dumps(result,indent=2),encoding='utf-8')
    else:print(json.dumps(result,indent=2))
