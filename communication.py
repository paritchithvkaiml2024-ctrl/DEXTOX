"""Scoped, encrypted, confirm-before-delivery communication over the existing message inbox.

Language conversion is deliberately bounded to reviewed bilingual phrases. Unrecognized
input remains verbatim or requires patient clarification, never a fabricated translation.
"""
import hashlib
import json
import re
import time
import unicodedata
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from intelligence import Strict, Intelligence, MessageAction

# Curated bilingual equivalents; none assert an appointment, diagnosis or external action.
PHRASES = [
    dict(id='water', aliases=['water want','want water','water','தண்ணீர் வேண்டும்','தண்ணீர் want'], en='I would like some water.', ta='எனக்குத் தண்ணீர் வேண்டும்.'),
    dict(id='son', aliases=['son call','call son','மகனை அழைக்க வேண்டும்'], en='I would like to call my son.', ta='நான் என் மகனை அழைக்க விரும்புகிறேன்.'),
    dict(id='appointment', aliases=['tomorrow doctor','நாளை மருத்துவர்'], en="Do I have a doctor's appointment tomorrow?", ta='நாளை எனக்கு மருத்துவர் சந்திப்பு உள்ளதா?'),
    dict(id='help', aliases=['help please','உதவி வேண்டும்'], en='I would like some help.', ta='எனக்கு உதவி வேண்டும்.'),
    dict(id='repeat', aliases=['repeat please','மீண்டும் சொல்லுங்கள்'], en='Please say that again.', ta='தயவுசெய்து மீண்டும் சொல்லுங்கள்.'),
    dict(id='rest', aliases=['want rest','ஓய்வு வேண்டும்'], en='I would like to rest.', ta='நான் ஓய்வெடுக்க விரும்புகிறேன்.'),
]


def key(text):
    return ' '.join(re.sub(r'[^\w\s\u0b80-\u0bff]', ' ', unicodedata.normalize('NFKC',text).casefold()).split())


def language(text):
    tamil=bool(re.search(r'[\u0b80-\u0bff]',text));english=bool(re.search(r'[a-zA-Z]',text))
    return 'mixed' if tamil and english else 'ta' if tamil else 'en' if english else 'unknown'


def generate(text, target='original'):
    text=text.strip();detected=language(text)
    out=dict(original_transcript=text,detected_language=detected,suggested_message=text,
             alternative_interpretation=None,uncertainty_indicators=[],clarification_required=False,
             translation_status='not_requested',output_language=detected,generator='local_verbatim')
    found=next((p for p in PHRASES if key(text) in {key(a) for a in p['aliases']+[p['en'],p['ta']]}),None)
    if found:
        dest=target if target!='original' else 'ta' if detected=='ta' else 'en'
        out.update(suggested_message=found[dest],output_language=dest,generator='curated_bilingual_template',
                   translation_status='curated_equivalent' if target!='original' else 'not_requested')
    elif key(text) in {'call','call them','அழைக்க','அவரை அழை','tomorrow','நாளை'} or re.search(r'\b(?:him|her|them|he|she)\b',key(text)):
        out.update(clarification_required=True,alternative_interpretation='Do you want to make a call, or ask someone to call you?',
                   uncertainty_indicators=['The intended action or person is unclear. Please edit the message.'])
    elif target!='original' and detected!=target:
        out.update(translation_status='unavailable',clarification_required=True,
                   uncertainty_indicators=['No verified translation is available for these words. Edit the message in the desired language.'])
    return out


class SessionInput(Strict):
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    text: str = Field(min_length=1,max_length=1000,pattern=r'\S')
    contact_id: str | None = Field(default=None,max_length=36)
    target_language: Literal['original','en','ta']='original'
    input_mode: Literal['typed','reviewed_speech']='typed'
    use_llm: bool=False
    memory_ids: list[str]=Field(default_factory=list,max_length=5)
    context_message_id: str | None=Field(default=None,max_length=36)


class Revision(Strict):
    version: int=Field(ge=1)
    text: str=Field(min_length=1,max_length=1000,pattern=r'\S')
    contact_id: str=Field(min_length=1,max_length=36)
    meaning_confirmed: bool=False


class Preferences(Strict):
    language: Literal['original','en','ta']='original'
    retention_days: int=Field(default=30,ge=1,le=90)


class Template(Strict):
    label: str=Field(min_length=1,max_length=80,pattern=r'\S')
    text: str=Field(min_length=1,max_length=1000,pattern=r'\S')
    approved: bool=False


class Reply(Strict):
    request_id: uuid.UUID=Field(default_factory=uuid.uuid4)
    text: str=Field(min_length=1,max_length=1000,pattern=r'\S')
    confirm: bool=False


