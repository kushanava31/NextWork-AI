export type Frame={id?:number;event:string;data:unknown};
export function makeParser(onFrame:(frame:Frame)=>void) {
  let tail="";
  return (chunk:string)=>{
    tail+=chunk;
    for (;;) {
      const separator=tail.match(/\r?\n\r?\n/);
      if(!separator||separator.index===undefined)break;
      const raw=tail.slice(0,separator.index);tail=tail.slice(separator.index+separator[0].length);
      let event="message";let id:number|undefined;const data:string[]=[];
      for(const line of raw.split(/\r?\n/)){
        const colon=line.indexOf(":");
        if(colon<1)continue;
        const field=line.slice(0,colon),value=line.slice(colon+1).replace(/^ /,"");
        if(field==="event")event=value;
        if(field==="id"&&/^\d+$/.test(value))id=Number(value);
        if(field==="data")data.push(value);
      }
      if(data.length){
        let value:unknown;
        try{value=JSON.parse(data.join("\n"));}catch{continue;}
        onFrame({id,event,data:value});
      }
    }
    if(tail.length>1_000_000)throw new Error("The execution event exceeded the supported size.");
  };
}
