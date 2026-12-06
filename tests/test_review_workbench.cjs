// Isolated DOM tests. No user browser storage or human decisions are changed.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {execFileSync}=require('node:child_process');
const {JSDOM}=require('../frontend/node_modules/jsdom');
// Build only synthetic unit fixtures; do not require or inspect a user's corpus.
const html=execFileSync(path.join(__dirname,'../.venv/Scripts/python.exe'),['-c',`
import copy, tempfile
from pathlib import Path
from tests.test_vision_benchmark_corpus import make_collection_fixture
from vision_benchmark.dataset import write_new_json
from vision_benchmark.review_workbench import build_workbench
with tempfile.TemporaryDirectory() as temp:
    fixture=make_collection_fixture(Path(temp))
    review=copy.deepcopy(fixture['review'])
    review['reviewer']=''
    for item in review['cases']:
        item['approved']=False
        item['notes']=''
    write_new_json(fixture['source']/'review-template.json',review)
    output=fixture['source']/'review-workbench.html'
    build_workbench(fixture['source'],output)
    print(output.read_text(encoding='utf-8'))
`],{cwd:path.join(__dirname,'..'),encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'},maxBuffer:2000000});
const payload=JSON.parse(html.match(/<script id="review-data" type="application\/json">(.*?)<\/script>/s)[1]);
function page(store=new Map(),override=null){
 const downloads=[];
 const documentHtml=override?html.replace(/(<script id="review-data" type="application\/json">).*?(<\/script>)/s,(_,start,end)=>start+JSON.stringify(override).replace(/</g,'\\u003c')+end):html;
 const dom=new JSDOM(documentHtml,{url:'http://review-test.invalid/',runScripts:'dangerously',beforeParse(w){
   Object.defineProperty(w,'localStorage',{value:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)}});
   w.Blob=class{constructor(parts){this.parts=parts}};
   w.URL.createObjectURL=blob=>{downloads.push({value:JSON.parse(blob.parts.join(''))});return 'blob:test'};
   w.URL.revokeObjectURL=()=>{};
   w.HTMLAnchorElement.prototype.click=function(){downloads.at(-1).name=this.download};
 }});
 const w=dom.window,d=w.document;
 for(const image of d.querySelectorAll('.image-wrap img'))image.dispatchEvent(new w.Event('load'));
 return {dom,w,d,store,downloads,close:()=>w.close()};
}
function input(p,id,value){p.d.getElementById(id).value=value;p.d.getElementById(id).dispatchEvent(new p.w.Event('input'))}
function click(p,label){const b=[...p.d.querySelectorAll('button')].find(b=>b.textContent===label);assert.ok(b,label);b.click()}
test('defaults remain unapproved and final export is disabled',()=>{const p=page();try{assert.match(p.d.getElementById('counts').textContent,/已通过 0\/65/);assert.equal(p.d.getElementById('export').disabled,true);assert.equal(p.d.querySelectorAll('.check input:checked').length,0)}finally{p.close()}});
test('Chinese tasks and references display by default with English source available',()=>{const p=page();try{assert.match(p.d.querySelector('.instruction').textContent,/描述当前任务/);assert.match(p.d.querySelector('.references').textContent,/传输已暂停/);assert.ok([...p.d.querySelectorAll('summary')].some(e=>e.textContent==='查看英文原始任务'));assert.ok([...p.d.querySelectorAll('summary')].some(e=>e.textContent==='查看英文参考判断'))}finally{p.close()}});
test('screen text shows bilingual rows and disabled or occluded flags as safe text',()=>{const changed=JSON.parse(JSON.stringify(payload));changed.cases[0].screen_texts={scene:{translation_complete:true,texts:[{text_en:'Submit',text_zh:'提交',enabled:false,partially_occluded:true},{text_en:'<img src=x onerror=alert(1)>',text_zh:'仅作为文本显示',enabled:true,partially_occluded:false}]}};const p=page(new Map(),changed);try{const panel=p.d.querySelector('.screen-texts');assert.match(panel.textContent,/提交/);assert.match(panel.textContent,/【禁用】【部分遮挡】/);assert.equal(panel.querySelectorAll('img').length,0);assert.equal(panel.open,true)}finally{p.close()}});
test('passing requires name, notes, checks and loaded images; saves and restores',()=>{const p=page();try{
 click(p,'通过此例');assert.match(p.d.getElementById('notice').textContent,/复核者/);
 input(p,'reviewer','UNIT TEST ONLY');click(p,'通过此例');assert.match(p.d.getElementById('notice').textContent,/说明/);
 input(p,'notes','UNIT TEST ONLY: explicit test judgment');click(p,'通过此例');assert.match(p.d.getElementById('notice').textContent,/四条/);
 for(const c of p.d.querySelectorAll('.check input')){c.checked=true;c.dispatchEvent(new p.w.Event('change'))}
 click(p,'通过此例');assert.match(p.d.getElementById('counts').textContent,/已通过 1\/65/);
 assert.equal(p.d.getElementById('export').disabled,true);
 const second=page(p.store);try{assert.match(second.d.getElementById('counts').textContent,/已通过 1\/65/);assert.equal(second.d.getElementById('reviewer').value,'UNIT TEST ONLY')}finally{second.close()}
 input(p,'notes','Changed test note');assert.match(p.d.getElementById('counts').textContent,/已通过 0\/65/);
 }finally{p.close()}});
