let editingChoice = null;
let editingContact = null;
let currentChoice = null;
let choicePreferenceRevision=null;
let choiceExpiryTimer=null;
let communicationRequestId=null,communicationSpeech=false;

function resetIntelligence() {
  communicationRequestId=null;communicationSpeech=false;
  editingChoice = editingContact = null;
  currentChoice = null;
  clearTimeout(choiceExpiryTimer);
  choicePreferenceRevision=null;
  byId("intelligence").hidden = true;
  for (const id of ["choice-editor", "contact-editor", "communication-form", "choice-request"]) byId(id).reset();
  for (const id of ["intelligence-records", "choice-results", "communication-messages"]) byId(id).replaceChildren();
  byId("communication-text").value = "";
  byId("voice-communication-mode").checked = false;
  byId("voice-choice-mode").checked = false;
  byId("choice-command-form").reset();
  byId("choice-preference-history").textContent="";
  for(const id of ["caregiver-preference-history","caregiver-choice-history","caregiver-choice-assistance","caregiver-choice-audit"]) byId(id).textContent="";
  byId("intelligence-status").textContent = "";
  byId('choice-sessions').replaceChildren();
}

async function intelligenceAction(button, work) {
  const started = epoch;
  button.disabled = true;
  byId("intelligence-status").textContent = "Working…";
  try {
    await work(started);
    if (started === epoch) byId("intelligence-status").textContent = "Updated.";
  } catch (error) {
    if(started===epoch && error.status===409 && currentChoice){
      currentChoice=null;clearTimeout(choiceExpiryTimer);
      byId('choice-results').replaceChildren(element('p','These choices changed. Request fresh choices; nothing new was confirmed.'));
    }
    if (started === epoch) byId("intelligence-status").textContent = error instanceof TypeError ? "Connection unavailable. The response could not be verified. Refresh or retry the same confirmation before starting again." : error.message;
  } finally { button.disabled = false; }
}