class GeneratedMessage(Strict):
    original_transcript: str=Field(min_length=1,max_length=1000)
    detected_language: Literal['en','ta','mixed','unknown']
    suggested_message: str=Field(min_length=1,max_length=1000)
    alternative_interpretation: str | None=Field(default=None,max_length=1000)
    uncertainty_indicators: list[str]=Field(default_factory=list,max_length=10)
    clarification_required: bool
    translation_status: Literal['not_requested','curated_equivalent','unavailable']
    output_language: Literal['en','ta','mixed','unknown']
    generator: str=Field(max_length=80)


class Communication:
    def __init__(self,store):self.store=store;self.io=Intelligence(store)

    def preferences(self,patient):
        rows=self.store.list(patient,'communication_preferences',1)
        return {k:rows[0][k] for k in ('language','retention_days')} if rows else dict(language='original',retention_days=30)

    def read(self,db,patient,identity,role='patient'):
        item=self.io.get(db,patient,'message',identity)
        if item.get('retain_until',float('inf'))<=time.time() or role=='caregiver' and item['status']!='sent':
            raise HTTPException(404,'Message unavailable.')
        return item

    @staticmethod
    def view(item):
        result={k:v for k,v in item.items() if k!='request_digest'}
        if item['status']=='draft' and item.get('expires_at',float('inf'))<=time.time():result['workflow_state']='EXPIRED'
        return result

    def create(self,patient,body,generated):
        digest=hashlib.sha256(body.model_dump_json().encode()).hexdigest()
        with self.store.connect(patient) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='message' AND id=?",(patient,str(body.request_id))).fetchone()
            if row:
                item=self.io.decode(row[0])
                if item.get('request_digest')!=digest:raise HTTPException(409,'Request ID already used with different words.')
                if item.get('retain_until',float('inf'))<=time.time():raise HTTPException(410,'Message retention expired.')
                return self.view(item)
            contact=self.io.get(db,patient,'contact',body.contact_id,True) if body.contact_id else None
            context=[]
            for identity in dict.fromkeys(body.memory_ids):
                memory=self.io.get(db,patient,'memory',identity,True)
                context.append(dict(kind='patient_selected_approved_memory',id=identity,subject=memory['subject'],description=memory['description'],version=memory['version']))
            if body.context_message_id:
                previous=self.read(db,patient,body.context_message_id)
                if previous['status']!='sent' or previous.get('sent_at',0)<time.time()-86400:
                    raise HTTPException(409,'Select a confirmed conversation from the last 24 hours.')
                context.append(dict(kind='patient_selected_confirmed_message',id=previous['id'],text=previous['text'],version=previous['version']))
            if not contact:
                generated=dict(generated,clarification_required=True,
                    uncertainty_indicators=generated['uncertainty_indicators']+['Select a recipient. No recipient was inferred.'])
            state='NEEDS_CLARIFICATION' if generated['clarification_required'] else 'READY_FOR_REVIEW'
            transitions=['DRAFT','TRANSCRIBED'] if body.input_mode=='reviewed_speech' else ['DRAFT']
            transitions+=['GENERATED',state]
            item=self.io.new(bridge=True,request_digest=digest,contact_id=body.contact_id,
                contact_version=contact['version'] if contact else None,recipient=contact['name'] if contact else 'Not selected',
                text=generated['suggested_message'],intent='message',generator=generated['generator'],status='draft',
                delivery='not_sent',expires_at=time.time()+300,retain_until=time.time()+self.preferences(patient)['retention_days']*86400,
                workflow_state=state,transitions=transitions,generation=generated,revisions=[],replies=[],context=context)
            item['id']=str(body.request_id)
            return self.view(self.io.put(db,patient,'message',item,'communication_draft'))

    def edit(self,patient,identity,body):
        with self.store.connect(patient) as db:
            db.execute('BEGIN IMMEDIATE');item=self.read(db,patient,identity)
            if not item.get('bridge') or item['status']!='draft' or item['version']!=body.version or item['expires_at']<=time.time():
                raise HTTPException(409,'Draft changed, expired or already sent. Create a new draft.')
            if not body.meaning_confirmed:raise HTTPException(422,'Confirm that the edited message says what you mean.')
            contact=self.io.get(db,patient,'contact',body.contact_id,True)
            # Editing never restores an expired confirmation window or silently sends.
            item['revisions'].append(dict(text=item['text'],version=item['version'],time=time.time()))
            item.update(text=body.text.strip(),contact_id=contact['id'],contact_version=contact['version'],recipient=contact['name'],
                        version=item['version']+1,updated=time.time(),workflow_state='READY_FOR_REVIEW')
            item['generation'].update(suggested_message=body.text.strip(),clarification_required=False,
                uncertainty_indicators=['Patient-edited wording; translation is not independently verified.'],generator='patient_edit',output_language=language(body.text))
            item['transitions'].append('READY_FOR_REVIEW')
            return self.view(self.io.put(db,patient,'message',item,'communication_edit'))


