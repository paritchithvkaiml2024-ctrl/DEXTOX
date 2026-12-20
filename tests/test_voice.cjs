// Deterministic browser-adapter behavior; real microphone permissions need a device check.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(require('node:path').join(__dirname, '../web/app.js'), 'utf8');
function fixture(supported) {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {hidden: true, textContent: '', value: '',
      classList: {add(){}, remove(){}}, reset(){}, replaceChildren(){}, focus(){}});
    return nodes.get(id);
  };
  let instance, cancelled = 0, requests = 0;
  class Speech {
    constructor() { instance = this; }
    start() {}
    abort() { this.aborted = true; }
  }
  const synthesis = {cancel(){cancelled++;}, speak(){}};
  const context = {document: {getElementById: node}, navigator: {},
    window: {speechSynthesis: synthesis, addEventListener(){}}, speechSynthesis: synthesis,
    SpeechSynthesisUtterance: function(text){this.text=text;},
    fetch: async () => {requests++; return {status:204};}, console};
  if (supported) context.window.SpeechRecognition = Speech;
  vm.runInNewContext(source, context);
  return {node, context, get instance(){return instance;}, get cancelled(){return cancelled;}, get requests(){return requests;}};
}
(async () => {
  const unsupported = fixture(false);
  assert.match(unsupported.node('voice-status').textContent, /not supported/);
  const supported = fixture(true);
  supported.node('listen').onclick();
  supported.instance.onerror({error:'not-allowed'});
  assert.match(supported.node('status').textContent,/Voice input is unavailable/);
  assert.equal(supported.requests,0,'Microphone denial must not create or deliver a message.');
  supported.instance.onresult({results:[]});
  assert.match(supported.node('status').textContent,/could not hear clear words/);
  supported.node('listen').onclick();
  assert.equal(supported.node('stop-listening').hidden, false);
  const instance = supported.instance;
  supported.node('stop-listening').onclick();
  assert.equal(instance.aborted, true);
  instance.onresult({results: [[{transcript: 'late private result'}]]});
  assert.equal(supported.node('message').value, '');
  supported.node('voice-guidance-mode').checked = true;
  supported.node('listen').onclick();
  supported.instance.onresult({results: [[{transcript: 'confirm step'}]]});
  assert.equal(supported.node('guidance-command').value, 'confirm step');
  assert.equal(supported.node('message').value, '');
  assert.equal(supported.requests, 0, 'Recognition must not execute an action without review.');
  vm.runInNewContext("guidanceSession={id:'fictional',version:1}",supported.context);
  supported.node('guidance-command').value='';
  supported.node('listen').onclick();
  vm.runInNewContext('guidanceSession.version=2',supported.context);
  supported.instance.onresult({results:[[{transcript:'confirm step'}]]});
  assert.equal(supported.node('guidance-command').value,'','Changed workflow must reject late dictation.');
  assert.match(supported.node('status').textContent,/activity changed/);
  vm.runInNewContext('guidanceSession=null',supported.context);
  supported.node('voice-communication-mode').checked = true;
  supported.node('listen').onclick();
  supported.instance.onresult({results: [[{transcript: 'Please bring my book.'}]]});
  assert.equal(supported.node('communication-text').value, 'Please bring my book.');
  assert.equal(supported.requests, 0, 'Message dictation must not draft or send without review.');
  supported.node('voice-choice-mode').checked = true;
  supported.node('listen').onclick();
  supported.instance.onresult({results: [[{transcript: 'select first option'}]]});
  assert.equal(supported.node('choice-command').value, 'select first option');
  assert.equal(supported.requests, 0, 'Choice dictation must require review and explicit sending.');
  vm.runInNewContext("currentChoice={id:'fictional-choice',version:1}",supported.context);
  supported.node('choice-command').value='';supported.node('listen').onclick();
  vm.runInNewContext('currentChoice.version=2',supported.context);
  supported.instance.onresult({results:[[{transcript:'confirm choice'}]]});
  assert.equal(supported.node('choice-command').value,'');
  assert.match(supported.node('status').textContent,/Choices changed/);
  vm.runInNewContext('currentChoice=null',supported.context);
  supported.context.paymentVoiceTarget = 'payment-command';
  supported.node('listen').onclick();
  supported.instance.onresult({results: [[{transcript: 'acknowledge transaction details'}]]});
  assert.equal(supported.node('payment-command').value, 'acknowledge transaction details');
  assert.equal(supported.requests, 0, 'Payment dictation must never acknowledge or execute a payment automatically.');
  supported.node('read').onclick();
  supported.node('stop-reading').onclick();
  assert.ok(supported.cancelled >= 2);
  await supported.node('logout').onclick();
  assert.equal(supported.node('stop-reading').hidden, true);
  console.log('Voice adapter checks passed: fallback, cancellation, late-result rejection, reviewed command routing, logout.');
})().catch(error => {console.error(error); process.exitCode=1;});