async function refreshIntelligence() {
  if (!assistanceRole) return;
  const started = epoch;
  const [catalog, inbox] = await Promise.all([api("intelligence/catalog"), api("communication/sessions")]);
  const [communicationTemplates,communicationSettings]=await Promise.all([api("communication/templates"),api("communication/preferences")]);
  const communicationContext=assistanceRole==='patient' ? await api('communication/context') : null;
  const preferences = await api("intelligence/choice-preferences");
  const saved=assistanceRole==='patient' ? await api('intelligence/choice-sessions') : null;
  const management=assistanceRole === "caregiver" ? await api("intelligence/choice-management") : null;
  if (started !== epoch) return;
  const patient = assistanceRole === "patient";
  if(communicationContext){
    const f=byId('communication-form').elements;
    const chosen=Array.from(f.memory_ids.selectedOptions).map(o=>o.value);f.memory_ids.replaceChildren();
    for(const m of communicationContext.memories){const option=element('option',m.subject);option.value=m.id;option.selected=chosen.includes(m.id);f.memory_ids.append(option);}
    const previous=f.context_message_id.value;f.context_message_id.replaceChildren();const none=element('option','None');none.value='';f.context_message_id.append(none);
    for(const m of communicationContext.conversations){const option=element('option',m.text);option.value=m.id;f.context_message_id.append(option);}f.context_message_id.value=previous || '';
  }
  byId("communication-template-editor").hidden=patient;
  const settings=byId("communication-settings").elements;
  settings.language.value=communicationSettings.language;settings.retention_days.value=communicationSettings.retention_days;
  byId("communication-form").elements.target_language.value=communicationSettings.language;
  byId("communication-templates").replaceChildren();
  for(const template of [...communicationTemplates.built_in.map(p=>({label:p.id,text:communicationSettings.language==='ta' ? p.ta : p.en})),...communicationTemplates.custom]){
    const button=element("button",template.label);button.type="button";byId("communication-templates").append(button);
    button.onclick=()=>{communicationRequestId=null;communicationSpeech=false;byId("communication-text").value=template.text;byId("communication-text").focus();};
  }
  byId('choice-sessions').replaceChildren();
  if(saved)for(const session of saved.sessions){
    const row=record(byId('choice-sessions'),session.title,'Saved '+session.status+' choices; nothing is selected automatically.');
    recordButton(row,'Resume saved choices',async()=>renderChoice(await api('intelligence/choices/'+session.id)));
  }
  if (preferences) byId("choice-personalization").checked=preferences.enabled;
  choicePreferenceRevision=preferences.revision;
  if (management) {
    byId("caregiver-choice-history").textContent=management.recommendations.map(r=>`${r.title}: ${r.status}; ${r.options.map(o=>o.label+": "+o.reason+'; confirmed feedback samples '+(o.preference_evidence?.confirmed_feedback_samples || 0)+'; evidence strength '+(o.preference_evidence?.strength || 0)+' (not a probability)').join("; ")}; restriction conflicts: ${r.restriction_conflicts || 0}`).join("\n") || "No recommendations yet.";
    byId("caregiver-choice-assistance").textContent=management.assistance.map(m=>`${m.recipient}: ${m.text} (${m.status}; ${m.delivery})`).join("\n") || "No choice help requests yet.";
    byId("caregiver-choice-audit").textContent=management.events.map(e=>`${new Date(e.time*1000).toLocaleString()}: ${e.actor} ${e.action} (${e.outcome})`).join("\n");
    showChoiceHistory(preferences,{selections:[]});
  }
  byId("intelligence").hidden = false;
  byId("intelligence-patient").hidden = !patient;
  byId("intelligence-caregiver").hidden = patient;
  byId("dictate-message").hidden = !SpeechInput;
  byId("dictate-choice").hidden = !SpeechInput;
  byId("intelligence-records").replaceChildren();
  const decisionSelect = byId("choice-request").elements.choice_id;
  const fillPreferenceOptions = () => {
    const select=byId("preference-option"); select.replaceChildren();
    const caregiverSelect=byId("caregiver-option"); caregiverSelect.replaceChildren();
    const choice=catalog.choice.find(c=>c.id===decisionSelect.value);
    for (const [index, candidate] of (choice?.options || []).entries()) {
      if (!candidate.allowed) continue;
      const option=element("option",candidate.label); option.value=String(index); select.append(option);
      const caregiverOption=element("option",candidate.label); caregiverOption.value=String(index); caregiverSelect.append(caregiverOption);
    }
  };
  decisionSelect.onchange=fillPreferenceOptions;
  for (const [kind, formId, field] of [["choice", "choice-request", "choice_id"], ["contact", "communication-form", "contact_id"]]) {
    const select = byId(formId).elements[field];
    const previous = select.value;
    select.replaceChildren();
    if(kind==="contact"){const blank=element("option","Choose a recipient — internal caregiver inbox");blank.value="";select.append(blank);}
    for (const item of catalog[kind]) {
      const option = element("option", item.title || item.name);
      option.value = item.id; select.append(option);
      if (item.id === previous) select.value = previous;
      if (!patient) {
        const row = record(byId("intelligence-records"), item.title || item.name,
          `${kind} • Source: ${item.source} • ${item.approved ? "Approved" : "Unapproved"} • ${item.active ? "Active" : "Inactive"}`);
        recordButton(row, "Edit / revoke", async () => {
          const f = byId(kind + "-editor").elements;
          for (const key of ["source", kind === "choice" ? "title" : "name"]) f[key].value = item[key];
          for (const key of ["approved", "visible", "active"]) f[key].checked = item[key];
          if (kind === "choice") {
            editingChoice = item.id;
            decisionSelect.value=item.id; fillPreferenceOptions();
            f.category.value = item.category || "general";
            f.options.value = item.options.map(o => [o.label, o.reason, o.contexts.join(","), o.priority, o.allowed ? "yes" : "no", o.available === false ? "no" : "yes", o.simple_label || "", o.image || "", o.image_alt || "",(o.time_periods || []).join(','),(o.required_objects || []).join(','),o.activity_id || ''].join(" | ")).join("\n");
          } else editingContact = item.id;
          f.source.focus();
        });
      }
    }
  }
  fillPreferenceOptions();
  byId("communication-messages").replaceChildren();
  if (!inbox.messages.length) byId("communication-messages").append(element("p", "No messages."));
  for (const item of inbox.messages) {
    const row = record(byId("communication-messages"), `To: ${item.recipient}`,
      `${item.text}\nStatus: ${item.status}. Delivery: ${item.delivery}. Intent: ${item.intent}. Drafting: ${item.generator}.`);
    if(item.bridge){
      row.append(element("p",`Original (${item.generation.detected_language}): ${item.generation.original_transcript}`),element("p",`Workflow: ${item.workflow_state}. Translation: ${item.generation.translation_status}.`));
      for(const warning of item.generation.uncertainty_indicators)row.append(element("p",warning));
      if(item.generation.alternative_interpretation)row.append(element("p",item.generation.alternative_interpretation));
      for(const source of item.context || [])row.append(element('p',`Context you selected (${source.kind}): ${source.subject || ''} ${source.description || source.text || ''}. Your message remains separately reviewed.`));
    }
    const read=element("button","Read message aloud");row.append(read);read.onclick=()=>{
      if(!window.speechSynthesis){byId("intelligence-status").textContent="Speech output unavailable. Read the text preview.";return;}
      window.speechSynthesis.cancel();const speech=new SpeechSynthesisUtterance(item.text);speech.lang=item.generation?.output_language==='ta' ? 'ta-IN' : 'en-IN';window.speechSynthesis.speak(speech);
    };
    for(const reply of item.replies || [])row.append(element("p",`Caregiver response: ${reply.text} (${reply.delivery})`));
    if(patient){
      const remove=element("button","Delete this message and replies");row.append(remove);remove.onclick=()=>{
        if(window.confirm("Delete this message and all its replies from the internal inbox?"))intelligenceAction(remove,async current=>{await api('communication/sessions/'+item.id,'DELETE');if(current===epoch)await refreshIntelligence();});
      };
    }else if(item.status==='sent'){
      const reply=element("textarea");reply.maxLength=1000;reply.setAttribute('aria-label','Caregiver reply to '+item.recipient);row.append(reply);
      const send=element('button','Review and send caregiver reply');row.append(send);
      let replyRequest=null;
      reply.oninput=()=>{replyRequest=null;};
      send.onclick=()=>{
        if(!reply.value.trim() || !window.confirm('Send this caregiver response in-app?\n'+reply.value))return;
        replyRequest ||= crypto.randomUUID();
        intelligenceAction(send,async current=>{await api('communication/sessions/'+item.id+'/replies','POST',{request_id:replyRequest,text:reply.value,confirm:true});if(current===epoch)await refreshIntelligence();});
      };
    }
    if (patient && item.status === "draft") {
      row.append(element("p", "Confirm before " + new Date(item.expires_at * 1000).toLocaleString() + ". In-app caregiver inbox only."));
      for (const [label, command] of [["Confirm recipient and send in-app", "confirm"], ["Cancel draft", "cancel"]]) {
        const button = element("button", label); row.append(button);
        if(command==='confirm' && item.bridge && item.workflow_state!=='READY_FOR_REVIEW')button.disabled=true;
        button.onclick = () => intelligenceAction(button, async current => {
          await api(`intelligence/messages/${item.id}/actions`, "POST", {version:item.version, action:command});
          if (current === epoch) await refreshIntelligence();
        });
      }
      if(item.bridge && item.workflow_state!=='EXPIRED'){
        const edit=element('textarea');edit.value=item.text;edit.maxLength=1000;edit.setAttribute('aria-label','Edit suggested message');row.append(edit);
        edit.oninput=()=>{for(const button of row.querySelectorAll('button'))if(button.textContent==='Confirm recipient and send in-app')button.disabled=true;};
        const consent=element('input');consent.type='checkbox';const label=element('label','These edited words say what I mean.');label.prepend(consent);row.append(label);
        const save=element('button','Save edit / clarify with selected recipient');row.append(save);
        save.onclick=()=>intelligenceAction(save,async current=>{
          await api('communication/sessions/'+item.id,'PUT',{version:item.version,text:edit.value,contact_id:byId('communication-form').elements.contact_id.value,meaning_confirmed:consent.checked});
          if(current===epoch)await refreshIntelligence();
        });
        const regenerate=element('button','Regenerate as a new unsent draft');row.append(regenerate);regenerate.onclick=()=>{
          communicationRequestId=null;
          byId('communication-text').value=item.generation.original_transcript;byId('communication-form').elements.contact_id.value=item.contact_id || '';byId('communication-text').focus();
          byId('intelligence-status').textContent='Edit the original words or language above, then create a new draft. This draft remains unsent.';
        };
      }
    }
  }
}

