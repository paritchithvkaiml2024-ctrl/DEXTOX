const byId = id => document.getElementById(id);
async function refreshRelationships() {
  const started = epoch;
  const data = await api('caregiver/relationships');
  if (started !== epoch) return;
  const list = byId('relationship-records'); list.replaceChildren();
  for (const item of data.relationships) {
    const row = record(list, item.subject+' '+item.predicate+' '+item.object,
      'Source: '+item.source+'; '+(item.approved ? 'Approved' : 'Unapproved'));
    recordButton(row, 'Edit relationship', async () => {
      editingRelationship = item.id;
      const f = byId('relationship-form').elements;
      for (const key of ['subject','predicate','object','source']) f[key].value=item[key];
      for (const key of ['approved','visible','active']) f[key].checked=item[key];
    });
    recordButton(row, 'Delete relationship', async () => {
      if (!confirm('Delete this relationship?')) return;
      await api('relationships/'+item.id,'DELETE');
      if(started === epoch) await refreshRelationships();
    });
  }
}
byId('clear-relationship').onclick = () => {editingRelationship=null;byId('relationship-form').reset();};
byId('relationship-form').onsubmit = event => {
  event.preventDefault();
  const f=event.currentTarget.elements;
  const body={};
  for(const key of ['subject','predicate','object','source'])body[key]=f[key].value.trim();
  for(const key of ['approved','visible','active'])body[key]=f[key].checked;
  action(event.submitter,async()=>{
    await api('relationships'+(editingRelationship ? '/'+editingRelationship : ''), editingRelationship ? 'PUT' : 'POST',body);
    byId('clear-relationship').onclick(); await refreshRelationships();
  });
};
let token = "";
let previousId = null;
let editingId = null;
let stream = null;
let visionEnabled = false;
let busy = false;
let epoch = 0;
let assistanceRole = null;
let assistanceTimer = null;
let assistanceBusy = false;
let editingReminder = null;
let editingActivity = null;
let guidanceSession = null;
let guidanceBusy = false;
let guidanceVoiceVersion = null;
let choiceVoiceVersion = null;
let guidanceLiveTimer = null;
function stopGuidanceLive(){
  if(guidanceLiveTimer)clearInterval(guidanceLiveTimer);
  guidanceLiveTimer=null;byId('guidance-live').checked=false;
}
let editingRelationship = null;

byId('memory-help').onclick = () => {
  byId('communication-text').value = 'Please help me with a memory or recognition result.';
  byId('communication-form').scrollIntoView({behavior:'smooth'});
  byId('communication-text').focus();
  status('Choose an approved recipient below, create a draft, then review and confirm. Nothing has been sent.');
};

// Tab-scoped storage keeps patient/caregiver windows independent. Never use localStorage.
function savedToken(value) {
  try {
    if (value === undefined) return sessionStorage.getItem('dextox.access') || '';
    if (value) sessionStorage.setItem('dextox.access', value);
    else sessionStorage.removeItem('dextox.access');
  } catch { return ''; } // Storage-disabled browsers still support an in-memory session.
}

