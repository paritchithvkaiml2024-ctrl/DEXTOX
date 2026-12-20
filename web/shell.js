// Navigation is presentation only. Existing scoped module APIs remain authoritative.
(()=>{
  const get=id=>document.getElementById(id);
  const patient=[['Recognize a person','patient'],['Recall a memory','turn-form'],['Guide me through a task','assistance'],['Resume previous activity','session-list'],['Help me choose','choice-request'],['Explain a payment','payment-companion'],['Help me communicate','communication-form'],['Contact my caregiver','communication-form']];
  const caregiver=[['Personal memories','memory-form'],['Face registration','profiles'],['Daily workflows','activity-form'],['Choices and preferences','choice-editor'],['Payment assistance','payment-companion'],['Communication inbox','communication-messages'],['Activity history','caregiver-session-history'],['Privacy settings','communication-settings']];
  let last=null,recognition=null;
  function go(id){const target=get(id);if(!target || target.hidden){get('workspace-status').textContent='This feature is unavailable for the current session.';return;}last=id;target.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});target.setAttribute('tabindex','-1');target.focus({preventScroll:true});}
  function refresh(){const signed=!get('logout').hidden;get('workspace-home').hidden=!signed;if(!signed){recognition?.abort();recognition=null;return;}
    const isPatient=!get('patient').hidden;get('workspace-role').textContent=isPatient?'Patient workspace. Choose one activity.':'Assigned-patient caregiver workspace. Assignment changes require authorized provisioning; they cannot be self-assigned here.';
    const nav=get('workspace-navigation');nav.replaceChildren();
    for(const [label,id] of isPatient?patient:caregiver){const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=()=>{go(id);if(label==='Recognize a person' && get('camera').hidden)get('workspace-status').textContent='Camera recognition is unavailable. You can type a memory question instead. No identity will be guessed.';};nav.append(b);}
  }
  new MutationObserver(refresh).observe(get('logout'),{attributes:true,attributeFilter:['hidden']});refresh();
  get('workspace-size').onchange=e=>{document.documentElement.dataset.textSize=e.target.value;};
  get('workspace-contrast').onchange=e=>{document.documentElement.classList.toggle('high-contrast',e.target.checked);};
  get('workspace-language').onchange=e=>{get('memory-language').value=e.target.value;get('payment-language').value=e.target.value==='ta-IN'?'ta':'en';};
  function stop(){recognition?.abort();recognition=null;window.speechSynthesis?.cancel();get('workspace-status').textContent='Listening and audio stopped.';}
  get('workspace-stop').onclick=stop;
  get('workspace-listen').onclick=()=>{
    const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;if(!Speech){get('workspace-status').textContent='Speech unavailable. Use the module buttons.';return;}
    recognition?.abort();const current=new Speech();recognition=current;current.lang=get('workspace-language').value;current.continuous=false;
    current.onresult=e=>{if(recognition!==current || get('logout').hidden)return;const command=e.results?.[0]?.[0]?.transcript?.trim().toLowerCase() || '';const aliases={'memory':'turn-form','payment':'payment-companion','communicate':'communication-form','task':'assistance','choices':'choice-request','நினைவு':'turn-form','பணம்':'payment-companion','உதவி':'communication-form','home':'workspace-home'};
      if(['cancel','stop','ரத்து'].includes(command)){stop();return;}if(command==='go back'){go('workspace-home');return;}if(command==='repeat'){if(last)go(last);return;}
      const id=aliases[command];if(id && !get('patient').hidden)go(id);else get('workspace-status').textContent='Use a module button or say memory, payment, communicate, task, choices or home. No action was submitted.';};
    current.onerror=()=>{get('workspace-status').textContent='Microphone unavailable. Use the module buttons.';};
    try{current.start();get('workspace-status').textContent='Listening once for navigation only. Say a module name.';}catch{get('workspace-status').textContent='Could not start microphone. Use the buttons.';}
  };
  window.addEventListener('pagehide',()=>recognition?.abort());
})();
