"""Fictional local guidance latency. No native detector/provider inference is measured."""
import base64
import io
import os
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter
from unittest.mock import patch
import json

os.environ['DEXTOX_DEMO']='1'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as backend
from fastapi.testclient import TestClient
from PIL import Image

P={'Authorization':'Bearer demo-patient'}
C={'Authorization':'Bearer demo-caregiver'}
with TestClient(backend.app) as client, patch.object(backend,'vision',None):
    definition=client.post('/api/activities',headers=C,json=dict(title='Synthetic book activity',source='Synthetic benchmark',
        approved=True,visible=True,steps=[dict(text='Find the book.',required_objects=['book'])])).json()
    session=client.post('/api/activity-sessions',headers=P,json={'activity_id':definition['id']}).json()
    buffer=io.BytesIO();Image.new('RGB',(64,64),(120,120,120)).save(buffer,format='PNG')
    frame=base64.b64encode(buffer.getvalue()).decode()
    for operation in ('repeat','observe'):
        timings=[]
        for index in range(55):
            path='/api/activity-sessions/'+session['id']+('/observe' if operation=='observe' else '/actions')
            body=dict(version=session['version'],frame=frame) if operation=='observe' else dict(version=session['version'],action='repeat')
            start=perf_counter();result=client.post(path,headers=P,json=body);elapsed=(perf_counter()-start)*1000
            assert result.status_code==200,result.text
            session=result.json();assert session['confirmed_steps']==0
            if index>=5:timings.append(elapsed)
        print(json.dumps(dict(operation=operation,requests=50,warmups=5,transport='in-process TestClient',
            detector='unavailable; deterministic manual fallback',mean_ms=round(mean(timings),3),
            p95_ms=round(sorted(timings)[47],3),max_ms=round(max(timings),3))))
