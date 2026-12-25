import React, {useEffect, useRef, useState} from 'react';
import {X, ArrowLeft, ChevronRight, BookOpen, Check} from 'lucide-react';

const titles={missing:'Câu thiếu đáp án',grouped:'Câu trong nhóm tương tự'};
const levels={REMEMBER:'Nhận biết',UNDERSTAND:'Thông hiểu',APPLY:'Vận dụng',APPLY_HIGH:'Vận dụng cao',EASY:'Dễ',MEDIUM:'Trung bình',HARD:'Khó',MULTIPLE_CHOICE:'Trắc nghiệm',ESSAY:'Tự luận'};
const label=v=>levels[v]||v||'Chưa cập nhật';
const base=()=>location.protocol+'//'+location.hostname+':8000/api/dashboard';

export function ReviewDialog({initialKind,initialId,onClose}) {
  const dialog=useRef(null);
  const [kind,setKind]=useState(initialKind||null);
  const [id,setId]=useState(initialId||null);
  const [page,setPage]=useState(1);
  const [list,setList]=useState(null);
  const [detail,setDetail]=useState(null);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState(false);
  const [attempt,setAttempt]=useState(0);
  useEffect(()=>{
    const el=dialog.current;
    el.showModal();
    return ()=>{if(el.open)el.close()};
  },[]);
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);setError(false);setDetail(null);
    const path=id?'/questions/'+id:'/review?kind='+kind+'&page='+page;
    window.AuthClient.authFetch(base()+path,{signal:controller.signal}).then(r=>{if(!r.ok)throw Error();return r.json()})
      .then(data=>{if(!controller.signal.aborted){if(id)setDetail(data);else setList(data)}})
      .catch(()=>{if(!controller.signal.aborted)setError(true)})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false)});
    return ()=>controller.abort();
  },[id,kind,page,attempt]);
  return <dialog className="review-dialog" ref={dialog} onCancel={onClose} onClick={e=>{if(e.target===dialog.current)onClose()}}>
    <div className="review-inner">
      <div className="review-head"><div><span className="eyebrow">NGÂN HÀNG CÂU HỎI</span><h2>{id?'Chi tiết câu hỏi':titles[kind]}</h2></div><button className="review-close" onClick={onClose} aria-label="Đóng"><X size={20}/></button></div>
      {id&&kind&&<button className="review-back" onClick={()=>setId(null)}><ArrowLeft size={16}/> Về danh sách</button>}
      {loading?<p className="dash-empty">Đang tải…</p>:error?<div className="dash-error" role="status">Không tải được dữ liệu. <button className="dash-reload" onClick={()=>setAttempt(v=>v+1)}>Thử lại</button></div>:id&&detail?
        <div className="review-detail">
          <div className="review-tags"><span>{detail.subject_name}</span><span>{label(detail.question_type)}</span></div>
          <h3>{detail.content}</h3>
          <div className="review-meta"><span>Chương <b>{detail.chapter||'Chưa cập nhật'}</b></span><span>CLO <b>{detail.clo||'Chưa cập nhật'}</b></span><span>Bloom <b>{label(detail.bloom)}</b></span><span>Độ khó <b>{label(detail.difficulty)}</b></span></div>
          <h3>Đáp án</h3>
          {detail.question_type==='MULTIPLE_CHOICE'?
            detail.options?.length?<div className="review-options">{detail.options.map(o=><div className={o.is_correct?'correct':''} key={o.label}><b>{o.label}</b><span>{o.content}</span>{o.is_correct&&<Check size={17} aria-label="Đáp án đúng"/>}</div>)}</div>:<p>Chưa có lựa chọn.</p>:
            <p className="review-answer">{detail.answer||'Chưa có đáp án.'}</p>}
          {detail.based_on_id&&<button className="review-back" onClick={()=>setId(detail.based_on_id)}>Xem câu gốc #{detail.based_on_id} <ChevronRight size={15}/></button>}
        </div>:!id&&list?
        <div className="review-list">
          {list.items.length?list.items.map(q=><button className="review-item" key={q.id} onClick={()=>setId(q.id)}><BookOpen size={18}/><span><strong>{q.content}</strong><small>{q.subject_name} · #{q.id}</small></span><ChevronRight size={16}/></button>):<p className="dash-empty">Không có câu hỏi cần xem lại trong mục này.</p>}
          {list.total_pages>1&&<div className="review-pages"><button disabled={page<=1} onClick={()=>setPage(p=>p-1)}>Trước</button><span>{page} / {list.total_pages}</span><button disabled={page>=list.total_pages} onClick={()=>setPage(p=>p+1)}>Sau</button></div>}
        </div>:null}
    </div>
  </dialog>;
}