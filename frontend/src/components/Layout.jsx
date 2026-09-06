import {Link, useLocation, useNavigate} from 'react-router-dom';
import {useState} from 'react';
import {useAuth} from '../lib/auth';

const publicLinks=[['/','Home'],['/console','Console'],['/how-it-works','How it works'],['/roadmap','Roadmap']];
function Logo(){return <Link to="/" className="brand"><div className="brand-mark"><svg viewBox="0 0 24 24" fill="none"><path d="M12 2 4 5v6c0 5 3.4 8.7 8 11 4.6-2.3 8-6 8-11V5l-8-3Z" stroke="#04201e" strokeWidth="1.8" strokeLinejoin="round"/><path d="m9 12 2 2 4-4" stroke="#04201e" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/></svg></div><div className="brand-name">VERI<b>BORDER</b> AI</div></Link>}
export default function Layout({children}){
 const {user,loading,logout}=useAuth(); const loc=useLocation(); const nav=useNavigate(); const [open,setOpen]=useState(false); const [profile,setProfile]=useState(false);
 const links=[...publicLinks,...(user&&(user.role==='supervisor'||user.role==='admin')?[['/supervisor','Supervisor']]:[]),...(user?[['/audit','Audit']]:[]),...(user?.role==='admin'?[['/admin','Admin']]:[])];
 const active=p=>p==='/'?loc.pathname==='/':loc.pathname.startsWith(p);
 const signout=async()=>{setProfile(false);await logout();nav('/login',{replace:true});};
 if(loc.pathname==="/login") return <div className="app-shell"><main className="app-main">{children}</main></div>;
 return <div className="app-shell"><header className="site-nav"><div className="nav-inner"><Logo/><nav className={`nav-links ${open?'open':''}`}>{links.map(([p,label])=><Link key={p} className={active(p)?'active':''} to={p} onClick={()=>setOpen(false)}>{label}</Link>)}</nav><div className="nav-right"><div className="vb-account-slot">{loading?<span className="pill">Loading…</span>:user?<><button className="vb-user-chip" onClick={()=>setProfile(v=>!v)}><span className="dot-live"/>{user.badge_id}<span className="vb-role">{user.role.toUpperCase()}</span><span className="vb-chevron">⌄</span></button>{profile&&<div className="vb-profile-menu open"><div className="vb-menu-head"><div className="vb-menu-name">{user.display_name}</div><div className="vb-menu-meta">{user.badge_id} · {user.role}</div></div><Link to={user.role==='admin'?'/admin':user.role==='supervisor'?'/supervisor':'/console'} onClick={()=>setProfile(false)}>Dashboard</Link><button className="vb-menu-danger" onClick={signout}>Sign out</button></div>}</>:<Link className="btn small vb-signin" to="/login">Sign in</Link>}</div><button className="nav-toggle" aria-label="Menu" onClick={()=>setOpen(v=>!v)}><svg width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/></svg></button></div></div></header><main className="app-main">{children}</main></div>
}