byId("refresh-intelligence").onclick = event => intelligenceAction(event.currentTarget, refreshIntelligence);
for (const kind of ["choice", "contact"]) {
  byId("clear-" + kind).onclick = () => {
    byId(kind + "-editor").reset();
    if (kind === "choice") editingChoice = null; else editingContact = null;
  };
  byId(kind + "-editor").onsubmit = event => {
    event.preventDefault();
    const f = event.currentTarget.elements;
    const body = {source:f.source.value.trim(), approved:f.approved.checked, visible:f.visible.checked, active:f.active.checked};
    if (kind === "contact") body.name = f.name.value.trim();
    else {
      body.title = f.title.value.trim();
      body.category = f.category.value;
      body.options = f.options.value.split("\n").filter(x => x.trim()).map(line => {
        const [label, reason, contexts="", priority="0", allowed="yes", available="yes", simple_label, image, image_alt, periods='',objects='',activity_id] = line.split("|").map(s => s.trim());
        return {label, reason, contexts:contexts.split(",").map(x => x.trim()).filter(Boolean), priority:Number(priority), allowed:allowed.toLowerCase() === "yes",
          available:available.toLowerCase() === "yes", simple_label:simple_label || null, image:image || null, image_alt:image_alt || null,
          time_periods:periods.split(',').map(s=>s.trim()).filter(Boolean),required_objects:objects.split(',').map(s=>s.trim()).filter(Boolean),activity_id:activity_id || null};
      });
    }
    intelligenceAction(event.submitter, async current => {
      const id = kind === "choice" ? editingChoice : editingContact;
      await api("intelligence/" + kind + (id ? "/" + id : ""), id ? "PUT" : "POST", body);
      if (current !== epoch) return;
      byId("clear-" + kind).onclick(); await refreshIntelligence();
    });
  };
}

