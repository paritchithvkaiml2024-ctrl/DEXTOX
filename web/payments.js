let paymentReview=null;
let paymentRequestId=null;
let paymentVoiceTarget=null;
let paymentVoiceBinding=null;
let paymentFrame=null, paymentStream=null, paymentPreviewURL=null, paymentCorrection=null;
let paymentCaptureEpoch=0;

function stopPaymentCapture(){
  paymentCaptureEpoch++;
  paymentStream?.getTracks().forEach(t=>t.stop());paymentStream=null;
  byId("payment-video").srcObject=null;
  for(const id of ["payment-video","payment-capture","payment-stop-camera"])byId(id).hidden=true;
}
function clearPaymentImage(){
  stopPaymentCapture();paymentFrame=null;
  if(paymentPreviewURL)URL.revokeObjectURL(paymentPreviewURL);paymentPreviewURL=null;
  byId("payment-preview").removeAttribute("src");byId("payment-preview").hidden=true;
  byId("payment-image").value="";
}
function previewPayment(file){
  clearPaymentImage();
  if(file.size>1500000 || !["image/png","image/jpeg","image/webp"].includes(file.type))throw Error("Choose a PNG, JPEG or WebP under 1.5 MB.");
  paymentFrame=file;paymentPreviewURL=URL.createObjectURL(file);byId("payment-preview").src=paymentPreviewURL;byId("payment-preview").hidden=false;paymentRequestId=null;
}

function resetPayments() {
  clearPaymentImage();paymentVoiceBinding=null;paymentCorrection=null;
  paymentReview=null;paymentRequestId=null;paymentVoiceTarget=null;
  byId("payment-companion").hidden=true;
  byId("payment-form").reset();byId("payment-command-form").reset();byId("payment-policy-form").reset();
  for (const id of ["payment-current","payment-history"]) byId(id).replaceChildren();
  byId("payment-status").textContent="";
  byId("payment-audit").textContent="";
}

async function paymentWork(button,work) {
  const started=epoch;button.disabled=true;byId("payment-status").textContent="Working…";
  try {await work(started);if(started===epoch)byId("payment-status").textContent="Updated. No payment was executed.";}
  catch(error){if(started===epoch)byId("payment-status").textContent=error instanceof TypeError ? "Connection unavailable. Refresh to check the review; do not assume it was acknowledged." : error.message;}
  finally{button.disabled=false;}
}

async function refreshPayments() {
  if(!assistanceRole)return;
  const started=epoch;
  const reviews=await api("payments/reviews");
  const capabilities=await api("payments/capabilities");
  const policy=assistanceRole==="caregiver" ? await api("payments/policy") : null;
  const audit=policy ? await api("payments/audit") : null;
  if(started!==epoch)return;
  byId("payment-companion").hidden=false;
  byId("payment-ocr-notice").textContent=capabilities.ocr_available ? "Local image reading is configured. Always check extracted details." : "Automatic image reading is unavailable on this computer. Please enter the recipient, amount and currency manually.";
  byId("payment-patient").hidden=assistanceRole!=="patient";
  byId("payment-caregiver").hidden=assistanceRole!=="caregiver";
  for(const id of ["payment-dictate-details","payment-dictate-command"])byId(id).hidden=!SpeechInput;
  if(policy){const f=byId("payment-policy-form").elements;f.thresholds.value=Object.entries(policy.thresholds).map(([c,v])=>c+": "+v).join("\n");f.recipients.value=policy.recipients.join("\n");f.retention_days.value=policy.retention_days || 7;}
  if(audit)byId("payment-audit").textContent=audit.events.map(e=>`${new Date(e.time*1000).toLocaleString()}: ${e.actor} ${e.action} (${e.outcome})`).join("\n") || "No payment review activity yet.";
  byId("payment-history").replaceChildren();
  for(const item of reviews.reviews){
    const row=record(byId("payment-history"),item.fields.merchant || "Recipient missing",item.status+" — "+(item.fields.currency || "")+" "+(item.fields.amount || "Amount missing"));
    recordButton(row,"Review details",async()=>showPayment(item));
  }
  if(!reviews.reviews.length)byId("payment-history").append(element("p","No payment reviews yet."));
  if(paymentReview){const fresh=reviews.reviews.find(r=>r.id===paymentReview.id);if(fresh)showPayment(fresh);}
}

