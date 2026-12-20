import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {motion, AnimatePresence, MotionConfig} from 'motion/react';
import campus from '../../frontend/assets/images/campus-login-background.png';
import './style.css';
import {Dashboard} from './Dashboard';
import {ReviewDialog} from './ReviewDialog';
import {LayoutDashboard, Plus, Search, BookOpen, Pencil, Clock3, UserRound, LogIn} from 'lucide-react';

const links = [
  ['add-panel','Thêm câu hỏi','＋'],
  ['search-panel','Tìm câu hỏi','⌕'],
  ['bank-panel','Ngân hàng câu hỏi','▤'],
  ['exam-panel','Sinh đề','✎'],
  ['exam-history-panel','Lịch sử mã đề','◷']
];
const navIcons = {'add-panel':Plus,'search-panel':Search,'bank-panel':BookOpen,'exam-panel':Pencil,'exam-history-panel':Clock3};
const legacy = id => '/legacy.html?panel=' + encodeURIComponent(id);
const pageFromHash = () => {
  const hash=location.hash.slice(1);
  if (['login','dashboard','account'].includes(hash)) return hash;
  if (hash.startsWith('work/') && links.some(([id])=>id===hash.slice(5))) return hash;
  return 'login';
};
const enter = {initial:{opacity:0,y:16},animate:{opacity:1,y:0},exit:{opacity:0,y:-10},transition:{duration:.32}};

function Login({go}) {
  return <motion.section className="login scene" {...enter} style={{'--campus':'url("'+campus+'")'}}>
    <motion.div className="photo" animate={{scale:[1,1.055]}} transition={{duration:24,repeat:Infinity,repeatType:'reverse',ease:'easeInOut'}}/>
    <div className="login-copy">
      <div className="brand"><span className="mark">Q</span> Question Bank AI</div>
      <span className="tag">KHÔNG GIAN HỌC THUẬT</span>
      <h1>Tri thức tốt<br/><em>bắt đầu từ đây.</em></h1>
      <p>Quản lý ngân hàng câu hỏi và chuẩn bị đề thi trong không gian dành cho giảng viên.</p>
    </div>
    <motion.div className="login-card" initial={{opacity:0,y:24}} animate={{opacity:1,y:0}} transition={{delay:.12,duration:.45}}>
      <span className="eyebrow">CHÀO MỪNG TRỞ LẠI</span>
      <h2>Đăng nhập</h2><p className="muted">Xem trước không gian làm việc.</p>
      <label>Tên đăng nhập<input placeholder="Giảng viên mẫu" readOnly/></label>
      <label>Mật khẩu<input type="password" placeholder="••••••••" readOnly/></label>
      <motion.button className="primary" whileHover={{y:-2}} whileTap={{scale:.98}} onClick={()=>go('dashboard')}>Mở Dashboard mẫu →</motion.button>
      <p className="hint">Giao diện mẫu · Chưa kết nối đăng nhập</p>
    </motion.div>
  </motion.section>;
}

function useStats() {
  const [stats,setStats]=useState({questions:null,subjects:null,error:false});
  useEffect(()=>{
    let active=true;
    const base=location.protocol+'//'+location.hostname+':8000/api';
    Promise.all([fetch(base+'/questions?page=1&page_size=1').then(r=>{if(!r.ok)throw Error();return r.json()}),fetch(base+'/subjects').then(r=>{if(!r.ok)throw Error();return r.json()})])
      .then(([q,s])=>{if(active)setStats({questions:q.total,subjects:Array.isArray(s)?s.length:null,error:false})})
      .catch(()=>{if(active)setStats({questions:null,subjects:null,error:true})});
    return ()=>{active=false};
  },[]);
  return stats;
}

function ExamToolbar({frame, ready, active}) {
  const [summary,setSummary]=useState('');
  const [canGenerate,setCanGenerate]=useState(false);
  useEffect(()=>{
    const doc=frame.current?.contentDocument;
    if (!doc || !ready) return;
    const sync=()=>{
      setSummary(doc.getElementById('exam-live-summary')?.textContent || '');
      setCanGenerate(!doc.getElementById('generate-exam-variant')?.disabled);
    };
    const observer=new MutationObserver(sync);
    const summaryNode=doc.getElementById('exam-live-summary');
    const generate=doc.getElementById('generate-exam-variant');
    if(summaryNode) observer.observe(summaryNode,{childList:true,subtree:true,characterData:true});
    if(generate) observer.observe(generate,{attributes:true,attributeFilter:['disabled']});
    sync();
    return ()=>observer.disconnect();
  },[frame,ready]);
  const submit=()=>frame.current?.contentDocument?.getElementById(canGenerate?'generate-exam-variant':'create-exam-batch')?.click();
  if(!active || !ready) return null;
  return <div className="exam-toolbar"><strong>{summary}</strong>
    <button className="primary" onClick={submit}>{canGenerate?'Sinh một mã đề':'Kiểm tra kho và tạo đợt'}</button>
  </div>;
}