async function api(path, method = "GET", data) {
  const requestToken = token;
  const headers = {Authorization: "Bearer " + requestToken};
  if (data !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {response = await fetch("/api/" + path, {method, headers, body: JSON.stringify(data)});}
  catch {throw Error("Connection unavailable. Refresh to check saved progress before repeating an action.");}
  if (response.status === 204) return;
  let body;
  try {body = await response.json();}
  catch {throw Error("The server response could not be verified. Refresh before repeating an action.");}
  if(response.status>=500)throw Error("This service is temporarily unavailable. Saved progress has not been confirmed; refresh before retrying.");
  if (response.status === 401 && token && token === requestToken) {
    clearSession();
    status('Your session expired or was revoked. Enter a valid access token to continue.');
  }
  if (!response.ok) {
    const error=new Error(typeof body.detail === "string" ? body.detail : "Check the information entered.");
    error.status=response.status;throw error;
  }
  return body;
}

function status(message = "") {
  byId("status").textContent = message;
}

async function action(button, callback) {
  button.disabled = true;
  status();
  const started = epoch;
  try { await callback(); }
  catch (error) { if (started === epoch) status(error.message); }
  finally { button.disabled = false; }
}

function stopCamera() {
  stopGuidanceLive();
  stream?.getTracks().forEach(track => track.stop());
  stream = null;
  byId("preview").srcObject = null;
  byId("preview").hidden = true;
  byId("scan").hidden = true;
  byId("camera").textContent = "Turn on camera";
}

function resetEditor() {
  editingId = null;
  byId("memory-form").reset();
  byId("editor-title").textContent = "New memory";
  byId("cancel-memory-edit").hidden = true;
}

async function login(access) {
    token = access;
    try {
      const session = await api("session");
      if (session.role === "caregiver") {
        await refresh();
        byId("enroll-form").hidden = !session.vision;
        byId("vision-off").hidden = session.vision;
        byId("groq-option").hidden = !session.groq;
        byId("retention").textContent = "Personal memories expire " + session.retention_days + " days after their last update. Operational preferences and audit history have separate retention.";
      }
      visionEnabled = session.vision && Boolean(navigator.mediaDevices?.getUserMedia);
      byId("camera").hidden = !visionEnabled;
      byId(session.role).hidden = false;
      byId("login").hidden = true;
      byId("logout").hidden = false;
      byId("token").value = "";
      assistanceRole = session.role;
      byId("assistance").hidden = false;
      byId("reminder-form").hidden = session.role !== "caregiver";
      byId("feedback-review").hidden = session.role !== "caregiver";
      await refreshAssistance();
      await refreshGuidance();
      for (const initialize of [typeof refreshIntelligence === 'function' && refreshIntelligence,
                                typeof refreshPayments === 'function' && refreshPayments]) {
        if (!initialize) continue;
        try { await initialize(); }
        catch (error) {
          if (!token) throw error;
          status('Signed in. A dashboard module is unavailable; use its Refresh button to retry.');
        }
      }
      savedToken(token);
      assistanceTimer = setInterval(() => { refreshAssistance(); refreshGuidance(); }, 30000);
      if (session.role === "patient") byId("message").focus();
    } catch (error) {
      clearSession();
      throw error;
    }
}
byId("login-form").onsubmit = event => {
  event.preventDefault();
  action(event.submitter, () => login(byId('token').value.trim()));
};
window.addEventListener('load', () => {
  const access = savedToken();
  if (access) action(byId('login-form').querySelector('button'), () => login(access));
});

const SpeechInput = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognizer = null;
if (SpeechInput) byId("listen").hidden = false;
else byId("voice-status").textContent = "Voice input is not supported here. Please type your question.";
if ("speechSynthesis" in window) byId("read").hidden = false;

function clearSession() {
  stopGuidanceLive();
  savedToken('');
  epoch += 1;
  if (typeof resetIntelligence === "function") resetIntelligence();
  if (typeof resetPayments === "function") resetPayments();
  byId("guidance-picture").hidden = true;
  byId("guidance-picture").removeAttribute?.("src");
  byId("guidance-instruction").classList.remove("large-text");
  if (assistanceTimer) clearInterval(assistanceTimer);
  assistanceTimer = null;
  assistanceRole = null;
  editingReminder = null;
  editingActivity = guidanceSession = null;
  guidanceVoiceVersion = null;
  choiceVoiceVersion = null;
  byId('guidance-objects').textContent='';
  byId('guidance-scan').hidden=true;
  byId('caregiver-session-history').replaceChildren();
  byId('caregiver-guidance-preference').reset();
  byId('caregiver-guidance-review').hidden=true;
  byId("activity-form").reset();
  byId("guidance-command-form").reset();
  byId("guidance-instruction").textContent = "";
  byId("guidance-status").textContent = "";
  for (const id of ["activity-list", "session-list", "guidance-actions"]) byId(id).replaceChildren();
  byId("assistance").hidden = true;
  byId("reminder-form").reset();
  for (const id of ["reminder-list", "suggestion-list", "feedback-list"]) byId(id).replaceChildren();
  token = "";
  previousId = null;
  stopCamera();
  recognizer?.abort();
  window.speechSynthesis?.cancel();
  byId("stop-listening").hidden = byId("stop-reading").hidden = true;
  byId("voice-status").textContent = "You can always type your question.";
  resetEditor();
  byId("enroll-form").reset();
  for (const id of ["memories", "profiles", "audit"]) byId(id).replaceChildren();
  byId('relationship-records').replaceChildren();
  byId('relationship-form').reset();
  editingRelationship = null;
  byId("patient").hidden = byId("caregiver").hidden = byId("logout").hidden = true;
  byId("login").hidden = false;
  byId("message").value = "";
  byId("reply").textContent = "Ask me about a person, place, or object.";
  byId("answer-source").textContent = "";
  byId("token").focus();
}
byId("logout").onclick = async () => {
  const logoutRequest = api('logout', 'POST');
  clearSession();
  try {
    await logoutRequest;
    status('Signed out. This access token has been revoked. Obtain fresh credentials before signing in again.');
  } catch {
    status('Signed out on this tab. Server revocation could not be verified. Retry revocation when connected or ask your administrator.');
  }
};

async function turn(button, frame) {
  if (busy) return;
  busy = true;
  const started = epoch;
  const message = byId("message").value.trim();
  byId("avatar").classList.add("busy");
  byId("reply").textContent = "Looking for approved information…";
  byId("answer-source").textContent = "";
  await action(button, async () => {
    const result = await api("turn", "POST", {message, frame, previous_id: previousId,
      category:byId('memory-category').value || null});
    if (started !== epoch) return;
    previousId = result.memory_id;
    byId("reply").textContent = result.reply;
    byId("answer-source").textContent = result.sources?.length
      ? "Source: " + result.sources.map(source => source.source).join("; ") : "";
    if (result.observations?.length) byId("answer-source").textContent +=
      " Observed object labels (not personal facts): " + result.observations.join(", ");
    if (byId("message").value.trim() === message) byId("message").value = "";
  });
  busy = false;
  byId("avatar").classList.remove("busy");
}

byId("turn-form").onsubmit = event => {
  event.preventDefault();
  turn(event.submitter, null);
};
byId("listen").onclick = () => {
  const started = epoch;
  const workflowAtStart=guidanceSession ? {id:guidanceSession.id,version:guidanceSession.version} : null;
  const choiceAtStart=typeof currentChoice!=='undefined' && currentChoice ? {id:currentChoice.id,version:currentChoice.version} : null;
  recognizer?.abort();
  recognizer = new SpeechInput();
  recognizer.lang = byId('memory-language').value || 'en-IN';
  const current = recognizer;
  byId("voice-status").textContent = "Listening. Select Stop listening to cancel.";
  byId("stop-listening").hidden = false;
  recognizer.onend = () => {
    if (started !== epoch || current !== recognizer) return;
    if(typeof paymentVoiceTarget!=="undefined")paymentVoiceTarget=null;
    byId("stop-listening").hidden = true;
    byId("voice-status").textContent = "Listening stopped. You can type or send your question.";
  };
  recognizer.onresult = event => {
    if (started === epoch && current === recognizer) {
      const commandMode = byId("voice-guidance-mode").checked;
      const communicationMode = byId("voice-communication-mode").checked;
      const choiceMode = byId("voice-choice-mode").checked;
      const paymentTarget=typeof paymentVoiceTarget!=="undefined" ? paymentVoiceTarget : null;
      if(choiceMode){
        if(choiceAtStart && (choiceAtStart.id!==currentChoice?.id || choiceAtStart.version!==currentChoice?.version)){
          status('Choices changed while listening. Review and speak again.');return;
        }
        choiceVoiceVersion=choiceAtStart;
      }
      if(commandMode){
        if(workflowAtStart && (workflowAtStart.id!==guidanceSession?.id || workflowAtStart.version!==guidanceSession?.version)){
          status('The activity changed while listening. Review the current instruction and speak again.');return;
        }
        guidanceVoiceVersion=workflowAtStart;
      }
      if (!event.results?.[0]?.[0]?.transcript?.trim()) {
        status('I could not hear clear words. Please try again or type your question.');
        return;
      }
      byId(paymentTarget || (choiceMode ? "choice-command" : communicationMode ? "communication-text" : commandMode ? "guidance-command" : "message")).value =
        event.results[0][0].transcript.slice(0, choiceMode ? 100 : communicationMode ? 1000 : commandMode ? 100 : 650);
      if(paymentTarget)paymentVoiceTarget=null;
    }
  };
  recognizer.onerror = event => {
    if (started === epoch && event.error !== "aborted") status("Voice input is unavailable. You can type your question.");
  };
  try { recognizer.start(); } catch { byId("stop-listening").hidden = true; status("Voice input is unavailable. Please type your question."); }
};
byId("stop-listening").onclick = () => {
  if(typeof paymentVoiceTarget!=="undefined")paymentVoiceTarget=null;
  const current = recognizer;
  recognizer = null;
  current?.abort();
  byId("stop-listening").hidden = true;
  byId("voice-status").textContent = "Listening cancelled. You can type your question.";
};
byId("read").onclick = () => {
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(byId("reply").textContent);
  utterance.lang = byId('memory-language').value || 'en-IN';
  utterance.onend = utterance.onerror = () => { byId("stop-reading").hidden = true; };
  byId("stop-reading").hidden = false;
  speechSynthesis.speak(utterance);
};
byId("stop-reading").onclick = () => {
  speechSynthesis.cancel();
  byId("stop-reading").hidden = true;
};
byId("camera").onclick = event => action(event.currentTarget, async () => {
  if (stream) { stopCamera(); return; }
  if (!visionEnabled) return;
  const started = epoch;
  const camera = await navigator.mediaDevices.getUserMedia({video: {width: {ideal: 640}}, audio: false});
  if (started !== epoch) { camera.getTracks().forEach(track => track.stop()); return; }
  stream = camera;
  byId("preview").srcObject = stream;
  byId("preview").hidden = false;
  byId("scan").hidden = false;
  byId("camera").textContent = "Turn off camera";
});
byId("scan").onclick = event => {
  const video = byId("preview");
  if (!video.videoWidth) { status("Wait for the camera preview."); return; }
  const frame = byId("frame");
  frame.width = Math.min(video.videoWidth, 640);
  frame.height = Math.round(frame.width * video.videoHeight / video.videoWidth);
  frame.getContext("2d").drawImage(video, 0, 0, frame.width, frame.height);
  const encoded = frame.toDataURL("image/jpeg", .8).split(",")[1];
  frame.width = 0;
  turn(event.currentTarget, encoded);
};
window.addEventListener("pagehide", () => {
  stopCamera();
  recognizer?.abort();
  window.speechSynthesis?.cancel();
});

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function record(container, title, description) {
  const row = element("div", "");
  row.className = "record";
  row.append(element("strong", title), element("p", description));
  container.append(row);
  return row;
}

function recordButton(row, name, callback) {
  const button = element("button", name);
  button.className = "secondary";
  button.onclick = () => action(button, callback);
  row.append(button, " ");
}

async function refresh() {
  const started = epoch;
  const result = await api("caregiver");
  if (started !== epoch) return;
  const memories = byId("memories");
  const profiles = byId("profiles");
  const audit = byId("audit");
  const select = byId("memory-form").elements.profile_id;
  const selectedProfile = select.value;
  const registration = byId('enroll-form').elements.profile_identity;
  const selectedRegistration = registration.value;
  registration.replaceChildren(new Option('Register a new person',''));
  memories.replaceChildren();
  profiles.replaceChildren();
  audit.replaceChildren();
  select.replaceChildren(new Option("None", ""));
  for (const memory of result.memories) {
    const flags = [memory.category, memory.active ? "Active" : "Inactive",
      memory.approved ? "Approved" : "Pending approval", memory.visible ? "Visible" : "Private"];
    const row = record(memories, memory.subject, memory.description);
    row.append(element("p", flags.join(" · ") + " · Source " + memory.source));
    recordButton(row, "Edit", () => editMemory(memory));
    recordButton(row, "Delete", async () => {
      if (!confirm("Delete this memory?")) return;
      await api("memories/" + memory.id, "DELETE");
      if (started !== epoch) return;
      if (editingId === memory.id) resetEditor();
      await refresh();
    });
  }
  if (!result.memories.length) memories.append(element("p", "No saved memories."));
  for (const profile of result.profiles) {
    registration.add(new Option('Re-register / correct: '+profile.name,profile.id));
    select.add(new Option(profile.name, profile.id));
    const row = record(profiles, profile.name, "Consent recorded");
    recordButton(row, "Remove profile", async () => {
      if (!confirm("Remove this face profile and disable linked patient memories?")) return;
      await api("profiles/" + profile.id, "DELETE");
      if (started !== epoch) return;
      resetEditor();
      await refresh();
    });
  }
  if ([...select.options].some(option => option.value === selectedProfile)) select.value = selectedProfile;
  if ([...registration.options].some(option => option.value === selectedRegistration)) registration.value = selectedRegistration;
  await refreshRelationships();
  if (!result.profiles.length) profiles.append(element("p", "No enrolled profiles."));
  for (const [time, role, event] of result.audit) {
    audit.append(element("li", new Date(time * 1000).toLocaleString() + " · " + role + " · " + event.replaceAll("_", " ")));
  }
}

function editMemory(memory) {
  editingId = memory.id;
  const fields = byId("memory-form").elements;
  for (const [key, value] of Object.entries(memory)) {
    const field = fields.namedItem(key);
    if (!field) continue;
    if (field.type === "checkbox") field.checked = value;
    else field.value = Array.isArray(value) ? value.join(", ") : (value ?? "");
  }
  byId("editor-title").textContent = "Edit memory";
  byId("cancel-memory-edit").hidden = false;
  fields.subject.focus();
}

byId("cancel-memory-edit").onclick = resetEditor;
byId("memory-form").onsubmit = event => {
  event.preventDefault();
  const started = epoch;
  const fields = event.currentTarget.elements;
  action(event.submitter, async () => {
    const data = {};
    for (const key of ["subject", "relationship", "source", "description", "category", "profile_id"]) {
      data[key] = fields[key].value.trim();
    }
    data.profile_id ||= null;
    data.aliases = fields.aliases.value.split(",").map(value => value.trim()).filter(Boolean);
    for (const key of ["approved", "visible", "active", "allow_groq"]) data[key] = fields[key].checked;
    await api(editingId ? "memories/" + editingId : "memories", editingId ? "PUT" : "POST", data);
    if (started !== epoch) return;
    resetEditor();
    await refresh();
  });
};

byId("enroll-form").onsubmit = event => {
  event.preventDefault();
  const started = epoch;
  const form = event.currentTarget;
  action(event.submitter, async () => {
    const file = form.elements.image.files[0];
    if (file.size > 1_500_000) throw new Error("Choose an image smaller than 1.5 MB.");
    const image = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(new Error("Unable to read the photograph."));
      reader.readAsDataURL(file);
    });
    if (started !== epoch) return;
    const identity = form.elements.profile_identity.value;
    await api('profiles'+(identity ? '/'+identity : ''), identity ? 'PUT' : 'POST', {name: form.elements.name.value.trim(), image, consent: form.elements.consent.checked});
    if (started !== epoch) return;
    form.reset();
    await refresh();
  });
};