function showPayment(item) {
  window.speechSynthesis?.cancel();paymentReview=item;
  const container=byId("payment-current");container.replaceChildren();
  const summary=element("h3",`${item.fields.currency || "Currency missing"} ${item.fields.amount || "Amount missing"} — ${item.fields.merchant || "Recipient missing"}`);
  summary.classList.add("payment-summary");container.append(summary,element("p",item.status),element("p",item.explanation));
  container.append(element("h4",item.advisory_state || "Review recommended"));
  if(item.understanding)container.append(element("p",`Screen labels: ${item.understanding.transaction_type}; action ${item.understanding.action}; status ${item.understanding.visible_status}. Screen claims are not independently verified.`));
  if(item.assistance?.status==="DRAFT")container.append(element("p",`Unsent draft to ${item.assistance.recipient}: ${item.assistance.message}`));
  container.append(element("p",`Source: ${item.extraction_source}. OCR confidence: ${item.confidence===null ? "not measured" : Math.round(item.confidence*100)+"% (engine signal, not verified accuracy)"}. Expires: ${new Date(item.expires_at*1000).toLocaleString()}`));
  if(item.fields.reference)container.append(element("p","Reference: "+item.fields.reference));
  if(item.fields.purpose)container.append(element("p","Purpose: "+item.fields.purpose));
  if(item.llm_status==="deterministic_fallback")container.append(element("p","Language assistance unavailable. Deterministic extraction was used."));
  for(const flag of item.risk_flags)container.append(element("p","Check: "+flag.explanation));
  if(item.status==="EXTRACTION_FAILED")container.append(element("p","Extraction failed. Enter corrected details above and create a new review. The image is not retained."));
  if(["ACKNOWLEDGED","CANCELLED","EXPIRED"].includes(item.status))return;
  if(assistanceRole==="patient"){
    const correct=element("button","Correct details in a new review");container.append(correct);correct.onclick=()=>{
      clearPaymentImage();paymentRequestId=null;paymentCorrection=item.id;
      const f=byId("payment-form").elements;for(const key of ["merchant","amount","currency","reference","purpose"])f[key].value=item.fields[key] || "";
      f.text.value="";f.merchant.focus();byId("payment-status").textContent="Check the original and edit the fields. Submit to create a linked correction; the original history is preserved.";
    };
    for(const [label,command] of [["Read payment details","read"],["Repeat explanation","read"],["Acknowledge reviewed details — no payment","acknowledge"],["Cancel review","cancel"],["Ask caregiver to review","help"]]){
      const button=element("button",label);container.append(button);button.onclick=()=>paymentCommand(button,{action:command});
      if(command==="acknowledge" && item.status!=="REVIEW_REQUIRED")button.disabled=true;
    }
    if(item.assistance?.status==="DRAFT")for(const [label,action] of [["Send this draft to caregiver inbox","confirm_help"],["Cancel help draft","cancel_help"]]){
      const button=element("button",label);container.append(button);button.onclick=()=>paymentCommand(button,{action});
    }
  }else if(item.status==="CAREGIVER_REVIEW_REQUESTED"){
    for(const [label,resolution] of [["Resolve: details reviewed","reviewed"],["Resolve: correction needed","needs_correction"]]){
      const button=element("button",label);container.append(button);button.onclick=()=>paymentCommand(button,{action:"resolve",resolution});
    }
  }
}

async function paymentCommand(button,command) {
  return paymentWork(button,async active=>{
    if(!paymentReview)throw Error("Select a payment review first.");
    const item=paymentReview;
    if(command.utterance && paymentVoiceBinding && (paymentVoiceBinding.id!==item.id || paymentVoiceBinding.version!==item.version))throw Error("The review changed after dictation. Review it and dictate again.");
    const updated=await api(`payments/reviews/${item.id}/actions`,"POST",{version:item.version,risk_digest:item.risk_digest,...command});
    if(active!==epoch)return;
    showPayment(updated);
    if(command.action!=="read" && !["read payment details","repeat payment explanation"].includes(command.utterance?.trim().toLowerCase()))await refreshPayments();
    if(command.action==="read" || ["read payment details","repeat payment explanation"].includes(command.utterance?.trim().toLowerCase())){
      if(updated.status!=="EXPIRED" && "speechSynthesis" in window){const audio=new SpeechSynthesisUtterance(updated.explanation);audio.lang=updated.language==="ta" ? "ta-IN" : "en-IN";window.speechSynthesis.speak(audio);}
    }
  });
}