byId("choice-request").onsubmit = event => {
  event.preventDefault();
  stopGuidanceLive(); // Avoid generating new camera-context revisions while reviewing a decision.
  byId('choice-feedback').value=''; // Voluntary learning intent never carries into another decision.
  const f = event.currentTarget.elements;
  intelligenceAction(event.submitter, async current => {
    const result = await api("intelligence/recommend", "POST", {choice_id:f.choice_id.value, context:f.context.value,
      environment:f.environment.value, use_llm:f.use_llm.checked, review_required:true,utc_offset_minutes:-new Date().getTimezoneOffset()});
    if (current !== epoch) return;
    renderChoice(result);
  });
};

function renderChoice(result) {
  window.speechSynthesis?.cancel();
  currentChoice = result;
  clearTimeout(choiceExpiryTimer);
  const container = byId("choice-results"); container.replaceChildren();
  if (["pending","review"].includes(result.status)) {
    const started=epoch;
    choiceExpiryTimer=setTimeout(()=>{
      if (started===epoch && currentChoice?.id===result.id) {
        window.speechSynthesis?.cancel(); currentChoice=null;
        container.replaceChildren(element("p","These choices expired. Request fresh choices; no selection was confirmed."));
      }
    },Math.max(0,result.expires_at*1000-Date.now()));
  }
  if (result.status === "review") {
    container.append(element("h3","Review your choice"),element("p",result.pending_label),
      element("p","Nothing is confirmed yet. Confirm this choice, go back or cancel."));
    container.append(element("p",result.pending_feedback && result.learning_consent ?
      "Your optional preference feedback will be learned only if you confirm." : "No preference learning will occur for this review."));
    for (const [label,command] of [["Confirm my choice","confirm"],["Go back to choices","back"],["Cancel choices","cancel"]]) {
      const button=element("button",label); container.append(button);
      button.onclick=()=>choiceCommand(button,{action:command});
    }
    return;
  }
  if (result.status !== "pending") {
    byId('choice-sessions').replaceChildren();
    container.append(element("p", result.status === "rejected" ? "All suggestions rejected." : result.status === "cancelled" ? "Choices cancelled." : "Your selection was recorded. No action was performed for you."));
    return;
  }
  container.append(element("p", `${result.message} Source: ${result.source}. Expires: ${new Date(result.expires_at*1000).toLocaleTimeString()}`));
  if (result.llm_status === "deterministic_fallback") container.append(element("p", "Optional language assistance is unavailable. These approved choices are still available."));
  for (const [position, option] of result.options.entries()) {
    const row = record(container, option.position_label+': '+option.label, option.reason); row.classList.add("choice-card");
    if(option.preference_evidence?.confirmed_feedback_samples)row.append(element('p','Uses preference feedback you confirmed. You can still choose either option.'));
    if (option.image) {
      const image = document.createElement("img"); image.src=option.image; image.alt=option.image_alt; row.append(image);
    }
    const button = element("button", position === 0 ? "Select first option" : "Select second option"); row.append(button);
    button.onclick = () => intelligenceAction(button, async active => {
      const selected = await api(`intelligence/choices/${result.id}/select`, "POST", {version:result.version,
        option:option.index, feedback:byId("choice-feedback").value || null, review_only:true});
      if (active === epoch) renderChoice(selected);
    });
    const rejectOne=element("button",position===0 ? "Reject first option" : "Reject second option"); row.append(rejectOne);
    rejectOne.onclick=()=>choiceCommand(rejectOne,{action:position===0 ? "reject_first" : "reject_second"});
  }
  for (const [label, actionName] of [["Show another option","another"],["Repeat options","repeat"],
    ["Explain recommendation","explain"],["Simplify explanation","simpler"],["Reject both options","reject"],["Cancel choices","cancel"],["Ask caregiver","caregiver"]]) {
    const button = element("button", label); container.append(button);
    button.onclick = () => choiceCommand(button, {action:actionName});
    if(actionName==='another' && !result.has_alternatives)button.disabled=true;
  }
  if (result.simple_explanation) container.append(element("p","Choose an option you want. You can also say no. Nothing happens until you confirm."));
  if (result.offer_caregiver) container.append(element("p","You can ask your caregiver for help or cancel. No message will be sent automatically."));
  if ("speechSynthesis" in window) {
    const read = element("button", "Read choices aloud"); container.append(read);
    read.onclick = () => intelligenceAction(read, async active => {
      const fresh = await api(`intelligence/choices/${result.id}`);
      if (active !== epoch) return;
      renderChoice(fresh);
      const speech=new SpeechSynthesisUtterance(fresh.options.map(o=>o.label+". "+o.reason).join(". "));
      speech.lang=byId('memory-language').value || 'en-IN';window.speechSynthesis.speak(speech);
    });
    const stop = element("button", "Stop choice audio"); container.append(stop);
    stop.onclick=()=>window.speechSynthesis.cancel();
  }
}