test('needs changes and uncertain persist without approving; backup preserves bindings',()=>{const p=page();try{
 input(p,'reviewer','TEST');input(p,'notes','Need review of wording');click(p,'需要修改');assert.match(p.d.getElementById('counts').textContent,/需修改 1/);
 click(p,'待确认');assert.match(p.d.getElementById('counts').textContent,/待确认 1/);
 p.d.getElementById('backup').click();const exported=p.downloads[0].value;assert.equal(exported.cases[0].status,'uncertain');assert.equal(exported.cases[0].annotation_sha256,payload.review.cases[0].annotation_sha256);assert.equal(exported.collection_sha256,payload.collection_sha256)
 }finally{p.close()}});
test('final export is enabled only for a complete isolated test progress',()=>{
 const progress={schema_version:1,kind:'echo_review_progress',collection_sha256:payload.collection_sha256,reviewer:'TEST ONLY',cases:payload.review.cases.map(c=>({...c,status:'passed',notes:'UNIT TEST ONLY',checks:[true,true,true,true]}))};
 const store=new Map([['echo-review-workbench-v1:'+payload.collection_sha256,JSON.stringify(progress)]]);
 const p=page(store);try{assert.equal(p.d.getElementById('export').disabled,false);p.d.getElementById('export').click();const review=p.downloads[0].value;assert.equal(review.kind,'native_collection_review');assert.equal(review.cases.length,65);assert.equal(review.cases.every(c=>c.approved),true);assert.deepEqual(Object.keys(review.cases[0]).sort(),Object.keys(payload.review.cases[0]).sort());assert.equal(review.cases[0].image_sha256,payload.review.cases[0].image_sha256)}finally{p.close()}
});
test('corrupt or cross-collection stored progress is rejected without approval',()=>{
 const bad={schema_version:1,kind:'echo_review_progress',collection_sha256:'f'.repeat(64),reviewer:'x',cases:[]};
 const p=page(new Map([['echo-review-workbench-v1:'+payload.collection_sha256,JSON.stringify(bad)]]));try{assert.match(p.d.getElementById('notice').textContent,/不匹配/);assert.match(p.d.getElementById('counts').textContent,/已通过 0\/65/)}finally{p.close()}
});
test('editing reviewer to blank retains local progress but blocks final export',()=>{const p=page();try{input(p,'reviewer','TEST');input(p,'notes','TEST ONLY');for(const c of p.d.querySelectorAll('.check input')){c.checked=true;c.dispatchEvent(new p.w.Event('change'))}click(p,'通过此例');input(p,'reviewer','');assert.equal(p.d.getElementById('export').disabled,true);const q=page(p.store);try{assert.match(q.d.getElementById('counts').textContent,/已通过 1\/65/)}finally{q.close()}}finally{p.close()}});