byId("payment-refresh").onclick=event=>paymentWork(event.currentTarget,refreshPayments);
byId("payment-new").onclick=()=>{clearPaymentImage();paymentRequestId=null;paymentReview=null;paymentCorrection=null;paymentVoiceBinding=null;byId("payment-current").replaceChildren();byId("payment-form").reset();byId("payment-status").textContent="Cleared locally. Existing encrypted history is retained until its deadline.";};
byId("payment-form").oninput=()=>{paymentRequestId=null;};
byId("payment-form").onchange=()=>{paymentRequestId=null;};
byId("payment-form").onsubmit=event=>{
  event.preventDefault();const f=event.currentTarget.elements;
  paymentWork(event.submitter,async active=>{
    const file=paymentFrame || byId("payment-image").files[0];let encoded=null;
    if(file){
      if(file.size>1500000 || !["image/png","image/jpeg","image/webp"].includes(file.type))throw Error("Choose a PNG, JPEG or WebP under 1.5 MB.");
      encoded=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=()=>reject(Error("Could not read image."));reader.readAsDataURL(file);});
    }
    if(active!==epoch)return;
    paymentRequestId ||= crypto.randomUUID();
    const body={request_id:paymentRequestId,image:encoded,image_kind:f.image_kind.value,text:f.text.value,use_llm:f.use_llm.checked,language:f.language.value,share_with_caregiver:f.share_with_caregiver.checked,correction_of:paymentCorrection};
    for(const field of ["merchant","amount","currency","reference","purpose"])body[field]=f[field].value.trim() || null;
    const item=await api("payments/reviews","POST",body);
    if(active!==epoch)return;
    clearPaymentImage();paymentCorrection=null;showPayment(item);await refreshPayments();
  });
};
byId("payment-policy-form").onsubmit=event=>{
  event.preventDefault();const f=event.currentTarget.elements;const thresholds={};
  for(const line of f.thresholds.value.split("\n").filter(s=>s.trim())){const [currency,amount]=line.split(":");thresholds[currency.trim().toUpperCase()]=amount?.trim() || "";}
  paymentWork(event.submitter,async active=>{await api("payments/policy","PUT",{thresholds,recipients:f.recipients.value.split("\n").map(s=>s.trim()).filter(Boolean),retention_days:Number(f.retention_days.value)});if(active===epoch)await refreshPayments();});
};
byId("payment-command-form").onsubmit=event=>{event.preventDefault();paymentCommand(event.submitter,{utterance:byId("payment-command").value});};
for(const [id,target] of [["payment-dictate-details","payment-text"],["payment-dictate-command","payment-command"]]){
  byId(id).onclick=()=>{paymentVoiceTarget=target;paymentVoiceBinding=paymentReview ? {id:paymentReview.id,version:paymentReview.version} : null;for(const mode of ["voice-choice-mode","voice-guidance-mode","voice-communication-mode"])byId(mode).checked=false;byId("listen").onclick();};
}
byId("payment-stop-audio").onclick=()=>window.speechSynthesis?.cancel();
byId("payment-image").onchange=event=>{try{const file=event.currentTarget.files[0];if(file)previewPayment(file);}catch(error){byId("payment-status").textContent=error.message;}};
for(const [id,screen] of [["payment-camera",false],["payment-screen",true]])byId(id).onclick=event=>paymentWork(event.currentTarget,async active=>{
  if(!window.confirm("Allow a visible capture preview? Nothing will be captured until you press Capture. Avoid showing PINs, OTPs or passwords."))return;
  stopPaymentCapture();
  const captureEpoch=paymentCaptureEpoch;
  const stream=await (screen ? navigator.mediaDevices.getDisplayMedia({video:true,audio:false}) : navigator.mediaDevices.getUserMedia({video:{facingMode:"environment"},audio:false}));
  if(active!==epoch || captureEpoch!==paymentCaptureEpoch){stream.getTracks().forEach(t=>t.stop());return;}
  paymentStream=stream;byId("payment-video").srcObject=stream;
  for(const part of ["payment-video","payment-capture","payment-stop-camera"])byId(part).hidden=false;
  stream.getVideoTracks()[0].addEventListener("ended",()=>{if(paymentStream===stream)stopPaymentCapture();});
});
byId("payment-stop-camera").onclick=stopPaymentCapture;
byId("payment-capture").onclick=event=>paymentWork(event.currentTarget,async active=>{
  const video=byId("payment-video");if(!video.videoWidth)throw Error("Camera is not ready. Try again or upload a screenshot.");
  const canvas=document.createElement("canvas"),scale=Math.min(1,1600/Math.max(video.videoWidth,video.videoHeight));canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);
  canvas.getContext("2d").drawImage(video,0,0,canvas.width,canvas.height);stopPaymentCapture();
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/jpeg",.85));canvas.width=canvas.height=0;
  if(active===epoch && blob)previewPayment(blob);
});
function renderPaymentDemo(kind){
  const canvas=document.createElement("canvas");canvas.width=1000;canvas.height=520;const ctx=canvas.getContext("2d");ctx.fillStyle="white";ctx.fillRect(0,0,1000,520);ctx.fillStyle="black";ctx.font="32px Arial";
  const lines=["SYNTHETIC DEMO - NOT A BANK",`Merchant: ${kind==="unknown" ? "Fictional Stranger" : "Fictional Grocery"}`,`Amount: INR ${kind==="request" ? "5000.00" : "150.00"}`,`Type: ${kind==="request" ? "Payment request" : "Sending money"}`,`Action: ${kind==="request" ? "Request money" : "Pay"}`,"Status: Pending"];
  if(kind==="sensitive")lines.push("PIN: 0000");
  if(kind==="blurred")ctx.filter="blur(8px)";
  lines.forEach((line,i)=>ctx.fillText(line,30,55+i*58));
  canvas.toBlob(blob=>{if(blob)previewPayment(blob);canvas.width=canvas.height=0;},"image/png");
}
// Capture the selection before resetting the form.
byId("payment-load-demo").onclick=()=>{const kind=byId("payment-demo").value;byId("payment-form").reset();paymentCorrection=null;renderPaymentDemo(kind);};
window.addEventListener("pagehide",clearPaymentImage);