async function choiceCommand(button, command) {
  return intelligenceAction(button, async active => {
    if (!currentChoice) throw Error("Request choices first.");
    if(command.utterance && choiceVoiceVersion && (choiceVoiceVersion.id!==currentChoice.id || choiceVoiceVersion.version!==currentChoice.version)){
      choiceVoiceVersion=null;byId('choice-command').value='';throw Error('Those dictated choices changed. Review and dictate again.');
    }
    const result = await api(`intelligence/choices/${currentChoice.id}/actions`, "POST", {
      version:currentChoice.version, contact_id:byId("communication-form").elements.contact_id.value || null, ...command});
    if (active !== epoch) return;
    renderChoice(result);
    if (command.action === "explain") byId("choice-results").append(element("p", result.options.map(o=>`${o.label}: ${o.explanation || o.reason}`).join(" ")));
    if(command.utterance){choiceVoiceVersion=null;byId('choice-command').value='';}
    if (result.caregiver_draft_id) {
      await refreshIntelligence();
      if (active === epoch) byId("choice-results").append(element("p", "A help-request draft is ready below. Review the recipient and confirm before sending."));
    }
  });
}
byId("choice-command-form").onsubmit = event => {
  event.preventDefault();
  choiceCommand(event.submitter, {utterance:byId("choice-command").value});
};
byId('choice-command').oninput=()=>{choiceVoiceVersion=null;};
byId("dictate-choice").onclick = () => {
  byId("voice-choice-mode").checked=true;
  byId('voice-guidance-mode').checked=false;
  byId("voice-communication-mode").checked=false;
  byId("listen").onclick();
};
for (const mode of ["voice-choice-mode","voice-communication-mode","voice-guidance-mode"]) {
  byId(mode).onchange=()=>{
    if (byId(mode).checked) for (const other of ["voice-choice-mode","voice-communication-mode","voice-guidance-mode"])
      if (other!==mode) byId(other).checked=false;
  };
}
for (const [id, actionName] of [["save-choice-consent","consent"],["reset-choice-preferences","reset"],["correct-choice-preference","set"]]) {
  byId(id).onclick = event => intelligenceAction(event.currentTarget, async active => {
    const data = {action:actionName,expected_revision:choicePreferenceRevision};
    if (actionName === "consent") data.enabled=byId("choice-personalization").checked;
    if (actionName === "set") Object.assign(data, {choice_id:byId("choice-request").elements.choice_id.value,
      option:Number(byId("preference-option").value), weight:Number(byId("preference-weight").value)});
    const pref = await api("intelligence/choice-preferences", "POST", data);
    if (active !== epoch) return;
    choicePreferenceRevision=pref.revision;
    showChoiceHistory(pref, {selections:[]});
    currentChoice=null; byId("choice-results").replaceChildren(element("p", "Preferences updated. Request fresh choices."));
  });
}
byId("show-choice-history").onclick = event => intelligenceAction(event.currentTarget, async active => {
  const [pref, history] = await Promise.all([api("intelligence/choice-preferences"),api("intelligence/choice-history")]);
  if (active!==epoch) return;
  byId("choice-personalization").checked=pref.enabled;
  showChoiceHistory(pref,history);
});

