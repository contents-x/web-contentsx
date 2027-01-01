'use strict';
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const query=new URLSearchParams(location.search);
const campaign=new URLSearchParams(location.hash.slice(1));
const safeMark=key=>{
 const v=campaign.get(key)||query.get(key)||'';
 return /^[a-zA-Z0-9_.-]{1,64}$/.test(v)?v:null;
};
const entry=key=>{const path=campaign.get(key)||'';return /^\/(?:[a-z0-9-]+\.html)?$/.test(path)?'https://irohanavi.jp'+path:null};
const replaceQuery=(key,val)=>{
  const url=new URL(location.href);
  if(val)url.searchParams.set(key,val);else url.searchParams.delete(key);
  if(key==='source'){
    for(const k of ['people','months','files']){
      const v=query.get(k);
      if(val==='estimate'&&v!==null&&/^\d{1,6}$/.test(v))url.searchParams.set(k,v);
      else url.searchParams.delete(k);
    }
  }
  try{history.replaceState(history.state,'',url)}catch{ /* URLが更新できなくても入力を続ける */ }
};
if($('#contact-form')){
 const topics={
  "video": {
    "label":"動画1本の無料制作のお申し込み",
    "title":"動画1本の無料制作",
    "lead":"お手元の資料をもとに、社員向けの動画を1本無料で制作します。まずは、どんな場面を誰に伝えたいかお聞かせください。資料の添付は不要です。",
    "submit":"無料制作を申し込む",
    "placeholder":"例　出張後に領収書の添付漏れが多いので、新入社員に申請の手順を伝えたいです。",
    "next":["ご希望のテーマと対象者をお知らせください","担当者からメールでご連絡します","元の資料の受け渡し方法や制作内容を打ち合わせ、動画を1本制作します"],
    "thanks":"無料制作のお申し込みを受け付けました。",
    "thanksNote":"担当者からメールでご連絡します。"
  },
  "meeting": {
    "label": "オンライン相談のご予約",
    "title": "オンライン相談",
    "lead": "社内資料の共有や研修の進め方、社員ごとの記録の見方について、30分のオンライン相談でお話しします。",
    "submit": "オンライン相談を申し込む",
    "placeholder": "ご希望の日時の候補や、情報共有・研修でお困りのことをご記入ください。",
    "next": [
      "このフォームでお申し込み",
      "担当者から、日時の候補をメールでお送りします",
      "30分のオンライン相談で、ご利用方法をご案内"
    ],
    "thanks": "お申し込みありがとうございます。",
    "thanksNote": "担当者から、3営業日以内に日時の候補をお送りします。"
  },
  "document": {
    "label": "資料のご請求",
    "title": "資料のご請求",
    "lead": "イロハナビでできること、料金、始めるまでの流れをまとめた資料をお送りします。社内で回して検討したい方に。",
    "submit": "資料を請求する",
    "placeholder": "ご質問などがあればご記入ください。",
    "next": [
      "このフォームでご請求",
      "担当者から、資料をメールでお送りします",
      "ご不明な点は、いつでもご相談ください"
    ],
    "thanks": "ご請求ありがとうございます。",
    "thanksNote": "3営業日以内に、資料をメールでお送りします。"
  },
  "contact": {
    "label": "そのほかのお問い合わせ",
    "title": "お問い合わせ",
    "lead": "イロハナビについてのご質問やご相談を承ります。",
    "submit": "送信する",
    "placeholder": "お問い合わせの内容をご記入ください。",
    "next": [
      "このフォームで送信",
      "担当者から、3営業日以内にご連絡します"
    ],
    "thanks": "お問い合わせありがとうございます。",
    "thanksNote": "3営業日以内にご連絡します。"
  }
};
const form=$('#contact-form'),confirmation=$('#confirm-form'),real=location.origin==='https://contentsx.jp';
 const source=query.get('source'),initial=['video','meeting','document'].includes(source)?source:source==='estimate'?'meeting':source==='trial'?'video':'contact';
 const current=()=>form.elements.topic.value;
 const take=()=>{
    const fd=new FormData(form);
    return Object.fromEntries(Array.from(fd,([k,v])=>[k,String(v).trim()]));
 };
 const apply=()=>{
   const id=current(),t=topics[id];
   $('#contact-title').textContent=source==='estimate'&&id==='meeting'?'お見積もりのご相談':t.title;
   $('#contact-lead').textContent=source==='estimate'&&id==='meeting'?'ご利用人数と期間、希望する運用方法をお聞かせください。ご希望に合わせてお見積もりします。':t.lead;
   $('#contact-next').innerHTML=t.next.map(s=>`<li>${s}</li>`).join('');
   form.elements.message.placeholder=t.placeholder;
   $('#send-form').textContent=t.submit;
   const intent=source==='estimate'&&id==='meeting'?'estimate':id;
   if (new URL(location.href).searchParams.get('source')!==intent) replaceQuery('source',intent);
   document.title=t.title+'｜イロハナビ';
 };
 if(!real)$('#preview-notice').hidden=false;
 if(source==='estimate'){
   const hint=document.createElement('small');
   hint.id='topic-note';
   hint.textContent='お問い合わせ内容は用件ごとに入力できます。この画面で元の用件を選び直すと、入力した内容に戻ります。';
   form.elements.message.after(hint);
   form.elements.message.setAttribute('aria-describedby',hint.id);
   Object.assign(topics.meeting,{title:'お見積もりのご相談',label:'お見積もりのご相談',submit:'見積もりを依頼する',thanks:'お見積もりのご依頼を受け付けました。',thanksNote:'ご利用条件を確認し、担当者からメールでご連絡します。',placeholder:'利用人数・期間やご希望をお書きください。',next:['このフォームからご相談','担当者がご利用条件を確認','ご希望に合わせてお見積もりをご案内']});
   const option=$('input[value="meeting"]',form).nextElementSibling;
   $('b',option).textContent='見積もり相談';
   $('small',option).textContent='利用人数・期間から試算';
 }
 form.elements.topic.value=initial;
 apply();
 const users=Number(query.get('people')),months=Number(query.get('months')),files=Number(query.get('files'));
 if(source==='estimate'&&Number.isInteger(users)&&users>0&&users<=999999&&Number.isInteger(months)&&[6,12].includes(months)&&Number.isInteger(files)&&files>=0&&files<=9999){
   form.elements.message.value=`以下の条件で見積もりを希望します。\nご利用人数　${users.toLocaleString('ja-JP')}名\nご利用期間　${months}か月\n動画の持ち出し　${files}本`;
 }
 // 見積もり条件を別の用件に混ぜない。本文はこの画面を開いている間だけ保持。
 let previousTopic=current();
 const drafts=new Map();
 form.addEventListener('change',e=>{
   if(e.target.name!=='topic')return;
   const id=current();
   if(source==='estimate'&&id!==previousTopic){
     drafts.set(previousTopic,form.elements.message.value);
     form.elements.message.value=drafts.get(id)??'';
     previousTopic=id;
   }
   apply();
 });
 let sending=false,eventId;
 form.addEventListener('input',()=>{eventId=null});
 form.addEventListener('change',()=>{eventId=null});
 const showForm=()=>{confirmation.hidden=true;form.hidden=false;form.scrollIntoView({block:'start'});$('input:checked',form).focus({preventScroll:true})};
 $('#edit-form').addEventListener('click',showForm);
 $$('.form-field input[required]',form).forEach(el=>el.addEventListener('input',()=>el.setCustomValidity(el.value.trim()?'':'入力してください。')));
 form.addEventListener('submit',event=>{
   event.preventDefault();
   if(!form.reportValidity())return;
   const data=take();
   if(data.website)return;
   $('#confirm-list').replaceChildren();
   for(const [k,v] of Object.entries({topic:'ご用件',company:'会社名',department:'部署',fullName:'お名前',email:'メールアドレス',phone:'電話番号',size:'従業員数',message:'お問い合わせ内容'})){
     const row=document.createElement('div');
     const dt=document.createElement('dt'),dd=document.createElement('dd');
     dt.textContent=v;dd.textContent=k==='topic'?topics[data.topic].label:data[k]||'未入力';
     row.append(dt,dd);$('#confirm-list').append(row);
   }
   form.hidden=true;confirmation.hidden=false;
   $('#confirm-note').textContent=real?'内容にお間違いがないかご確認ください。':'プレビューのため、入力した内容は送信されません。';
   $('#send-form').hidden=!real;
   confirmation.focus({preventScroll:true});confirmation.scrollIntoView({block:'start'});
 });
 $('.form-submit').textContent='入力内容を確認する';
 $('.form-submit').disabled=false;
 $('#send-form').addEventListener('click',async e=>{
   if(!real||e.currentTarget.disabled||confirmation.hidden||!form.checkValidity())return;
   const data=take(),button=e.currentTarget;
   if(data.website||data.consent!=='yes')return;
   if(sending)return;
   sending=true;
   button.disabled=true;$('#edit-form').disabled=true;
   $('#confirm-note').textContent='送信中です。';
   const controller=new AbortController();
   const timer=setTimeout(()=>controller.abort(),20000);
   try{
     eventId=eventId||crypto.randomUUID();
     const label=topics[data.topic].label;
     const fields=[
       {name:'service',label:'サービス',value:'イロハナビ'},
       {name:'size',label:'従業員数',value:data.size},
       {name:'entry',label:'初回ページ',value:entry('entry')},
       {name:'from',label:'お問い合わせ直前のページ',value:entry('from')}
     ].filter(field=>field.value);
     const payload={
       company_name:data.company,department:data.department,full_name:data.fullName,
       email:data.email,phone:data.phone,form_kind:'inquiry',external_event_id:eventId,
       subject:'【イロハナビ】'+label,
       message:['【イロハナビ】'+label,data.size?'従業員数　'+data.size:'',data.message].filter(Boolean).join('\n'),
       hp:data.website,fields,
       page_url:location.origin+location.pathname+'?source='+(source==='estimate'&&data.topic==='meeting'?'estimate':data.topic),
       referrer:entry('from')||entry('entry'),
       utm_source:safeMark('utm_source'),utm_medium:safeMark('utm_medium'),utm_campaign:safeMark('utm_campaign')
     };
     const response=await fetch('https://crm.contentsx.jp/api/inbound/s/f36d91ce73f8d0d080796eb551680eca',{
       method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),
       credentials:'omit',redirect:'error',signal:controller.signal
     });
     if(!response.ok||(await response.json()).ok!==true)throw new Error('unconfirmed');
     confirmation.hidden=true;
     $('#sent h2').textContent=topics[data.topic].thanks;
     $('#sent p').textContent=topics[data.topic].thanksNote;
     $('#sent').hidden=false;$('#sent').focus();form.reset();drafts.clear();
   }catch{
     $('#confirm-note').textContent='受付を確認できませんでした。入力内容は残っています。時間をおいてもう一度送信するか、office@contentsx.jp または 03-6261-0764 までご連絡ください。';
     button.disabled=false;$('#edit-form').disabled=false;
   }finally{clearTimeout(timer);sending=false}
 });
}