function resetReminder() {
  editingReminder = null;
  byId("reminder-form").reset();
  byId("reminder-editor-title").textContent = "New reminder";
}

async function refreshAssistance() {
  if (!assistanceRole || assistanceBusy) return;
  assistanceBusy = true;
  const started = epoch;
  byId("assistance-status").textContent = "Loading reminders…";
  try {
    const [items, proposed, review] = await Promise.all([
      api("reminders"), api("suggestions"), assistanceRole === "caregiver" ? api("feedback") : null
    ]);
    if (started !== epoch) return;
    byId("reminder-list").replaceChildren();
    byId("suggestion-list").replaceChildren();
    byId("feedback-list").replaceChildren();
    const vote = async (item, kind, value) => {
      await api("feedback", "POST", {reminder_id: item.reminder_id || item.id, version: item.version, kind, value});
      status("Feedback saved. Approved memories have not been changed.");
      await refreshAssistance();
    };
    for (const item of items.reminders) {
      const row = record(byId("reminder-list"), item.title,
        new Date(item.due_at).toLocaleString() + " — " + (item.overdue ? "Overdue" : item.status) +
        (assistanceRole === "caregiver" ? (item.approved ? " — Approved" : " — Pending approval") : ""));
      if (item.status === "pending") {
        recordButton(row, "Mark completed", async () => {
          await api("reminders/" + item.id + "/complete", "POST"); await refreshAssistance();
        });
        if (assistanceRole === "caregiver") {
          recordButton(row, "Edit", async () => {
            editingReminder = item;
            const fields = byId("reminder-form").elements;
            fields.title.value = item.title;
            const due = new Date(item.due_at);
            fields.due_at.value = new Date(due - due.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
            fields.approved.checked = item.approved;
            fields.visible.checked = item.visible;
            byId("reminder-editor-title").textContent = "Edit reminder";
            fields.title.focus();
          });
          recordButton(row, "Cancel reminder", async () => {
            await api("reminders/" + item.id + "/cancel", "POST"); await refreshAssistance();
          });
        }
      }
      for (const [label, value] of [["Helpful", "helpful"], ["Not helpful", "not_helpful"], ["Incorrect", "incorrect"]]) {
        recordButton(row, label, () => vote(item, "reminder", value));
      }
      if (assistanceRole === "caregiver") recordButton(row, "Delete reminder", async () => {
        if (!confirm("Delete this reminder and its feedback?")) return;
        await api("reminders/" + item.id, "DELETE");
        if (editingReminder?.id === item.id) resetReminder();
        await refreshAssistance();
      });
    }
    for (const item of proposed.suggestions) {
      const row = record(byId("suggestion-list"), "Optional: " + item.title,
        item.reason + " Supporting record IDs: " + item.source_ids.join(", "));
      for (const [label, value] of [["Dismiss", "dismissed"], ["Helpful", "helpful"], ["Incorrect", "incorrect"]]) {
        recordButton(row, label, () => vote(item, "suggestion", value));
      }
    }
    if (!items.reminders.length) byId("reminder-list").append(element("p", "No available reminders."));
    if (!proposed.suggestions.length) byId("suggestion-list").append(element("p", "No suggestions right now."));
    if (review) {
      for (const entry of review.feedback) record(byId("feedback-list"), entry.value.replaceAll("_", " "),
        entry.actor + " · " + new Date(entry.timestamp * 1000).toLocaleString() + " · Reminder " + entry.reminder_id);
      if (!review.feedback.length) byId("feedback-list").append(element("p", "No feedback yet."));
    }
    byId("assistance-status").textContent = "Reminders updated.";
  } catch (error) {
    if (started === epoch) byId("assistance-status").textContent = error.message;
  } finally { assistanceBusy = false; }
}

byId("refresh-assistance").onclick = () => refreshAssistance();
byId("cancel-reminder-edit").onclick = resetReminder;
byId("reminder-form").onsubmit = event => {
  event.preventDefault();
  const fields = event.currentTarget.elements;
  action(event.submitter, async () => {
    const data = {title: fields.title.value.trim(), due_at: new Date(fields.due_at.value).toISOString(),
      approved: fields.approved.checked, visible: fields.visible.checked,
      active: editingReminder?.active ?? true, expires_at: editingReminder?.expires_at ?? null,
      source_memory_id: editingReminder?.source_memory_id ?? null};
    await api(editingReminder ? "reminders/" + editingReminder.id : "reminders",
      editingReminder ? "PUT" : "POST", data);
    resetReminder(); status("Reminder saved."); await refreshAssistance();
  });
};

function showGuidance(session) {
  if(!session?.instruction || session.expired || session.status!=='active' || session.needs_assistance || session.observation?.failure)stopGuidanceLive();
  window.speechSynthesis?.cancel();
  byId("guidance-picture").hidden = true;
  byId("guidance-picture").removeAttribute?.("src");
  byId("read-step").hidden = !session?.instruction || !("speechSynthesis" in window);
  byId("stop-step-audio").hidden = byId("read-step").hidden;
  byId("guidance-instruction").classList[session?.large_text ? "add" : "remove"]("large-text");
  if (session?.image && session.instruction) {
    byId("guidance-picture").src = session.image;
    byId("guidance-picture").alt = session.image_alt || "Approved activity picture";
    byId("guidance-picture").hidden = false;
  }
  guidanceSession = session;
  byId('guidance-scan').hidden = !session?.instruction || session.expired;
  byId('guidance-objects').textContent = session ?
    'State: '+(session.workflow_state || session.status)+'. Required objects: '+(session.required_objects?.join(', ') || 'None configured')+
    '. '+(session.observation ? session.observation.status+'. Detected: '+(session.observation.detections.map(d=>d.label+' (detector score '+d.confidence.toFixed(2)+')').join(', ') || 'none')+'. Missing: '+(session.observation.missing.join(', ') || 'none')+'. '+session.observation.message : 'Camera feedback is optional. Confirm manually if recognition is unavailable.')+
    (session.skipped_steps?.length ? ' Skipped steps: '+session.skipped_steps.map(n=>n+1).join(', ')+'. Skipped is not completed.' : '') : '';
    byId("guidance-actions").replaceChildren();
  if (!session) {
    byId("guidance-instruction").textContent = "Choose an approved activity to begin.";
    return;
  }
  byId("guidance-instruction").textContent = session.available
    ? `${session.title} — ${session.status}. ${session.confirmed_steps} of ${session.step_count} steps reviewed. ` +
      (session.instruction || "No active step. Resume, complete or restart as appropriate.") +
      " " + session.presentation_reason + " Source: " + session.source.source
    : session.message;
  for (const [label, actionName] of [["Confirm this step", "confirm"], ["Help", "help"], ["Repeat", "repeat"],
    ["Simpler explanation", "simpler"], ["Pause", "pause"], ["Resume", "resume"],
    ["Complete activity", "complete"], ["Restart from beginning", "restart"], ["Dismiss", "dismiss"],
    ['Skip this step','skip'],['Cancel activity','cancel'],['Request activity assistance','assist']]) {
    if(actionName==='skip' && !session.skip_allowed) continue;
    recordButton(byId("guidance-actions"), label, () => sendGuidance({action: actionName}));
    const enabled = actionName==='restart' ? session.available || session.expired :
      ['dismiss','cancel'].includes(actionName) ? !['completed','cancelled','dismissed'].includes(session.status) :
      actionName==='resume' ? session.status==='paused' || session.needs_assistance :
      actionName==='complete' ? session.status==='active' && session.confirmed_steps===session.step_count && !session.needs_assistance :
      Boolean(session.instruction) && (!['confirm','skip'].includes(actionName) || !session.needs_assistance);
    byId('guidance-actions').lastElementChild.disabled = !enabled;
  }
}

async function sendGuidance(command) {
  stopGuidanceLive();
  if (!guidanceSession) throw new Error("Start or select an activity first.");
  const started = epoch;
  const session = guidanceSession;
  if((command.action==='skip' || command.utterance?.trim().toLowerCase()==='skip step') &&
     !confirm('Skip this caregiver-approved optional step? It will be recorded as skipped, not completed.')) return;
  try {
    const result = await api("activity-sessions/" + session.id + "/actions", "POST",
      {version: session.version, use_llm:byId('guidance-use-llm').checked &&
        (command.action==='simpler' || ['simpler explanation','re-explain'].includes(command.utterance?.trim().toLowerCase())), ...command});
    if (started !== epoch) return;
    showGuidance(result);
    byId("guidance-status").textContent = "Activity updated. Progress changes only when you confirm a step.";
  } catch (error) {
    if (started !== epoch) return;
    await refreshGuidance();
    throw error;
  }
}

async function refreshGuidance() {
  if (!assistanceRole || guidanceBusy) return;
  guidanceBusy = true;
  const started = epoch;
  byId("guidance-status").textContent = "Loading activities…";
  try {
    const result = await api("activities");
    const patient = assistanceRole === "patient";
    const sessions = await api(patient ? 'activity-sessions' : 'caregiver/activity-sessions');
    const preference = patient ? await api("assistance-preference") : null;
    if (started !== epoch) return;
    byId("activity-form").hidden = patient;
    byId("patient-guidance").hidden = !patient;
    byId('caregiver-guidance-review').hidden=patient;
    if(!patient){
      const configured=await api('caregiver/guidance-preference');
      if(started!==epoch)return;
      byId('caregiver-guidance-preference').elements.level.value=configured.level;
      byId('caregiver-guidance-preference').elements.large_text.checked=configured.large_text;
      byId('caregiver-session-history').replaceChildren();
      for(const session of sessions.sessions) record(byId('caregiver-session-history'),session.title || 'Unavailable activity',
        (session.workflow_state || session.status)+'; steps reviewed '+session.confirmed_steps+
        '; manually confirmed '+(session.manual_confirmations ?? session.confirmed_steps)+'; skipped '+(session.skipped_steps?.length || 0)+
        (session.needs_assistance ? '; Patient requested assistance. No message sent.' : ''));
      for(const event of sessions.events || []) record(byId('caregiver-session-history'),event.action.replaceAll('_',' '),
        new Date(event.time*1000).toLocaleString()+'; '+event.outcome);
    }
    byId("activity-list").replaceChildren();
    byId("session-list").replaceChildren();
    for (const item of result.activities) {
      const row = record(byId("activity-list"), item.title,
        item.steps.length + " steps · Source: " + item.source +
        (!patient ? (item.approved ? " · Approved" : " · Not approved") : ""));
      recordButton(row, patient ? "Start or recover activity" : "Edit activity", async () => {
        if (patient) {
          const result = await api("activity-sessions", "POST", {activity_id: item.id});
          if (started === epoch) showGuidance(result);
        } else {
          editingActivity = item;
          const fields = byId("activity-form").elements;
          fields.title.value = item.title;
          fields.session_minutes.value = item.session_minutes || 1440;
          fields.source.value = item.source;
          fields.steps.value = item.steps.map(step => [step.text, step.simple || "", step.help || "", step.image || "", step.image_alt || "",(step.required_objects || []).join(','),step.skip_allowed ? 'yes' : 'no'].join(" | ")).join("\n");
          for (const key of ["approved", "visible", "active"]) fields[key].checked = item[key];
          byId("activity-editor-title").textContent = "Edit activity";
          fields.title.focus();
        }
      });
    }
    if (!result.activities.length) byId("activity-list").append(element("p", "No available activities."));
    if (patient) {
      byId("preference-form").elements.level.value = preference.level;
      byId("large-text").checked = Boolean(preference.large_text);
      for (const session of sessions.sessions) {
        const row = record(byId("session-list"), session.title || "Unavailable activity",
          session.status + " · " + session.confirmed_steps + " steps reviewed");
        recordButton(row, "Show saved progress", async () => showGuidance(session));
      }
      showGuidance(sessions.sessions.find(item => item.id === guidanceSession?.id) ||
        sessions.sessions.find(item => ["active", "paused"].includes(item.status)) || null);
    }
    byId("guidance-status").textContent = "Activities updated. Saved progress has not advanced.";
  } catch (error) {
    if (started === epoch) byId("guidance-status").textContent = error.message;
  } finally { guidanceBusy = false; }
}

byId("refresh-guidance").onclick = () => refreshGuidance();
byId('caregiver-guidance-preference').onsubmit=event=>{
  event.preventDefault();const f=event.currentTarget.elements;
  action(event.submitter,async()=>{await api('caregiver/guidance-preference','PUT',{level:f.level.value,large_text:f.large_text.checked});status('Explicit guidance preference saved.');});
};
byId('guidance-scan').onclick=event=>action(event.currentTarget,async()=>{
  if(!guidanceSession?.instruction)throw Error('Select an active instruction first.');
  if(!visionEnabled)throw Error('Camera models are unavailable. Confirm manually or request activity assistance.');
  if(!stream){await byId('camera').onclick({currentTarget:byId('camera')});}
  if(!stream){stopGuidanceLive();throw Error('Camera access unavailable. Check browser permission, confirm manually or request assistance.');}
  const video=byId('preview');
  if(!video.videoWidth)throw Error('Wait for the camera preview, then try again.');
  const session=guidanceSession,started=epoch,canvas=byId('frame');
  canvas.width=Math.min(video.videoWidth,640);canvas.height=Math.round(canvas.width*video.videoHeight/video.videoWidth);
  canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
  const frame=canvas.toDataURL('image/jpeg',.8).split(',')[1];canvas.width=0;
  const result=await api('activity-sessions/'+session.id+'/observe','POST',{version:session.version,frame});
  if(started===epoch)showGuidance(result);
});
byId('guidance-live').onchange=()=>{
  if(!byId('guidance-live').checked){stopGuidanceLive();return;}
  if(!visionEnabled || !guidanceSession?.instruction){
    stopGuidanceLive();status('Live camera guidance is unavailable. Confirm manually or request activity assistance.');return;
  }
  const started=epoch;
  const check=()=>{
    if(started!==epoch || !guidanceSession?.instruction || guidanceSession.status!=='active' || guidanceSession.needs_assistance){stopGuidanceLive();return;}
    const button=byId('guidance-scan');if(!button.disabled)button.onclick({currentTarget:button});
  };
  guidanceLiveTimer=setInterval(check,3000);check();
};
byId("reset-activity").onclick = () => {
  editingActivity = null; byId("activity-form").reset();
  byId("activity-editor-title").textContent = "New activity";
};
byId("activity-form").onsubmit = event => {
  event.preventDefault();
  const started = epoch;
  const fields = event.currentTarget.elements;
  action(event.submitter, async () => {
    const data = {title: fields.title.value.trim(), source: fields.source.value.trim(),session_minutes:Number(fields.session_minutes.value),
      steps: fields.steps.value.split("\n").filter(line => line.trim()).map(line => {
        const [text, simple, help, image, image_alt,objects='',skip='no'] = line.split("|").map(part => part.trim());
        return {text, simple: simple || null, help: help || null, image: image || null, image_alt: image_alt || null,
          required_objects:objects.split(',').map(s=>s.trim()).filter(Boolean),skip_allowed:skip==='yes'};
      })};
    for (const key of ["approved", "visible", "active"]) data[key] = fields[key].checked;
    await api(editingActivity ? "activities/" + editingActivity.id : "activities", editingActivity ? "PUT" : "POST", data);
    if (started !== epoch) return;
    byId("reset-activity").onclick();
    await refreshGuidance();
  });
};
byId("preference-form").onsubmit = event => {
  event.preventDefault();
  action(event.submitter, async () => {
    await api("assistance-preference", "PUT", {level: event.currentTarget.elements.level.value,
      large_text: byId("large-text").checked});
    await refreshGuidance();
  });
};
byId("guidance-command-form").onsubmit = event => {
  event.preventDefault();
  const utterance = byId("guidance-command").value.trim();
  action(event.submitter, async () => {
    if(guidanceVoiceVersion && (guidanceVoiceVersion.id!==guidanceSession?.id || guidanceVoiceVersion.version!==guidanceSession?.version)){
      guidanceVoiceVersion=null;byId('guidance-command').value='';
      throw Error('That dictated command is stale. Review the current step and dictate again.');
    }
    await sendGuidance({utterance}); byId("guidance-command").value = "";
    guidanceVoiceVersion=null;
  });
};
byId('guidance-command').oninput=()=>{guidanceVoiceVersion=null;};
