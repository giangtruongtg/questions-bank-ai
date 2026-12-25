import React, {useCallback, useEffect, useState} from 'react';
import {ReviewDialog} from './ReviewDialog';
import {BookOpen, Layers3, FileText, RefreshCw, TriangleAlert, Copy, ArrowRight, BarChart3, Clock3} from 'lucide-react';

const format = n => n == null ? '—' : Number(n).toLocaleString('vi-VN');
const date = value => value ? new Date(value).toLocaleString('vi-VN',{dateStyle:'short',timeStyle:'short'}) : 'Chưa có thời gian';
const work = id => '#work/'+id;

export function Dashboard() {
  const [review,setReview]=useState(null);
  const [data,setData]=useState(null);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState(false);
  const request=React.useRef(null);
  const refresh=useCallback(async()=>{
    request.current?.abort();
    const controller=new AbortController();
    request.current=controller;
    setLoading(true);setError(false);
    try {
      const url=location.protocol+'//'+location.hostname+':8000/api/dashboard/overview';
      const response=await window.AuthClient.authFetch(url,{signal:controller.signal});
      if(!response.ok)throw Error('load');
      const result=await response.json();
      if(!controller.signal.aborted)setData(result);
    } catch(e) {
      if(!controller.signal.aborted)setError(true);
    } finally {
      if(!controller.signal.aborted)setLoading(false);
    }
  },[]);
  useEffect(()=>{refresh();return ()=>request.current?.abort()},[refresh]);
  const metrics=[
    [BookOpen,data?.question_count,'Câu hỏi'],
    [Layers3,data?.subject_count,'Môn học'],
    [FileText,data?.exam_count,'Mã đề đã sinh']
  ];
  const max=Math.max(1,...(data?.subjects||[]).map(s=>s.count));
  const reload=<button className="dash-reload" disabled={loading} onClick={refresh}><RefreshCw size={15} className={loading?'spinning':''}/>{loading?'Đang tải':'Tải lại'}</button>;
  return <div className="dashboard-view">
    <section className="hero dash-hero"><span className="eyebrow">QUESTION BANK AI</span><h1>Tổng quan công việc</h1><p>Theo dõi ngân hàng câu hỏi, đề thi và các mục cần xem lại.</p></section>
    {error&&<div className="dash-error" role="status">Chưa tải được thống kê. {data?'Đang hiển thị dữ liệu lần tải trước.':'Vui lòng thử lại.'} {reload}</div>}
    <div className="metrics">{metrics.map(([Icon,value,label],i)=>
      <div className="metric dash-metric" key={label}><span className="symbol"><Icon size={22}/></span><div><b>{format(value)}</b><small>{label}</small></div></div>)}</div>
    <div className="dash-grid">
      <section className="panel dash-panel"><div className="dash-heading"><div><h2>Câu hỏi theo môn</h2><p>Phân bố trong ngân hàng</p></div><BarChart3 size={21}/></div>
        {data?.subjects?.length?data.subjects.map(s=><div className="dash-bar" key={s.code}><div><span>{s.name}</span><strong>{format(s.count)}</strong></div><div className="dash-track"><span style={{width:(s.count/max*100)+'%'}}/></div></div>):<p className="dash-empty">{loading?'Đang tải…':data?'Chưa có môn học.':'Chưa có dữ liệu.'}</p>}
      </section>
      <section className="panel dash-panel"><div className="dash-heading"><div><h2>Cần xem lại</h2><p>Chất lượng dữ liệu</p></div><TriangleAlert size={21}/></div>
        {[ [TriangleAlert,'Câu thiếu đáp án',data?.missing_answers,'missing'], [Copy,'Câu trong nhóm tương tự',data?.grouped_questions,'grouped'] ].map(([Icon,label,n,kind])=>
          <button className="dash-row" onClick={()=>setReview({kind})} key={label}><span className="dash-warn"><Icon size={18}/></span><strong>{label}</strong><span className="dash-count">{format(n)}</span><ArrowRight size={15}/></button>)}
        <p className="dash-note">Nhóm tương tự dựa trên nhóm đã được ghi nhận trong ngân hàng.</p>
      </section>
    </div>
    <div className="dash-grid">
      <section className="panel dash-panel"><div className="dash-heading"><div><h2>Câu hỏi gần đây</h2><p>Mới thêm vào ngân hàng</p></div>{reload}</div>
        {data?.recent_questions?.length?data.recent_questions.map(q=><button className="dash-row" onClick={()=>setReview({id:q.id})} key={q.id}><span className="symbol"><BookOpen size={17}/></span><span className="dash-row-text"><strong>{q.content}</strong><small>{q.subject_name} · {date(q.created_at)}</small></span></button>):<p className="dash-empty">{loading?'Đang tải…':data?'Chưa có câu hỏi.':'Chưa có dữ liệu.'}</p>}
      </section>
      <section className="panel dash-panel"><div className="dash-heading"><div><h2>Đề vừa sinh</h2><p>Mã đề gần đây</p></div>{reload}</div>
        {data?.recent_exams?.length?data.recent_exams.map(e=><a className="dash-row" href={work('exam-history-panel')} key={e.id}><span className="symbol"><FileText size={17}/></span><span className="dash-row-text"><strong>Mã đề {e.code} · {e.subject_name}</strong><small>{date(e.created_at)}</small></span></a>):<p className="dash-empty">{loading?'Đang tải…':data?'Chưa có mã đề.':'Chưa có dữ liệu.'}</p>}
      </section>
    </div>
    {review&&<ReviewDialog key={review.kind||review.id} initialKind={review.kind} initialId={review.id} onClose={()=>setReview(null)}/>}
  </div>;
}