function showChoiceHistory(preferences, history) {
  const lines=preferences.history.map(e=>new Date(e.created*1000).toLocaleString()+": "+
    (e.action === "consent" ? "Personalization "+(e.enabled ? "enabled" : "disabled") :
      e.action === "reset" ? "Earlier learned preferences reset" : "Preference corrected to weight "+e.weight));
  lines.push(...history.selections.map(e=>new Date(e.updated*1000).toLocaleString()+": "+
    (e.status === "selected" ? "Selected an option" : e.status === "rejected" ? "Rejected suggestions" : "Cancelled choices")+
    (e.feedback ? "; voluntary feedback: "+e.feedback : "; no learning feedback")));
  byId(assistanceRole === "caregiver" ? "caregiver-preference-history" : "choice-preference-history").textContent=lines.join("\n") || "No choice history yet.";
}

for (const [id,command] of [["caregiver-disable-learning","consent"],["caregiver-reset-learning","reset"],["caregiver-correct-learning","set"]]) {
  byId(id).onclick=event=>intelligenceAction(event.currentTarget,async active=>{
    const data={action:command,expected_revision:choicePreferenceRevision};
    if (command==="consent") data.enabled=false;
    if (command==="set") Object.assign(data,{choice_id:byId("choice-request").elements.choice_id.value,
      option:Number(byId("caregiver-option").value),weight:Number(byId("caregiver-weight").value)});
    const pref=await api("intelligence/choice-preferences","POST",data);
    if(active!==epoch)return;
    choicePreferenceRevision=pref.revision; showChoiceHistory(pref,{selections:[]});
  });
}

byId("communication-form").onsubmit = event => {
  event.preventDefault();
  const f = event.currentTarget.elements;
  const body = {request_id:communicationRequestId ||= crypto.randomUUID(),contact_id:f.contact_id.value || null, text:f.text.value, use_llm:f.use_llm.checked,target_language:f.target_language.value,input_mode:communicationSpeech ? 'reviewed_speech' : 'typed',memory_ids:Array.from(f.memory_ids.selectedOptions).map(o=>o.value),context_message_id:f.context_message_id.value || null};
  intelligenceAction(event.submitter, async current => {
    await api("communication/sessions", "POST", body);
    if (current === epoch) await refreshIntelligence();
  });
};
byId('communication-form').oninput=()=>{communicationRequestId=null;};
byId('communication-form').onchange=()=>{communicationRequestId=null;};
byId('communication-settings').onsubmit=event=>{
  event.preventDefault();const f=event.currentTarget.elements;
  intelligenceAction(event.submitter,async current=>{await api('communication/preferences','PUT',{language:f.language.value,retention_days:Number(f.retention_days.value)});if(current===epoch)await refreshIntelligence();});
};
byId('communication-template-editor').onsubmit=event=>{
  event.preventDefault();const f=event.currentTarget.elements;
  intelligenceAction(event.submitter,async current=>{await api('communication/templates','POST',{label:f.label.value,text:f.text.value,approved:f.approved.checked});if(current===epoch)await refreshIntelligence();});
};
byId("dictate-message").onclick = () => {
  communicationSpeech=true;communicationRequestId=null;
  byId("voice-choice-mode").checked = false;
  byId("voice-communication-mode").checked = true;
  byId("listen").onclick();
};
byId("read-step").onclick = async () => {
  if (!guidanceSession || !assistanceRole) return;
  const current = epoch;
  try {
    const response = await api("activity-sessions");
    if (current !== epoch) return;
    const fresh = response.sessions.find(s => s.id === guidanceSession?.id);
    showGuidance(fresh || null);
    if (fresh?.instruction && "speechSynthesis" in window) {
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(fresh.instruction));
    }
  } catch (error) { if (current === epoch) status(error.message); }
};
byId("stop-step-audio").onclick = () => window.speechSynthesis?.cancel();