def router(backend):
    routes=APIRouter(prefix='/api/communication')

    @routes.get('/capabilities')
    def capabilities(account=Depends(backend.authorize())):
        return dict(speech_transcription='browser_device_dependent',raw_audio_retained=False,
                    translations='curated_bilingual_phrases_only',external_delivery=False,emergency_service=False)

    @routes.get('/preferences')
    def preferences(account=Depends(backend.authorize())):return Communication(backend.store).preferences(account[0])

    @routes.put('/preferences')
    def set_preferences(body:Preferences,account=Depends(backend.authorize())):
        engine=Communication(backend.store)
        with backend.store.connect(account[0]) as db:
            db.execute('BEGIN IMMEDIATE');item=engine.io.new(**body.model_dump());item['id']='preferences'
            return engine.io.put(db,account[0],'communication_preferences',item,'communication_preferences',actor=account[1])

    @routes.get('/templates')
    def templates(account=Depends(backend.authorize())):
        return dict(built_in=PHRASES,custom=[r for r in backend.store.list(account[0],'communication_template') if account[1]=='caregiver' or r['approved']])

    @routes.get('/context')
    def context(account=Depends(backend.authorize('patient'))):
        from intelligence import eligible
        return dict(memories=[{k:m[k] for k in ('id','subject','description')} for m in backend.store.list(account[0],'memory') if eligible(m)],
                    conversations=[dict(id=m['id'],text=m['text']) for m in backend.store.list(account[0],'message',100)
                        if m['status']=='sent' and m.get('sent_at',0)>=time.time()-86400 and m.get('retain_until',float('inf'))>time.time()])

    @routes.post('/templates')
    def add_template(body:Template,account=Depends(backend.authorize('caregiver'))):
        return backend.store.save(account[0],'communication_template',body.model_dump())

    @routes.post('/sessions')
    async def create(body:SessionInput,account=Depends(backend.authorize('patient'))):
        result=generate(body.text,body.target_language)
        if body.use_llm:
            # The existing provider contract may only echo the already validated suggestion.
            # It receives no memories, contacts, raw audio or message history.
            try:
                spans,intent=await backend.structured_message(result['suggested_message'])
                if spans!=[result['suggested_message']] or intent not in {'request','message','update'}:raise ValueError
                result['generator']='validated_extractive_llm'
            except (HTTPException,ValueError,TypeError):result['generator']='deterministic_fallback'
        return Communication(backend.store).create(account[0],body,GeneratedMessage.model_validate(result).model_dump())

    @routes.get('/sessions')
    def history(account=Depends(backend.authorize())):
        engine=Communication(backend.store)
        return dict(messages=[engine.view(i) for i in backend.store.list(account[0],'message',100)
                    if (account[1]=='patient' or i['status']=='sent') and i.get('retain_until',float('inf'))>time.time()])

    @routes.get('/sessions/{identity}')
    def get(identity:str,account=Depends(backend.authorize())):
        engine=Communication(backend.store)
        with backend.store.connect(account[0]) as db:return engine.view(engine.read(db,account[0],identity,account[1]))

    @routes.put('/sessions/{identity}')
    def edit(identity:str,body:Revision,account=Depends(backend.authorize('patient'))):return Communication(backend.store).edit(account[0],identity,body)

    @routes.post('/sessions/{identity}/actions')
    def action(identity:str,body:MessageAction,account=Depends(backend.authorize('patient'))):
        return Communication.view(Intelligence(backend.store).message_action(account[0],identity,body))

    @routes.delete('/sessions/{identity}',status_code=204)
    def delete(identity:str,account=Depends(backend.authorize('patient'))):
        engine=Communication(backend.store)
        with backend.store.connect(account[0]) as db:
            db.execute('BEGIN IMMEDIATE');engine.read(db,account[0],identity)
            db.execute("DELETE FROM records WHERE patient=? AND kind='message' AND id=?",(account[0],identity))
            backend.store._event(db,account[0],'patient','communication_delete',identity,'success')

    @routes.post('/sessions/{identity}/replies')
    def reply(identity:str,body:Reply,account=Depends(backend.authorize('caregiver'))):
        if not body.confirm:raise HTTPException(422,'Explicitly confirm the caregiver reply before sending.')
        engine=Communication(backend.store)
        with backend.store.connect(account[0]) as db:
            db.execute('BEGIN IMMEDIATE');item=engine.read(db,account[0],identity,'caregiver')
            replies=item.setdefault('replies',[])
            existing=next((r for r in replies if r['id']==str(body.request_id)),None)
            if existing:
                if existing['text']!=body.text.strip():raise HTTPException(409,'Reply request ID already used.')
                return existing
            if len(replies)>=100:raise HTTPException(409,'Reply limit reached for this conversation.')
            result=dict(id=str(body.request_id),text=body.text.strip(),actor='caregiver',time=time.time(),delivery='in_app_patient_inbox')
            replies.append(result);item.update(version=item['version']+1,updated=time.time())
            engine.io.put(db,account[0],'message',item,'communication_reply',actor='caregiver')
            return result

    return routes