function EmbeddedPanel({id,active,onReview}) {
  const frame=React.useRef(null);
  const [frameReady,setFrameReady]=useState(0);
  const observer=React.useRef(null);
  const clickCleanup=React.useRef(null);
  useEffect(()=>()=>{observer.current?.disconnect();clickCleanup.current?.()},[]);
  const resize=()=>{
    observer.current?.disconnect();
    const doc=frame.current?.contentDocument;
    clickCleanup.current?.();
    const onClick=e=>{const button=e.target.closest('[data-review-id]');if(button)onReview(Number(button.dataset.reviewId))};
    const onKey=e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-review-id]')){e.preventDefault();onReview(Number(e.target.dataset.reviewId))}};
    doc?.addEventListener('keydown',onKey);
    doc?.addEventListener('click',onClick);
    clickCleanup.current=()=>{doc?.removeEventListener('click',onClick);doc?.removeEventListener('keydown',onKey)};
    const content=doc?.querySelector('.app-main');
    if(!content)return;
    const measure=()=>{
      if(frame.current && content.offsetHeight>0)
        frame.current.style.height=Math.max(480,content.offsetHeight+12)+'px';
    };
    observer.current=new ResizeObserver(measure);
    observer.current.observe(content);
    measure();
  };
  return <div hidden={!active} className="embedded-panel">
    <iframe ref={frame} title={links.find(x=>x[0]===id)?.[1] || 'Công cụ'} src={'/legacy.html?v=search-limit-v6&embedded=1&panel='+encodeURIComponent(id)} onLoad={()=>{resize();setFrameReady(n=>n+1)}}/>
    {id==='exam-panel'&&<ExamToolbar frame={frame} ready={frameReady} active={active}/>}
  </div>;
}

function Shell({page,go}) {
  const stats=useStats();
  const number=n=>n==null?'—':Number(n).toLocaleString('vi-VN');
  const current=page.startsWith('work/')?page.slice(5):null;
  const [visited,setVisited]=useState([]);
  const [review,setReview]=useState(null);
  useEffect(()=>{
    if(current)setVisited(old=>old.includes(current)?old:[...old,current]);
  },[current]);
  const panels=current&&!visited.includes(current)?[...visited,current]:visited;
  const title=current?links.find(x=>x[0]===current)?.[1]:page==='account'?'Tài khoản':'Tổng quan';
  return <div className="shell" style={{'--campus':'url("'+campus+'")'}}>
    <aside><div className="brand"><span className="mark">Q</span><span>Question Bank AI<small>Ngân hàng & đề thi</small></span></div>
      <div className="nav-label">KHÔNG GIAN LÀM VIỆC</div>
      <button className={page==='dashboard'?'selected':''} onClick={()=>go('dashboard')}><i><LayoutDashboard/></i>Tổng quan</button>
      {links.map(([id,label,icon])=><a key={id} className={current===id?'selected':''} href={'#work/'+id}><i>{React.createElement(navIcons[id])}</i>{label}</a>)}
      <div className="nav-label">CÁ NHÂN</div>
      <button className={page==='account'?'selected':''} onClick={()=>go('account')}><i><UserRound/></i>Tài khoản</button>
      <button className="back" onClick={()=>go('login')}><LogIn size={16}/> Trang đăng nhập</button>
    </aside>
    <main><header><span>Không gian làm việc / {title}</span>
      <button className="profile" onClick={()=>go('account')}><b className="avatar">GV</b><span>Giảng viên mẫu<small>Giảng viên</small></span></button>
    </header>
    <div className="content">
      <AnimatePresence mode="wait">{!current&&<motion.div key={page} {...enter}>
      {page==='account'?<Account/>:<Dashboard/>}
      </motion.div>}</AnimatePresence>
      {panels.map(id=><EmbeddedPanel key={id} id={id} active={current===id} onReview={setReview}/>)}
      {review&&<ReviewDialog key={review} initialId={review} onClose={()=>setReview(null)}/>}
    </div></main>
  </div>;
}
function Account() {
  const [tab,setTab]=useState('info');
  return <><h1 className="account-title">Tài khoản cá nhân</h1><div className="account-grid">
    <section className="panel identity"><div className="cover"/><b className="big-avatar">GV</b><h2>Giảng viên mẫu</h2><p className="muted">giangvien@truong.edu.vn</p><span className="pill">Giảng viên</span></section>
    <section className="panel"><h2>Hồ sơ cá nhân</h2><div className="tabs"><button onClick={()=>setTab('info')} className={tab==='info'?'active':''}>Thông tin</button><button onClick={()=>setTab('activity')} className={tab==='activity'?'active':''}>Hoạt động</button></div>
      {tab==='info'?<>{[['Họ tên','Giảng viên mẫu'],['Email','giangvien@truong.edu.vn'],['Khoa','Công nghệ thông tin'],['Vai trò','Giảng viên']].map(([k,v])=><div className="field" key={k}><small>{k}</small><div>{v}</div></div>)}</>:<p className="muted">Chưa có dữ liệu hoạt động trong bản giao diện này.</p>}
      <p className="hint">Thông tin hồ sơ minh họa</p>
    </section></div></>;
}
function App() {
  const [page,setPage]=useState(pageFromHash);
  useEffect(()=>{const fn=()=>setPage(pageFromHash());addEventListener('hashchange',fn);return ()=>removeEventListener('hashchange',fn)},[]);
  const go=p=>{location.hash=p;setPage(p)};
  return <MotionConfig reducedMotion="user"><AnimatePresence mode="wait">{page==='login'?<Login key="login" go={go}/>:<Shell key="shell" page={page} go={go}/>}</AnimatePresence></MotionConfig>;
}
createRoot(document.getElementById('root')).render(<App/>);