import {createContext,useContext,useEffect,useState} from 'react';
import {api} from './api';
const AuthContext=createContext(null);
export function AuthProvider({children}){const[user,setUser]=useState(null),[loading,setLoading]=useState(true);const refresh=async()=>{try{setUser(await api.me())}catch{setUser(null)}finally{setLoading(false)}};useEffect(()=>{refresh()},[]);const login=async(b,p)=>{const u=await api.login(b,p);setUser(u);return u};const logout=async()=>{try{await api.logout()}finally{setUser(null)}};return <AuthContext.Provider value={{user,loading,login,logout,refresh}}>{children}</AuthContext.Provider>}
export const useAuth=()=>useContext(AuthContext);
