"use client";
import { Bar,BarChart,CartesianGrid,ResponsiveContainer,Tooltip,XAxis,YAxis } from "recharts";
export default function DemandChart({data}:{data:{skill:string;postings:number}[]}){
  return <div className="chart" aria-hidden="true"><ResponsiveContainer width="100%" height={240}><BarChart data={data} margin={{top:10,right:10,left:0,bottom:40}}>
    <CartesianGrid stroke="var(--border)" vertical={false}/><XAxis dataKey="skill" stroke="var(--text-secondary)" tick={{fontSize:11}} angle={-25} textAnchor="end"/><YAxis allowDecimals={false} stroke="var(--text-secondary)"/><Tooltip contentStyle={{background:"var(--surface-elevated)",borderColor:"var(--border)",color:"var(--foreground)"}}/><Bar dataKey="postings" fill="var(--accent)" isAnimationActive={false}/>
  </BarChart></ResponsiveContainer></div>;
}
